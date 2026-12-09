import asyncio, json, threading
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import fixtures, scenarios
from .config import ROOT, Config
from .db import Repo
from .harness import Harness
from .planners import BedrockPlanner, ScriptedPlanner, ToolCall, default_script
from .privacy import mask_fields, mask_value
from .tools import deadline_info


RESOLUTIONS = {
    "R3.not_supplied": "Ask your university for an official letter stating your numerical GPA and scale, then upload it.",
    "R3.below_minimum": "The GPA is below the synthetic minimum. Check whether another qualifying route applies.",
    "R4.name_mismatch": "Names differ between documents. Ask the issuing office to correct or confirm the spelling.",
    "R1.missing_document": "Upload a passport copy.",
    "R2.missing_document": "Upload your degree certificate.",
}


class GoalIn(BaseModel):
    goal: str


class DocIn(BaseModel):
    fixture_id: str


class RunIn(BaseModel):
    planner: str = "live"          # live | scripted
    intent: str = "analyze"        # analyze | submit
    wait: bool = False
    faults: dict | None = None     # honoured only when test hooks are enabled
    executor: str = "auto"         # auto (AgentCore if configured) | agentcore | local


class ApprovalIn(BaseModel):
    approval_id: str
    decision: str                  # approve | reject
    submit: bool = True            # approve + run the simulated submission (False only for tests)


class AskIn(BaseModel):
    question: str


class LangIn(BaseModel):
    language: str


def create_app(cfg: Config | None = None, textract=None, bedrock_client=None) -> FastAPI:
    cfg = cfg or Config()
    fx = fixtures.load(cfg.fixtures_path)
    repo = Repo(cfg.db_path)
    harness = Harness(repo, cfg, fx, textract)
    app = FastAPI(title="GovEase", version="0.1")
    app.state.repo, app.state.harness, app.state.cfg, app.state.fx = repo, harness, cfg, fx
    running: set[str] = set()
    users = {u["id"] for u in fx["users"]}

    def user(x_demo_user: str | None = Header(default=None)) -> str:
        if x_demo_user not in users:
            raise HTTPException(401, "X-Demo-User header required (u1 or u2, synthetic users)")
        return x_demo_user

    def own_case(case_id: str, u: str) -> dict:
        c = repo.get_case(case_id, u)
        if not c:
            raise HTTPException(404, "case not found")
        return c

    # ------------------------------------------------------------ views
    def doc_view(case, d, reqs):
        raw = d["fields_raw"]
        if raw is None:
            return {"id": d["id"], "type": d["type"], "extracted": False, "synthetic": bool(d["synthetic"]),
                    "has_image": bool(d["file"]), "fields": [], "missing_fields": [], "blocked": []}
        r = {x["id"]: x for x in reqs}
        min_gpa = next((q.get("min_gpa") for q in fx["policy"]["requirements"] if q["id"] == "R3"), 3.5)
        fields, missing = [], []
        for k, v in raw.items():
            if k in ("note", "gpa_scale"):
                continue
            status, note = "green", None
            if v is None:
                status, note = "red", "not supplied"
            elif k == "gpa" and isinstance(v, (int, float)) and v * 4.0 / (raw.get("gpa_scale") or 4.0) < min_gpa:
                status, note = "red", "below minimum"
            elif k == "name" and r.get("R4", {}).get("status") == "flag":
                status, note = "amber", "name differs between documents"
            box = d["boxes"].get(k)
            item = {"key": k, "value": mask_value(k, v) if v is not None else None, "status": status,
                    "note": note, "box": box}
            fields.append(item)
            if not box:
                missing.append(item)
        return {"id": d["id"], "type": d["type"], "extracted": True, "mode": d["mode"],
                "box_source": "textract" if d["mode"] == "live" else "fixture geometry",
                "synthetic": bool(d["synthetic"]), "has_image": bool(d["file"]), "fields": fields,
                "missing_fields": missing, "blocked": d["blocked"]}

    MISSING = {"missing_document": "Document not uploaded", "not_analyzed": "Uploaded, not yet scanned",
               "not_supplied": "Numeric GPA not shown on any document", "below_minimum": "GPA below synthetic minimum",
               "not_enough_documents": "Need two documents with a name to compare", "name_mismatch": "Names differ"}
    NEEDS = {"passport": "Passport copy", "degree_certificate": "Degree certificate",
             "*": "Two documents showing your name"}

    def checklist(cid, reqs):
        done = {r["id"]: r for r in reqs}
        out = []
        for q in fx["policy"]["requirements"]:
            r = done.get(q["id"])
            dt = q["document_type"]
            need = ("Degree certificate or GPA letter showing numeric GPA >= %s" % q.get("min_gpa")
                    if isinstance(dt, list) else NEEDS.get(dt, dt))
            reason = r["detail"].get("reason") if r else None
            out.append({"id": q["id"], "text": q["text"], "needs": need, "synthetic": True,
                        "status": r["status"] if r else "pending",
                        "missing": None if (r and r["status"] == "pass") else (MISSING.get(reason, reason) if r else "Not checked yet")})
        return out

    def case_view(case):
        cid = case["id"]
        reqs = repo.requirements(cid)
        pol = {p["id"]: p for p in fx["policy"]["requirements"]}
        return {
            "id": cid, "goal": case["goal"], "service_id": case["service_id"], "state": case["state"],
            "internal_status": case["internal_status"], "government_status": case["government_status"],
            "nationality": case["nationality"], "language": case["language"],
            "readiness": repo.readiness(cid),
            "deadline": deadline_info(fx, case),
            "tasks": repo.tasks(cid),
            "requirements": [{"id": r["id"], "text": pol[r["id"]]["text"], "status": r["status"],
                              "reason": r["detail"].get("reason"), "min_gpa": r["detail"].get("min_gpa"),
                              "observed_gpa": r["detail"].get("observed_gpa"),
                              "source": fx["policy"]["source"], "synthetic": True,
                              "resolution_key": f"{r['id']}.{r['detail'].get('reason')}" if r["status"] != "pass" else None,
                              "resolution": RESOLUTIONS.get(f"{r['id']}.{r['detail'].get('reason')}")
                              if r["status"] != "pass" else None} for r in reqs],
            "checklist": checklist(cid, reqs),
            "documents": [doc_view(case, d, reqs) for d in repo.documents(cid)],
            "drafts": repo.drafts(cid),
            "approvals": [{k: a[k] for k in ("id", "status", "payload_hash", "payload", "approved_by")}
                          for a in repo.approvals(cid)],
            "runs": repo.runs(cid),
            "provider": {"name": fx["provider"]["name"], "verified_contact": False, "synthetic": True},
            "sim_clock": fx["sim_clock"],
            "running": cid in running,
        }

    # ------------------------------------------------------------ routes
    @app.get("/api/config")
    def get_config():
        mid = cfg.model_id or app.state.__dict__.get("model_cache")
        if not mid:
            try:
                from .planners import discover_model_id
                mid = discover_model_id(cfg.region)
            except Exception as e:
                mid = f"unavailable ({type(e).__name__})"
            else:
                app.state.model_cache = mid
        return {"region": cfg.region, "model_id": mid,
                "agentcore_runtime": (cfg.agentcore_runtime_arn.split("/")[-1] if cfg.agentcore_runtime_arn
                                      and cfg.agentcore_runtime_arn != "off" else None), "textract_enabled": cfg.textract_enabled,
                "sim_clock": fx["sim_clock"], "users": fx["users"], "test_hooks": cfg.enable_test_hooks,
                "limits": vars(cfg.limits), "available_documents": [
                    {"id": d["id"], "type": d["type"]} for d in fx["documents"]]}

    @app.post("/api/assist")
    def assist(body: AskIn, u: str = Depends(user)):
        from .assist import ask
        q = body.question.strip()
        if not q:
            raise HTTPException(422, "question required")
        return ask(cfg, q, bedrock_client)

    @app.post("/api/cases")
    def post_case(body: GoalIn, u: str = Depends(user)):
        goal = body.goal.strip()[:300]
        if not goal:
            raise HTTPException(422, "goal required")
        res = harness.run(None, u, ScriptedPlanner([ToolCall("create_case", {"goal": goal})]), intent="create")
        return case_view(repo.get_case(res["case_id"], u))

    @app.get("/api/cases")
    def list_cases(u: str = Depends(user)):
        return [{"id": c["id"], "goal": c["goal"], "state": c["state"], "service_id": c["service_id"],
                 "readiness": repo.readiness(c["id"]), "government_status": c["government_status"]}
                for c in repo.list_cases(u)]

    @app.get("/api/cases/{case_id}")
    def get_case(case_id: str, u: str = Depends(user)):
        return case_view(own_case(case_id, u))

    @app.patch("/api/cases/{case_id}")
    def patch_case(case_id: str, body: LangIn, u: str = Depends(user)):
        own_case(case_id, u)
        if body.language not in ("en", "ar"):
            raise HTTPException(422, "language must be en or ar")
        repo._x("UPDATE cases SET language=? WHERE id=?", (body.language, case_id))  # nationality untouched
        return case_view(own_case(case_id, u))

    @app.post("/api/cases/{case_id}/documents")
    def add_document(case_id: str, body: DocIn, u: str = Depends(user)):
        case = own_case(case_id, u)
        d = fixtures.doc_fixture(fx, body.fixture_id)
        if not d:
            raise HTTPException(422, "unknown synthetic document")
        if not repo.add_document(case_id, d["id"], d["type"], d.get("file")):
            raise HTTPException(409, "document already in case")
        repo.add_event(case_id, None, "case.updated", {"reason": "document.added", "document_id": d["id"],
                                                       "state": case["state"]})
        return case_view(own_case(case_id, u))

    @app.get("/api/cases/{case_id}/documents/{doc_id}/image")
    def doc_image(case_id: str, doc_id: str, u: str = Depends(user)):
        own_case(case_id, u)
        d = repo.document(case_id, doc_id)
        if not d or not d["file"]:
            raise HTTPException(404, "no image")
        return FileResponse(ROOT / d["file"], media_type="image/png")

    def make_planner(kind: str, context: dict, intent: str):
        if kind == "scripted":
            return default_script(context, intent)
        try:
            return BedrockPlanner(cfg, harness.registry, bedrock_client)
        except Exception as e:
            raise HTTPException(503, f"Bedrock unavailable ({type(e).__name__}). Use planner=scripted (labelled scripted).")

    @app.post("/api/cases/{case_id}/agent/run")
    def agent_run(case_id: str, body: RunIn, u: str = Depends(user)):
        case = own_case(case_id, u)
        if body.intent not in ("analyze", "submit"):
            raise HTTPException(422, "intent must be analyze or submit")
        if case_id in running:
            raise HTTPException(409, "a run is already active for this case")
        faults = body.faults if (body.faults and cfg.enable_test_hooks) else None
        ctx = harness.build_context(case, u, [], body.intent, cfg.limits.max_tool_calls)
        planner = make_planner(body.planner, ctx, body.intent)
        import uuid
        run_id = "run-" + uuid.uuid4().hex[:8]
        out = {}

        use_remote = body.executor == "agentcore" or (body.executor == "auto" and cfg.agentcore_runtime_arn and not faults)

        def work():
            running.add(case_id)
            try:
                if use_remote:
                    from .agentcore_client import RemoteUnavailable, invoke_remote
                    try:
                        out.update(invoke_remote(cfg, repo, case_id, u, body.planner, body.intent, run_id))
                        return
                    except RemoteUnavailable as e:  # preserve the demo: fall back to the local harness, say so
                        repo.add_event(case_id, run_id, "case.updated",
                                       {"reason": f"AgentCore Runtime unavailable, running locally: {str(e)[:160]}",
                                        "executor": "local-fallback"})
                        planner_local = make_planner(body.planner, harness.build_context(
                            own_case(case_id, u), u, [], body.intent, cfg.limits.max_tool_calls), body.intent)
                        out.update(harness.run(case_id, u, planner_local, body.intent, run_id=run_id))
                        out["executor"] = "local-fallback"
                        return
                out.update(harness.run(case_id, u, planner, body.intent, faults=faults, run_id=run_id))
                out["executor"] = "local"
            except Exception as e:
                repo.add_event(case_id, run_id, "agent.stopped", {"reason": f"internal_error:{type(e).__name__}"})
            finally:
                running.discard(case_id)

        running.add(case_id)  # reserve before thread starts
        th = threading.Thread(target=work, daemon=True)
        th.start()
        if body.wait:
            th.join(timeout=cfg.limits.run_timeout_s + 30)
            return {"run_id": run_id, "mode": planner.mode, "model_id": planner.model_id, **out,
                    "case": case_view(own_case(case_id, u))}
        return {"run_id": run_id, "mode": planner.mode, "model_id": planner.model_id}

    @app.post("/api/cases/{case_id}/approvals")
    def post_approval(case_id: str, body: ApprovalIn, u: str = Depends(user)):
        case = own_case(case_id, u)
        a = next((x for x in repo.approvals(case_id) if x["id"] == body.approval_id), None)
        if not a:
            raise HTTPException(404, "approval not found")
        if a["status"] != "pending":
            raise HTTPException(409, f"approval already {a['status']}")
        if body.decision == "reject":
            repo.decide_approval(a["id"], "rejected", u)
            repo.set_state(case_id, "READY_FOR_REVIEW")
            repo.add_event(case_id, None, "case.updated", {"state": "READY_FOR_REVIEW", "reason": "approval.rejected",
                                                           "payload_hash": a["payload_hash"]})
            return {"decision": "rejected", "case": case_view(own_case(case_id, u))}
        if body.decision != "approve":
            raise HTTPException(422, "decision must be approve or reject")
        repo.decide_approval(a["id"], "approved", u)
        if not body.submit:
            return {"decision": "approved", "submission": None, "case": case_view(own_case(case_id, u))}
        res = harness.run(case_id, u, ScriptedPlanner([ToolCall("submit_mock_application", {"payload": a["payload"]})]),
                          intent="submit")
        return {"decision": "approved", "submission": res, "case": case_view(own_case(case_id, u))}

    @app.get("/api/cases/{case_id}/events")
    async def events(case_id: str, request: Request, follow: bool = True, u: str = Depends(user)):
        own_case(case_id, u)
        last = int(request.headers.get("last-event-id", "0") or 0)

        def fmt(e):
            return f"id: {e['seq']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"

        async def gen():
            nonlocal last
            while True:
                for e in repo.events(case_id, last):
                    last = e["seq"]
                    yield fmt(e)
                if not follow or await request.is_disconnected():
                    return
                yield ": keepalive\n\n"
                await asyncio.sleep(0.3)
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/cases/{case_id}/privacy")
    def privacy(case_id: str, u: str = Depends(user)):
        case = own_case(case_id, u)
        docs, blocked = [], []
        for d in repo.documents(case_id):
            if d["extracted"]:
                allow = fx["field_allowlist_for_model"].get(d["type"], [])
                docs.append({"id": d["id"], "type": d["type"],
                             "model_sees": mask_fields(d["type"], d["fields_raw"], fx["field_allowlist_for_model"]),
                             "fields": [{"key": k, "sent_to_model": k in allow and k not in ("note",),
                                         "preview": ("[free text withheld]" if k == "note" else mask_value(k, v))}
                                        for k, v in d["fields_raw"].items()]})
                for b in d["blocked"]:
                    blocked.append({"document_id": d["id"], **b})
        log = repo.context_log(case_id)
        return {"documents": docs, "blocked_instructions": blocked,
                "model_context": [{"run_id": l["run_id"], "step": l["step"], "kind": l["kind"],
                                   "content": l["content"], "ts": l["ts"]} for l in log[-8:]],
                "context_entries_total": len(log),
                "rules": ["Allowlist then mask before any model call", "Free text is never sent",
                          "Raw comparisons run in code; the model gets flags only"]}

    # ------------------------------------------------------------ Test Lab
    @app.get("/api/test/scenarios")
    def t_list(u: str = Depends(user)):
        return scenarios.catalogue()

    @app.post("/api/test/scenarios/{sid}/run")
    def t_run(sid: str, u: str = Depends(user)):
        if sid not in scenarios.SCENARIOS:
            raise HTTPException(404, "unknown scenario")
        return scenarios.run_and_store(sid, cfg)

    @app.post("/api/test/run-all")
    def t_all(u: str = Depends(user)):
        return scenarios.run_all(cfg)

    @app.get("/api/test/results")
    def t_results(u: str = Depends(user)):
        return scenarios.RESULTS

    # ------------------------------------------------------------ frontend
    dist = ROOT / "frontend" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return app


app = None


def get_app():
    global app
    if app is None:
        app = create_app()
    return app
