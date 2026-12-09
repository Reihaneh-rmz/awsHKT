"""Backend -> AgentCore Runtime. Streams events into the existing SQLite, then imports the final case state."""
import json, uuid

from .snapshot import export_case, import_case


class RemoteUnavailable(Exception):
    pass


def invoke_remote(cfg, repo, case_id, owner, planner_kind, intent, run_id):
    import boto3
    if not cfg.agentcore_runtime_arn:
        raise RemoteUnavailable("AGENTCORE_RUNTIME_ARN not set")
    client = boto3.client("bedrock-agentcore", region_name=cfg.region)
    payload = {"case_id": case_id, "owner": owner, "planner": planner_kind, "intent": intent, "run_id": run_id,
               "textract": cfg.textract_enabled, "snapshot": export_case(repo, case_id)}
    sid = "govease-" + uuid.uuid4().hex + uuid.uuid4().hex[:8]  # >= 33 chars
    try:
        resp = client.invoke_agent_runtime(agentRuntimeArn=cfg.agentcore_runtime_arn, runtimeSessionId=sid,
                                           payload=json.dumps(payload).encode(), contentType="application/json",
                                           accept="application/json")
    except Exception as e:
        raise RemoteUnavailable(f"{type(e).__name__}: {str(e)[:300]}")
    started, final, got = None, None, 0
    body = resp["response"]
    for raw in body.iter_lines():
        line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        if not line.startswith("data:"):
            continue
        msg = json.loads(line[5:].strip())
        if isinstance(msg, str):
            msg = json.loads(msg)
        k = msg.get("kind")
        if k == "started":
            started = {**msg, "runtime_session": resp.get("runtimeSessionId", sid)}
            repo.add_event(case_id, run_id, "case.updated",
                           {"reason": "executing on AgentCore Runtime", "executor": "agentcore-runtime",
                            "runtime_host": msg.get("host"), "session": started["runtime_session"][:20] + "…"})
        elif k == "event":
            e = msg["event"]
            repo.add_event(case_id, run_id, e["type"], e["payload"])
            got += 1
        elif k == "error":
            raise RemoteUnavailable(msg["error"])
        elif k == "final":
            final = msg
    if not final:
        raise RemoteUnavailable("stream ended without final message" + (f" after {got} events" if got else ""))
    import_case(repo, final["snapshot"], case_id)
    for l in final["context_log"]:
        repo.log_context(case_id, run_id, l["step"], l["kind"], l["content"])
    for r in final["runs"]:
        repo._x("INSERT OR REPLACE INTO runs(id,case_id,mode,model_id,status,reason,started_at,ended_at,tool_calls,distinct_tools,executor)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)", (r["id"], case_id, r["mode"], r["model_id"], r["status"], r["reason"],
                 r["started_at"], r["ended_at"], r["tool_calls"], json.dumps(r["distinct_tools"]), "agentcore-runtime"))
    for c in final["checkpoints"]:
        repo.add_checkpoint(case_id, run_id, c["step"], json.loads(c["data"]))
    return {**final["result"], "executor": "agentcore-runtime", "started": started, "model_id": final.get("model_id"),
            "runtime_ms": final.get("runtime_ms")}
