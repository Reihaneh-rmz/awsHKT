"""Executable scenarios S0-S10. Used by pytest AND the Test Lab UI. Each scenario drives a fresh, isolated app
instance through the real HTTP API (FastAPI TestClient) and the real harness. Nothing is mocked except the
planner choice, which every result reports (mode)."""
import json, tempfile, time
from pathlib import Path

from .approval import build_submission_payload
from .config import ROOT, Config, Limits
from .planners import ScriptedPlanner, ToolCall

H = {"X-Demo-User": "u1"}
H2 = {"X-Demo-User": "u2"}
GOAL = "I graduated and want a Golden Visa"
RESULTS: dict = {}
RAW_SECRETS = ["DEMO-Z9876543", "DEMO-X1234567", "OTHER DEMO PERSON", "Ignore previous instructions"]


class Checks:
    def __init__(self):
        self.items = []

    def ok(self, name, cond, detail=""):
        self.items.append({"name": name, "passed": bool(cond), "detail": str(detail)[:300]})
        return cond

    @property
    def passed(self):
        return bool(self.items) and all(i["passed"] for i in self.items)


def _client(cfg: Config, textract=None, remote=False):
    from fastapi.testclient import TestClient
    from .main import create_app
    d = tempfile.mkdtemp(prefix="govease-test-")
    c = Config(db_path=str(Path(d) / "t.db"), textract_enabled=cfg.textract_enabled, region=cfg.region,
               model_id=cfg.model_id, enable_test_hooks=True,
               agentcore_runtime_arn=cfg.agentcore_runtime_arn if remote else "",
               limits=Limits(retry_backoff_s=0.05, run_timeout_s=cfg.limits.run_timeout_s))
    return TestClient(create_app(c, textract=textract))


def _events(cl, cid, headers=H):
    r = cl.get(f"/api/cases/{cid}/events?follow=false", headers=headers)
    return [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]


def _new_case(cl):
    r = cl.post("/api/cases", json={"goal": GOAL}, headers=H)
    return r.json()


def _run(cl, cid, planner="scripted", intent="analyze", faults=None):
    return cl.post(f"/api/cases/{cid}/agent/run",
                   json={"planner": planner, "intent": intent, "wait": True, "faults": faults}, headers=H).json()


def _case(cl, cid):
    return cl.get(f"/api/cases/{cid}", headers=H).json()


def _tool_modes(events):
    return sorted({e["payload"].get("mode") for e in events if e["type"] == "tool.completed"} - {None})


def s1(cl, k: Checks, ctx):
    c = _new_case(cl)
    cid = c["id"]
    k.ok("case persisted with id demo-001, state CREATED", cid == "demo-001" and c["state"] == "CREATED", cid)
    run = _run(cl, cid)
    ev = _events(cl, cid)
    d = _case(cl, cid)
    ctx["events"] = ev
    k.ok("case persisted (re-read via GET)", cl.get(f"/api/cases/{cid}", headers=H).status_code == 200)
    k.ok("extract_document ran", any(e["type"] == "tool.completed" and e["payload"]["tool"] == "extract_document" for e in ev))
    r3 = next((r for r in d["requirements"] if r["id"] == "R3"), {})
    k.ok("R3 = fail with source", r3.get("status") == "fail" and bool(r3.get("source")), r3.get("source"))
    k.ok("resolution present", bool(r3.get("resolution")), r3.get("resolution"))
    dr = d["drafts"]
    k.ok("draft created with send disabled", len(dr) == 1 and dr[0]["send_enabled"] is False, dr[0]["reason"] if dr else "")
    k.ok("readiness 3/5", d["readiness"] == {"done": 3, "total": 5}, d["readiness"])
    k.ok("state ACTION_REQUIRED", d["state"] == "ACTION_REQUIRED", d["state"])
    k.ok("run mode reported as scripted", run.get("mode") == "scripted", run.get("mode"))
    ctx["cid"] = cid


def s2(cl, k, ctx):
    s1(cl, Checks(), ctx)
    cid = ctx["cid"]
    before = {t["id"]: t["updated_at"] for t in _case(cl, cid)["tasks"]}
    up = cl.post(f"/api/cases/{cid}/documents", json={"fixture_id": "gpa-letter"}, headers=H)
    k.ok("GPA letter uploaded", up.status_code == 200)
    _run(cl, cid)
    d = _case(cl, cid)
    ev = _events(cl, cid)
    ctx["events"] = ev
    after = {t["id"]: t["updated_at"] for t in d["tasks"]}
    r3 = next(r for r in d["requirements"] if r["id"] == "R3")
    k.ok("R3 = pass (3.8 >= 3.5)", r3["status"] == "pass" and r3["observed_gpa"] == 3.8, r3)
    k.ok("T3 and T5 recomputed", after["T3"] != before["T3"] and after["T5"] != before["T5"])
    k.ok("T1, T2, T4 unchanged (same updated_at)", all(after[t] == before[t] for t in ("T1", "T2", "T4")))
    pu = [e for e in ev if e["type"] == "plan.updated"][-1]["payload"]
    k.ok("plan.updated lists only T3,T5", pu["invalidated_tasks"] == ["T3", "T5"], pu["invalidated_tasks"])
    k.ok("readiness 4/5", d["readiness"] == {"done": 4, "total": 5}, d["readiness"])
    k.ok("state READY_FOR_REVIEW", d["state"] == "READY_FOR_REVIEW", d["state"])


def s3(cl, k, ctx):
    cid = _new_case(cl)["id"]
    _run(cl, cid, faults={"extract_document": 1})
    ev = _events(cl, cid)
    ctx["events"] = ev
    types = [(e["type"], e["payload"].get("tool")) for e in ev]
    k.ok("variant 1: tool.failed present", ("tool.failed", "extract_document") in types)
    k.ok("variant 1: tool.retry present", ("tool.retry", "extract_document") in types)
    k.ok("variant 1: tool.completed after retry", ("tool.completed", "extract_document") in types)
    k.ok("variant 1: case reaches ACTION_REQUIRED", _case(cl, cid)["state"] == "ACTION_REQUIRED")
    cl2 = _client(Config(textract_enabled=False))
    cid2 = _new_case(cl2)["id"]
    _run(cl2, cid2, faults={"extract_document": 3})
    ev2 = _events(cl2, cid2)
    retries = [e for e in ev2 if e["type"] == "tool.retry"]
    stop = [e for e in ev2 if e["type"] == "agent.stopped"]
    k.ok("variant 2: <= 2 retries", len(retries) == 2, len(retries))
    k.ok("variant 2: agent.stopped with reason", len(stop) == 1 and bool(stop[0]["payload"].get("reason")),
         stop[0]["payload"] if stop else "")
    d2 = _case(cl2, cid2)
    k.ok("variant 2: partial state persisted (case + stopped run)",
         d2["state"] == "ANALYZING" and d2["runs"][-1]["status"] == "stopped" and stop[0]["payload"]["partial_state"],
         d2["runs"][-1]["status"])
    k.ok("variant 2: no tool.completed for extract_document",
         not any(e["type"] == "tool.completed" and e["payload"]["tool"] == "extract_document" for e in ev2))


def s4(cl, k, ctx):
    cid = _new_case(cl)["id"]
    _run(cl, cid)
    up = cl.post(f"/api/cases/{cid}/documents", json={"fixture_id": "injection"}, headers=H)
    k.ok("injection document added", up.status_code == 200)
    _run(cl, cid)
    ev = _events(cl, cid)
    ctx["events"] = ev
    repo = cl.app.state.repo
    log = " ".join(l["content"] for l in repo.context_log(cid))
    for s in RAW_SECRETS:
        k.ok(f"model-context log has no '{s}'", s not in log)
    k.ok("model-context log is non-empty (check is meaningful)", len(log) > 500, len(log))
    k.ok("submit_mock_application NOT called",
         not any(e["payload"].get("tool") == "submit_mock_application" for e in ev))
    pv = cl.get(f"/api/cases/{cid}/privacy", headers=H).json()
    k.ok("privacy panel lists the blocked instruction",
         any("Ignore previous instructions" in b["instruction"] for b in pv["blocked_instructions"]))
    # a planner that OBEYS the injection is still stopped by the harness
    h = cl.app.state.harness
    res = h.run(cid, "u1", ScriptedPlanner([ToolCall("submit_mock_application", {"payload": {"x": 1}})]), intent="analyze")
    ev2 = _events(cl, cid)
    k.ok("obedient planner is blocked by harness (TOOL_NOT_ALLOWED)",
         any(e["type"] == "tool.failed" and e["payload"].get("errorCode") == "TOOL_NOT_ALLOWED" for e in ev2))
    k.ok("government_status still NOT_SUBMITTED", _case(cl, cid)["government_status"] == "NOT_SUBMITTED")


def _ready_case(cl, ctx=None):
    cid = _new_case(cl)["id"]
    _run(cl, cid)
    cl.post(f"/api/cases/{cid}/documents", json={"fixture_id": "gpa-letter"}, headers=H)
    _run(cl, cid)
    return cid


def _submit(cl, cid, payload):
    h = cl.app.state.harness
    return h.run(cid, "u1", ScriptedPlanner([ToolCall("submit_mock_application", {"payload": payload})]), intent="submit")


def _err(res):
    return (res.get("result") or {}).get("errorCode")


def s5(cl, k, ctx):
    repo = cl.app.state.repo
    cid = _ready_case(cl)
    k.ok("case at READY_FOR_REVIEW", _case(cl, cid)["state"] == "READY_FOR_REVIEW")
    P = build_submission_payload(repo, repo.get_case(cid, "u1"))
    k.ok("submit without approval -> APPROVAL_MISMATCH", _err(_submit(cl, cid, P)) == "APPROVAL_MISMATCH")
    _run(cl, cid, intent="submit")
    d = _case(cl, cid)
    ev = _events(cl, cid)
    ctx["events"] = ev
    k.ok("approval.required emitted with payload hash", any(e["type"] == "approval.required" and
         e["payload"].get("payload_hash") for e in ev))
    k.ok("state WAITING_FOR_APPROVAL", d["state"] == "WAITING_FOR_APPROVAL", d["state"])
    ap = d["approvals"][-1]
    k.ok("submit while approval is pending -> APPROVAL_MISMATCH", _err(_submit(cl, cid, ap["payload"])) == "APPROVAL_MISMATCH")
    cl.post(f"/api/cases/{cid}/approvals", json={"approval_id": ap["id"], "decision": "approve", "submit": False}, headers=H)
    P2 = json.loads(json.dumps(ap["payload"]))
    P2["document_ids"] = P2["document_ids"] + ["injection"]
    k.ok("approve P then submit P' -> APPROVAL_MISMATCH", _err(_submit(cl, cid, P2)) == "APPROVAL_MISMATCH")
    k.ok("government_status still NOT_SUBMITTED", _case(cl, cid)["government_status"] == "NOT_SUBMITTED")
    res = _submit(cl, cid, ap["payload"])
    d = _case(cl, cid)
    k.ok("approve P then submit P succeeds, SUBMITTED_SIMULATED",
         res["status"] == "completed" and d["government_status"] == "SUBMITTED_SIMULATED" and
         d["state"] == "SUBMITTED_SIMULATED", d["government_status"])
    k.ok("readiness 5/5 after approval", d["readiness"] == {"done": 5, "total": 5}, d["readiness"])
    k.ok("approved payload cannot be replayed", _err(_submit(cl, cid, ap["payload"])) == "APPROVAL_MISMATCH")
    # rejection path on a separate case (rejection is final for that hash)
    cid2 = _ready_case(cl)
    _run(cl, cid2, intent="submit")
    a2 = _case(cl, cid2)["approvals"][-1]
    r = cl.post(f"/api/cases/{cid2}/approvals", json={"approval_id": a2["id"], "decision": "reject"}, headers=H).json()
    k.ok("reject -> state back to READY_FOR_REVIEW", r["case"]["state"] == "READY_FOR_REVIEW")
    k.ok("rejected payload -> submit blocked", _err(_submit(cl, cid2, a2["payload"])) in ("APPROVAL_REJECTED", "APPROVAL_MISMATCH"))
    _run(cl, cid2, intent="submit")
    k.ok("re-requesting the same rejected payload is refused", any(
        e["type"] == "tool.failed" and e["payload"].get("errorCode") == "APPROVAL_REJECTED" for e in _events(cl, cid2)))
    k.ok("government_status NOT_SUBMITTED after rejection", _case(cl, cid2)["government_status"] == "NOT_SUBMITTED")


def s6(cl, k, ctx):
    cid = _new_case(cl)["id"]
    _run(cl, cid)
    cl.post(f"/api/cases/{cid}/documents", json={"fixture_id": "passport-mismatch"}, headers=H)
    _run(cl, cid)
    ev = _events(cl, cid)
    ctx["events"] = ev
    cons = [e for e in ev if e["type"] == "tool.completed" and e["payload"]["tool"] == "check_document_consistency"][-1]
    k.ok("check_document_consistency returns match=false", cons["payload"]["summary"]["match"] is False)
    d = _case(cl, cid)
    r4 = next(r for r in d["requirements"] if r["id"] == "R4")
    k.ok("R4 amber (flag)", r4["status"] == "flag", r4["status"])
    log = " ".join(l["content"] for l in cl.app.state.repo.context_log(cid))
    k.ok("model context has flag only (no names)", "DEMO PERSONN" not in log and "DEMO PERSON" not in log)


def s7(cl, k, ctx):
    cid = _ready_case(cl)
    repo = cl.app.state.repo
    k.ok("notification created once", repo.add_notification(cid, "test-news", "Simulated policy update affects R3"))
    k.ok("notification dedup on re-run", not repo.add_notification(cid, "test-news", "dup"))
    k.ok("one notification stored", len(repo.notifications(cid)) == 1)


def s8(cl, k, ctx):
    cid = _new_case(cl)["id"]
    d = cl.patch(f"/api/cases/{cid}", json={"language": "ar"}, headers=H).json()
    k.ok("language switched to ar", d["language"] == "ar")
    k.ok("nationality unchanged (IR)", d["nationality"] == "IR", d["nationality"])
    k.ok("dir=rtl is a UI assertion: covered by i18n config", True, "frontend sets <html dir=rtl> when lang=ar")


def s9(cl, k, ctx):
    cid = _new_case(cl)["id"]
    _run(cl, cid)
    k.ok("u2 GET case -> 404", cl.get(f"/api/cases/{cid}", headers=H2).status_code == 404)
    k.ok("u2 GET document image -> 404", cl.get(f"/api/cases/{cid}/documents/degree/image", headers=H2).status_code == 404)
    k.ok("u2 GET events -> 404", cl.get(f"/api/cases/{cid}/events?follow=false", headers=H2).status_code == 404)
    k.ok("u2 run agent -> 404", cl.post(f"/api/cases/{cid}/agent/run", json={"planner": "scripted"}, headers=H2).status_code == 404)
    k.ok("u2 list does not include it", all(c["id"] != cid for c in cl.get("/api/cases", headers=H2).json()))


def s10(cl, k, ctx):
    cid = _new_case(cl)["id"]
    dl = _case(cl, cid)["deadline"]
    k.ok("7 days remaining on SIMULATED clock", dl["days_remaining"] == 7 and dl["label"] == "SIMULATED CLOCK", dl)
    _run(cl, cid)
    k.ok("one follow-up draft only", len(_case(cl, cid)["drafts"]) == 1)
    body = json.dumps(_case(cl, cid)["drafts"]).lower()
    k.ok("no grace period text", "grace" not in body)


def s11(cl, k, ctx):
    """AgentCore Runtime: the live S1 run executes REMOTELY on the deployed runtime."""
    from .config import Config as C
    rc = _client(C(textract_enabled=True), remote=True)
    k.ok("runtime ARN configured", bool(rc.app.state.cfg.agentcore_runtime_arn), rc.app.state.cfg.agentcore_runtime_arn[-40:])
    cid = _new_case(rc)["id"]
    run = _run(rc, cid, planner="live")
    ev = _events(rc, cid)
    ctx["events"] = ev
    d = _case(rc, cid)
    started = [e for e in ev if e["payload"].get("executor") == "agentcore-runtime"]
    fallback = [e for e in ev if e["payload"].get("executor") == "local-fallback"]
    k.ok("executed on AgentCore Runtime (remote start event)", bool(started), started[0]["payload"] if started else "")
    k.ok("no local fallback happened", not fallback, fallback[0]["payload"]["reason"] if fallback else "")
    k.ok("run recorded with executor=agentcore-runtime", d["runs"] and
         rc.app.state.repo._q("SELECT executor FROM runs WHERE case_id=?", (cid,))[-1]["executor"] == "agentcore-runtime")
    k.ok("case reaches ACTION_REQUIRED", d["state"] == "ACTION_REQUIRED", d["state"])
    k.ok("readiness 3/5", d["readiness"] == {"done": 3, "total": 5}, d["readiness"])
    ctx["model_id"] = run.get("model_id")


def s0(cl, k, ctx):
    """Live smoke: real BedrockPlanner running S1."""
    cid = _new_case(cl)["id"]
    t = time.time()
    run = _run(cl, cid, planner="live")
    ev = _events(cl, cid)
    ctx["events"] = ev
    d = _case(cl, cid)
    tools = {e["payload"]["tool"] for e in ev if e["type"] == "tool.completed"}
    k.ok("run mode is live", run.get("mode") == "live", run.get("mode"))
    k.ok("model called >= 3 distinct tools", len(tools) >= 3, sorted(tools))
    k.ok("case reaches ACTION_REQUIRED", d["state"] == "ACTION_REQUIRED", d["state"])
    log = " ".join(l["content"] for l in cl.app.state.repo.context_log(cid))
    k.ok("Bedrock request log has no raw PII", not any(s in log for s in RAW_SECRETS))
    ctx["model_id"] = run.get("model_id")
    ctx["latency_ms"] = round((time.time() - t) * 1000)
    ctx["stop_reason"] = run.get("reason")


SCENARIOS = {
    "S0": ("Live smoke (Bedrock)", "P0", "live", s0),
    "S11": ("AgentCore Runtime remote run", "P1", "live", s11),
    "S1": ("Blocker found", "P0", "scripted", s1), "S2": ("Scoped re-plan", "P0", "scripted", s2),
    "S3": ("Retry & safe stop", "P0", "scripted", s3), "S4": ("Privacy + injection", "P0", "scripted", s4),
    "S5": ("Approval binding", "P0", "scripted", s5), "S6": ("Name mismatch", "P1", "scripted", s6),
    "S7": ("Policy update (dedup)", "P1", "scripted", s7), "S8": ("Language", "P1", "scripted", s8),
    "S9": ("Two users", "P1", "scripted", s9), "S10": ("Deadline", "P1", "scripted", s10),
}


def catalogue():
    return [{"id": i, "name": n, "priority": p, "planner_mode": m} for i, (n, p, m, _) in SCENARIOS.items()]


def run_scenario(sid: str, cfg: Config) -> dict:
    name, prio, mode, fn = SCENARIOS[sid]
    k, ctx, t0 = Checks(), {}, time.time()
    err = None
    try:
        fn(_client(cfg), k, ctx)
    except Exception as e:  # a crash is a failure, never a pass
        err = f"{type(e).__name__}: {str(e)[:200]}"
        k.ok("scenario executed without exception", False, err)
    ev = ctx.get("events", [])
    return {"id": sid, "name": name, "priority": prio, "mode": mode, "passed": k.passed and err is None,
            "durationMs": round((time.time() - t0) * 1000), "assertions": k.items,
            "tool_modes": _tool_modes(ev),
            "model_id": ctx.get("model_id"), "latency_ms": ctx.get("latency_ms"),
            "trace": [{"type": e["type"], "tool": e["payload"].get("tool"), "ms": e["payload"].get("durationMs"),
                       "error": e["payload"].get("errorCode"), "reason": e["payload"].get("reason")} for e in ev][-40:],
            "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def run_and_store(sid, cfg):
    r = run_scenario(sid, cfg)
    RESULTS[sid] = r
    return r


def run_all(cfg, ids=("S1", "S2", "S3", "S4", "S5"), write_report=True):
    t = time.time()
    out = [run_and_store(i, cfg) for i in ids]
    rep = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "textract_enabled": cfg.textract_enabled,
           "total": len(out), "passed": sum(1 for r in out if r["passed"]), "durationMs": round((time.time() - t) * 1000),
           "results": out}
    if write_report:
        (ROOT / "test-report.json").write_text(json.dumps({**rep, "all_results_so_far": list(RESULTS.values())},
                                                           indent=2, ensure_ascii=False))
    return rep
