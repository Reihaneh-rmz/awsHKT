"""AgentCore Runtime entrypoint: runs the SAME GovEase harness remotely and streams events back.
Layout inside the code zip mirrors the repo: backend/app/*, fixtures/*, main.py"""
import os, sys, threading, time, uuid, socket

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
from bedrock_agentcore import BedrockAgentCoreApp  # noqa: E402

from app import fixtures  # noqa: E402
from app.config import Config  # noqa: E402
from app.db import Repo  # noqa: E402
from app.harness import Harness  # noqa: E402
from app.planners import BedrockPlanner, default_script  # noqa: E402
from app.snapshot import export_case, import_case  # noqa: E402

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke(payload, context=None):
    t0 = time.time()
    case_id, owner = payload["case_id"], payload["owner"]
    intent, kind, run_id = payload.get("intent", "analyze"), payload.get("planner", "live"), payload["run_id"]
    cfg = Config(db_path=f"/tmp/govease-{uuid.uuid4().hex[:8]}.db", textract_enabled=payload.get("textract", True))
    fx = fixtures.load(cfg.fixtures_path)
    repo = Repo(cfg.db_path)
    import_case(repo, payload["snapshot"], case_id)
    harness = Harness(repo, cfg, fx)
    yield {"kind": "started", "executor": "agentcore-runtime", "host": socket.gethostname(),
           "session_id": getattr(context, "session_id", None), "python": sys.version.split()[0],
           "execution_env": os.environ.get("AWS_EXECUTION_ENV"), "region": os.environ.get("AWS_REGION")}
    case = repo.get_case(case_id, owner)
    try:
        planner = (BedrockPlanner(cfg, harness.registry) if kind == "live" else
                   default_script(harness.build_context(case, owner, [], intent, cfg.limits.max_tool_calls), intent))
    except Exception as e:
        yield {"kind": "error", "error": f"planner_init:{type(e).__name__}:{str(e)[:200]}"}
        return
    out = {}

    def work():
        try:
            out.update(harness.run(case_id, owner, planner, intent, run_id=run_id))
        except Exception as e:  # never leak internals
            out["error"] = type(e).__name__

    th = threading.Thread(target=work, daemon=True)
    th.start()
    last = 0
    while True:
        alive = th.is_alive()
        for e in repo.events(case_id, last):
            last = e["seq"]
            yield {"kind": "event", "event": e}
        if not alive:
            break
        time.sleep(0.15)
    yield {"kind": "final", "result": out, "snapshot": export_case(repo, case_id),
           "context_log": repo.context_log(case_id), "runs": repo.runs(case_id),
           "checkpoints": repo.checkpoints(case_id), "model_id": getattr(planner, "model_id", None),
           "runtime_ms": round((time.time() - t0) * 1000)}


if __name__ == "__main__":
    app.run()
