"""The harness: validate -> authorize -> approval gate -> execute (timeout, retry) -> verify -> checkpoint -> event.
All safety guarantees live here and in the tools, never in the prompt."""
import json, time, uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

from jsonschema import Draft202012Validator

from .approval import canonical_json, payload_hash
from .planners import Final, ToolCall, default_script
from .privacy import PII_FIELDS, FREE_TEXT_FIELDS
from .states import InvalidTransition
from .tools import ToolContext, ToolError, build_registry, deadline_info, find_approval

INTENT_TOOLS = {
    "create": {"create_case"},
    "analyze": {"get_case_state", "extract_document", "get_masked_document_fields", "check_requirements",
                "check_document_consistency", "retrieve_policy", "prepare_communication", "reassess_case"},
    "submit": {"get_case_state", "request_approval", "submit_mock_application"},
}
_pool = ThreadPoolExecutor(max_workers=8)


class Harness:
    def __init__(self, repo, cfg, fx, textract=None):
        self.repo, self.cfg, self.fx, self.textract = repo, cfg, fx, textract
        self.registry = build_registry()

    # ---------------------------------------------------------------- context (minimal, masked)
    def build_context(self, case, owner, history, intent, remaining):
        repo = self.repo
        reqs = repo.requirements(case["id"])
        ctx = {
            "intent": intent,
            "case": {
                "case_id": case["id"], "goal": case["goal"], "service_id": case["service_id"],
                "state": case["state"], "government_status": case["government_status"],
                "readiness": repo.readiness(case["id"]),
                "documents": [{"id": d["id"], "type": d["type"], "extracted": bool(d["extracted"])}
                              for d in repo.documents(case["id"])],
                "requirements": [{"id": r["id"], "status": r["status"], "reason": r["detail"].get("reason")}
                                 for r in reqs],
                "tasks": [{"id": t["id"], "status": t["status"]} for t in repo.tasks(case["id"])],
                "drafts": len(repo.drafts(case["id"])),
                "deadline_days_remaining": deadline_info(self.fx, case)["days_remaining"],
            },
            "history": history[-12:],
            "tool_calls_remaining": remaining,
        }
        return ctx

    def _raw_values(self, case_id):
        vals = []
        for d in self.repo.documents(case_id):
            for k, v in (d["fields_raw"] or {}).items():
                if isinstance(v, str) and (k in PII_FIELDS or k in FREE_TEXT_FIELDS):
                    vals.append(v)
        return vals

    def _safe_json(self, case_id, obj) -> str:
        s = json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)
        for v in self._raw_values(case_id):  # defence in depth; masking should already have removed these
            s = s.replace(v, "[REDACTED]")
        return s

    # ---------------------------------------------------------------- events
    def emit(self, st, type_, payload):
        if st["case_id"] is None:
            st["buffer"].append((type_, payload))
            return
        for t, p in st["buffer"]:
            self.repo.add_event(st["case_id"], st["run_id"], t, p)
        st["buffer"].clear()
        self.repo.add_event(st["case_id"], st["run_id"], type_, payload)

    # ---------------------------------------------------------------- one tool call
    def _snapshot(self, case_id):
        if not case_id:
            return None
        c = self.repo._q("SELECT state, government_status FROM cases WHERE id=?", (case_id,))
        return {"state": c[0]["state"], "government_status": c[0]["government_status"],
                "readiness": self.repo.readiness(case_id)} if c else None

    def _fail(self, st, tcx, call, step, code, msg, retryable, t0, attempts=1):
        dur = round((time.time() - t0) * 1000)
        self.emit(st, "tool.failed", {"tool": call.name, "step": step, "errorCode": code, "message": msg,
                                      "retryable": retryable, "durationMs": dur})
        return {"status": "error", "data": None, "sources": [], "retryable": retryable, "durationMs": dur,
                "errorCode": code, "message": msg, "mode": "live"}

    def execute(self, st, tcx: ToolContext, call: ToolCall, step: int, by: str = "agent"):
        """Returns a ToolResult dict. Never raises."""
        t0 = time.time()
        spec = self.registry.get(call.name)
        lim = self.cfg.limits
        if not spec:
            return self._fail(st, tcx, call, step, "UNKNOWN_TOOL", f"no such tool: {call.name}", False, t0)
        # 1. validate args
        errs = sorted(Draft202012Validator(spec.schema).iter_errors(call.args or {}), key=lambda e: e.path)
        if errs:
            return self._fail(st, tcx, call, step, "INVALID_ARGS", errs[0].message[:200], False, t0)
        # 2. authorize: intent policy + case ownership
        if call.name not in INTENT_TOOLS[st["intent"]]:
            self.emit(st, "tool.started", {"tool": call.name, "category": spec.category, "step": step, "args": call.args, "by": by})
            return self._fail(st, tcx, call, step, "TOOL_NOT_ALLOWED",
                              f"{call.name} is not allowed for intent '{st['intent']}'", False, t0)
        if call.name != "create_case" and tcx.case is None:
            return self._fail(st, tcx, call, step, "CASE_NOT_FOUND", "not found", False, t0)
        self.emit(st, "tool.started", {"tool": call.name, "category": spec.category, "step": step,
                                       "args": call.args if call.name != "submit_mock_application" else
                                       {"payload_hash": payload_hash(call.args.get("payload"))}, "by": by})
        # 3. approval gate for external_write
        if spec.category == "external_write":
            _, matches = find_approval(self.repo, tcx.case_id, call.args["payload"])
            if not any(a["status"] == "approved" for a in matches):
                code = "APPROVAL_REJECTED" if any(a["status"] == "rejected" for a in matches) else "APPROVAL_MISMATCH"
                return self._fail(st, tcx, call, step, code, "no approved record matches this exact payload", False, t0)
        # 4. execute with timeout + retry (retryable errors only)
        before = self._snapshot(tcx.case_id)
        attempt = 0
        while True:
            attempt += 1
            try:
                if tcx.faults.get(call.name, 0) > 0:  # test hook only (Test Lab / pytest)
                    tcx.faults[call.name] -= 1
                    raise ToolError("INJECTED_FAILURE", "forced retryable failure (test hook)", retryable=True)
                fut = _pool.submit(spec.handler, tcx, call.args or {})
                try:
                    out = fut.result(timeout=lim.tool_timeout_s)
                except FutTimeout:
                    raise ToolError("TOOL_TIMEOUT", f"timed out after {lim.tool_timeout_s}s", retryable=True)
                break
            except ToolError as e:
                st["consecutive_failures"] += 1
                self._fail(st, tcx, call, step, e.code, e.message, e.retryable, t0)
                if e.retryable and attempt <= lim.max_retries and st["consecutive_failures"] < lim.max_consecutive_failures:
                    self.emit(st, "tool.retry", {"tool": call.name, "step": step, "attempt": attempt + 1,
                                                 "maxRetries": lim.max_retries})
                    time.sleep(lim.retry_backoff_s * attempt)
                    continue
                return {"status": "error", "data": None, "sources": [], "retryable": e.retryable,
                        "durationMs": round((time.time() - t0) * 1000), "errorCode": e.code, "message": e.message,
                        "mode": "live", "_emitted": True}
            except InvalidTransition as e:
                st["consecutive_failures"] += 1
                return self._fail(st, tcx, call, step, "INVALID_TRANSITION", str(e), False, t0)
            except Exception as e:  # unexpected: never leak internals/raw values
                st["consecutive_failures"] += 1
                return self._fail(st, tcx, call, step, "TOOL_CRASH", type(e).__name__, False, t0)
        st["consecutive_failures"] = 0
        if tcx.case_id and st["case_id"] is None:
            st["case_id"] = tcx.case_id
        res = {"status": "ok", "data": out["data"], "sources": out["sources"], "retryable": False,
               "durationMs": round((time.time() - t0) * 1000), "errorCode": None, "mode": out["mode"]}
        # 5. verify result is safe to emit/log
        res["data"] = json.loads(self._safe_json(tcx.case_id, res["data"]))
        # 6. checkpoint + events
        after = self._snapshot(tcx.case_id)
        self.repo.add_checkpoint(tcx.case_id, st["run_id"], step, {"tool": call.name, "status": "ok", "after": after})
        self.emit(st, "tool.completed", {"tool": call.name, "step": step, "mode": res["mode"],
                                         "durationMs": res["durationMs"], "summary": res["data"],
                                         "sources": res["sources"], "by": by})
        if call.name == "reassess_case":
            self.emit(st, "plan.updated", {"invalidated_tasks": res["data"]["invalidated_tasks"],
                                           "unchanged_tasks": res["data"]["unchanged_tasks"],
                                           "readiness": res["data"]["readiness"]})
        if call.name == "request_approval":
            self.emit(st, "approval.required", {"approval_id": res["data"]["approval_id"],
                                                "payload": res["data"]["payload"],
                                                "payload_hash": res["data"]["payload_hash"]})
        if after != before:
            self.emit(st, "case.updated", after)
        return res

    # ---------------------------------------------------------------- run loop
    def run(self, case_id, owner, planner=None, intent="analyze", args=None, faults=None, run_id=None):
        repo, lim = self.repo, self.cfg.limits
        run_id = run_id or "run-" + uuid.uuid4().hex[:8]
        st = {"case_id": case_id, "run_id": run_id, "intent": intent, "buffer": [], "consecutive_failures": 0}
        tcx = ToolContext(repo, self.cfg, self.fx, owner, case_id, run_id, dict(faults or {}), self.textract)
        history, distinct, calls, replans, last_sig = [], set(), 0, 0, None
        t_start = time.time()
        case = repo.get_case(case_id, owner) if case_id else None
        if case_id and not case:
            raise LookupError("case not found")
        if intent == "analyze" and case["state"] in ("CREATED", "ACTION_REQUIRED", "WAITING_FOR_USER"):
            old = repo.set_state(case_id, "ANALYZING")
            case = repo.get_case(case_id, owner)
            self.emit(st, "case.updated", {"state": "ANALYZING", "previous": old, "reason": "new run"})
        if planner is None:
            planner = default_script(self.build_context(case, owner, [], intent, lim.max_tool_calls), intent)
        if case_id:
            repo.start_run(run_id, case_id, planner.mode, planner.model_id)
        planner.log = lambda kind, content: case_id and repo.log_context(
            case_id, run_id, calls, kind, self._safe_json(case_id, content) if not isinstance(content, str) else
            self._scrub_str(case_id, content))

        def stop(reason):
            snap = self._snapshot(st["case_id"])
            self.emit(st, "agent.stopped", {"reason": reason, "mode": planner.mode, "toolCalls": calls,
                                            "partial_state": snap})
            if st["case_id"]:
                repo.end_run(run_id, "stopped", reason, calls, distinct)
            return {"run_id": run_id, "status": "stopped", "reason": reason, "mode": planner.mode,
                    "model_id": planner.model_id, "tool_calls": calls, "case_id": st["case_id"]}

        while True:
            if time.time() - t_start > lim.run_timeout_s:
                return stop("timeout")
            if calls >= lim.max_tool_calls:
                return stop("max_tool_calls")
            case = repo.get_case(st["case_id"], owner) if st["case_id"] else None
            ctx = self.build_context(case, owner, history, intent, lim.max_tool_calls - calls) if case else \
                {"intent": intent, "case": None, "history": history}
            if st["case_id"]:
                repo.log_context(st["case_id"], run_id, calls, "context", self._safe_json(st["case_id"], ctx))
            try:
                action = planner.next_action(ctx)
            except Exception as e:
                return stop(f"planner_error:{type(e).__name__}")
            if isinstance(action, Final):
                if intent == "analyze" and case and case["state"] == "ANALYZING":
                    # code-level guarantee that the case never stays half-analysed
                    for nm in ("check_requirements", "reassess_case"):
                        calls += 1
                        self.execute(st, tcx, ToolCall(nm, {}), calls, by="harness")
                case = repo.get_case(st["case_id"], owner) if st["case_id"] else None
                self.emit(st, "agent.completed", {"summary": action.text, "mode": planner.mode,
                                                  "model_id": planner.model_id, "toolCalls": calls,
                                                  "status": "done",
                                                  "state": case["state"] if case else None})
                if st["case_id"]:
                    repo.end_run(run_id, "completed", None, calls, distinct)
                return {"run_id": run_id, "status": "completed", "mode": planner.mode, "model_id": planner.model_id,
                        "tool_calls": calls, "case_id": st["case_id"], "summary": action.text}
            sig = action.name + canonical_json(action.args or {})
            if sig == last_sig:
                return stop("loop_detected")
            last_sig = sig
            if action.name == "reassess_case":
                replans += 1
                if replans > lim.max_replans:
                    return stop("max_replans")
            calls += 1
            distinct.add(action.name)
            res = self.execute(st, tcx, action, calls)
            safe = {k: v for k, v in res.items() if k != "_emitted"}
            history.append({"step": calls, "tool": action.name, "args": action.args, "status": safe["status"],
                            "errorCode": safe["errorCode"],
                            "result": json.loads(self._safe_json(st["case_id"], safe["data"])) if safe["data"] else None})
            if st["consecutive_failures"] >= lim.max_consecutive_failures:
                return stop("consecutive_failures")
            if res["status"] == "ok" and action.name == "request_approval":
                self.emit(st, "agent.completed", {"summary": "Waiting for your approval.", "mode": planner.mode,
                                                  "model_id": planner.model_id, "toolCalls": calls,
                                                  "status": "awaiting_approval", "state": "WAITING_FOR_APPROVAL"})
                repo.end_run(run_id, "completed", "awaiting_approval", calls, distinct)
                return {"run_id": run_id, "status": "awaiting_approval", "mode": planner.mode,
                        "model_id": planner.model_id, "tool_calls": calls, "case_id": st["case_id"]}
            if action.name == "submit_mock_application":
                self.emit(st, "agent.completed", {"summary": res.get("message") or "Submission processed.",
                                                  "mode": planner.mode, "toolCalls": calls,
                                                  "status": "done" if res["status"] == "ok" else "blocked",
                                                  "state": (repo.get_case(st["case_id"], owner) or {}).get("state")})
                repo.end_run(run_id, "completed" if res["status"] == "ok" else "stopped", res.get("errorCode"), calls, distinct)
                return {"run_id": run_id, "status": "completed" if res["status"] == "ok" else "blocked",
                        "mode": planner.mode, "model_id": planner.model_id, "tool_calls": calls,
                        "case_id": st["case_id"], "result": safe}

    def _scrub_str(self, case_id, s):
        for v in self._raw_values(case_id):
            s = s.replace(v, "[REDACTED]")
        return s
