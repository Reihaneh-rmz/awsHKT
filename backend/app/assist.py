"""Home-page assistant: real Bedrock Converse call. Answers general questions; calls open_case only when the
question matches a supported service (today: Golden Visa for graduates)."""
import re, time

SYSTEM = """You are GovEase, an assistant for UAE government services. This is a hackathon demo with synthetic data.
- Answer general questions briefly (max 120 words) and say facts must be verified on official sites (u.ae, icp.gov.ae).
- Never invent fees, processing times or legal rules. If unsure, say so.
- The ONLY service you can open a case for is "golden-visa-graduate" (UAE Golden Visa / Golden Residency for
  university graduates). If the user wants to apply for, check eligibility for, or start that service, call open_case.
- For any other service, explain it is not supported in this demo yet ("Coming soon") and answer what you can.
- Reply in the same language as the user (Arabic, Persian or English)."""

TOOL = {"tools": [{"toolSpec": {"name": "open_case", "description": "Open a Golden Visa (graduate) case for the user.",
        "inputSchema": {"json": {"type": "object", "properties": {
            "service_id": {"type": "string", "enum": ["golden-visa-graduate"]},
            "reason": {"type": "string", "description": "one short sentence why this service matches"}},
            "required": ["service_id", "reason"]}}}}]}

_MODEL = {}

KEYWORDS = re.compile(r"golden|visa|residen|إقامة|الذهبية|اقامت|طلایی|ویزا", re.I)


def ask(cfg, question: str, client=None) -> dict:
    import boto3
    from .planners import discover_model_id
    t = time.time()
    try:
        model = cfg.model_id or _MODEL.get("id") or _MODEL.setdefault("id", discover_model_id(cfg.region))
        br = client or boto3.client("bedrock-runtime", region_name=cfg.region)
        r = br.converse(modelId=model, system=[{"text": SYSTEM}],
                        messages=[{"role": "user", "content": [{"text": question[:1000]}]}],
                        toolConfig=TOOL, inferenceConfig={"maxTokens": 500})
        blocks = r["output"]["message"]["content"]
        text = " ".join(b.get("text", "") for b in blocks).strip()
        call = next((b["toolUse"] for b in blocks if "toolUse" in b), None)
        return {"mode": "live", "model_id": model, "latency_ms": round((time.time() - t) * 1000),
                "answer": text, "open_case": bool(call),
                "service_id": call["input"].get("service_id") if call else None,
                "reason": call["input"].get("reason") if call else None}
    except Exception as e:  # Bedrock unavailable: labelled keyword fallback, never presented as AI
        hit = bool(KEYWORDS.search(question))
        return {"mode": "fallback", "model_id": None, "latency_ms": round((time.time() - t) * 1000),
                "error": type(e).__name__, "open_case": hit, "service_id": "golden-visa-graduate" if hit else None,
                "answer": "" if hit else "The AI assistant is unavailable right now. This demo supports the "
                                         "Golden Visa (graduate) service only.", "reason": "keyword match (no AI)"}
