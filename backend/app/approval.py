import hashlib, json


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def build_submission_payload(repo, case) -> dict:
    """Deterministic, PII-free payload built by code from current case state."""
    reqs = {r["id"]: r["status"] for r in repo.requirements(case["id"])}
    return {
        "case_id": case["id"],
        "service_id": case["service_id"],
        "document_ids": sorted(d["id"] for d in repo.documents(case["id"]) if d["extracted"]),
        "requirements": dict(sorted(reqs.items())),
        "applicant": "[NAME]",
        "simulated": True,
    }
