"""Local typed tool registry (AgentCore Gateway fallback). Each tool: name, JSON schema, category, handler."""
import re, time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable

from . import fixtures
from .approval import build_submission_payload, payload_hash
from .privacy import detect_injection, mask_fields
from .states import InvalidTransition


class ToolError(Exception):
    def __init__(self, code: str, message: str = "", retryable: bool = False):
        super().__init__(message or code)
        self.code, self.message, self.retryable = code, message or code, retryable


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict
    category: str  # read | draft | sensitive_read | external_write
    handler: Callable


@dataclass
class ToolContext:
    repo: object
    cfg: object
    fx: dict
    owner: str
    case_id: str | None = None
    run_id: str = ""
    faults: dict = field(default_factory=dict)  # test hooks: tool -> remaining forced retryable failures
    textract: Callable | None = None

    @property
    def case(self):
        return self.repo.get_case(self.case_id, self.owner)


def _obj(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or [], "additionalProperties": False}


def result(data, mode="live", sources=None):
    return {"data": data, "mode": mode, "sources": sources or []}


def policy_source(fx, rid=None):
    p = fx["policy"]
    return {"label": f"{p['id']}{' ' + rid if rid else ''} (Synthetic fixture)", "synthetic": True, "detail": p["source"]}


# ---------------------------------------------------------------- tools
def create_case(ctx, args):
    fx, c = ctx.fx, ctx.fx["case"]
    case = ctx.repo.create_case(ctx.owner, args["goal"], c["service_id"], c["nationality"], c["language"],
                                c["visa_expiry_date"], fx["task_graph"]["tasks"])
    for did in c["initial_documents"]:
        d = fixtures.doc_fixture(fx, did)
        ctx.repo.add_document(case["id"], did, d["type"], d.get("file"))
    ctx.case_id = case["id"]
    return result({"case_id": case["id"], "state": case["state"], "service_id": case["service_id"]}, "simulated")


def deadline_info(fx, case):
    now = datetime.fromisoformat(fx["sim_clock"]["now"]).date()
    exp = date.fromisoformat(case["visa_expiry_date"])
    return {"simulated_clock": fx["sim_clock"]["now"], "label": fx["sim_clock"]["label"],
            "visa_expiry_date": case["visa_expiry_date"], "days_remaining": (exp - now).days}


def get_case_state(ctx, args):
    case, repo = ctx.case, ctx.repo
    return result({
        "case_id": case["id"], "state": case["state"], "government_status": case["government_status"],
        "readiness": repo.readiness(case["id"]),
        "tasks": [{"id": t["id"], "title": t["title"], "status": t["status"]} for t in repo.tasks(case["id"])],
        "requirements": [{"id": r["id"], "status": r["status"]} for r in repo.requirements(case["id"])],
        "documents": [{"id": d["id"], "type": d["type"], "extracted": bool(d["extracted"])}
                      for d in repo.documents(case["id"])],
        "drafts": len(repo.drafts(case["id"])),
        "deadline": deadline_info(ctx.fx, case),
    }, "live")


_LABELS = {"name": "name", "degree": "degree", "classification": "classification", "numerical gpa": "gpa"}


def _parse_textract_lines(lines):
    fields, boxes = {}, {}
    for text, bb in lines:
        m = re.match(r"^\s*([A-Za-z ]+?)\s*:\s*(.+?)\s*$", text)
        if not m:
            continue
        key = _LABELS.get(m.group(1).strip().lower())
        if not key:
            continue
        val = m.group(2)
        boxes[key] = bb
        if key == "gpa":
            g = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*(?:/\s*([0-9]+(?:\.[0-9]+)?))?", val)
            fields["gpa"] = float(g.group(1)) if g else None
            if g and g.group(2):
                fields["gpa_scale"] = float(g.group(2))
        else:
            fields[key] = val
    return fields, boxes


def textract_png(path, region):
    import boto3
    from botocore.exceptions import ClientError
    try:
        tx = boto3.client("textract", region_name=region)
        with open(path, "rb") as f:
            r = tx.analyze_document(Document={"Bytes": f.read()}, FeatureTypes=["FORMS"])
    except ClientError as e:
        code = e.response["Error"]["Code"]
        raise ToolError("TEXTRACT_" + code, str(e)[:160],
                        retryable=code in ("ThrottlingException", "ProvisionedThroughputExceededException",
                                           "InternalServerError"))
    lines = []
    for b in r["Blocks"]:
        if b["BlockType"] == "LINE":
            bb = b["Geometry"]["BoundingBox"]
            lines.append((b["Text"], [bb["Left"], bb["Top"], bb["Width"], bb["Height"]]))
    return _parse_textract_lines(lines)


def extract_document(ctx, args):
    repo, case = ctx.repo, ctx.case
    doc = repo.document(case["id"], args["document_id"])
    if not doc:
        raise ToolError("DOCUMENT_NOT_FOUND", args["document_id"])
    if doc["extracted"]:
        return result({"document_id": doc["id"], "document_type": doc["type"], "cached": True,
                       "extraction_mode": doc["mode"],
                       "missing_fields": [k for k, v in doc["fields_raw"].items() if v is None]}, doc["mode"])
    fxd = fixtures.doc_fixture(ctx.fx, doc["id"])
    mode, fields, boxes = "fixture", dict(fxd["fields"]), {}
    path = fixtures.doc_file(fxd)
    if path and ctx.cfg.textract_enabled:
        try:
            tf, tb = (ctx.textract or textract_png)(path, ctx.cfg.region)
            if tf:
                fields, boxes, mode = tf, tb, "live"
                for k in fxd["fields"]:  # expected field Textract did not find -> missing, not invented
                    fields.setdefault(k, None)
        except ToolError as e:
            if e.retryable:
                raise
            mode = "fixture"  # Textract denied/unavailable -> labelled fixture fallback
    if mode == "fixture" and path:
        boxes = {k: v for k, v in (fxd.get("fallback_boxes") or {}).items() if not k.startswith("_")}
    blocked = detect_injection(fields)
    repo.save_extraction(case["id"], doc["id"], fields, boxes, mode, blocked)
    return result({"document_id": doc["id"], "document_type": doc["type"], "cached": False,
                   "extraction_mode": mode, "fields_extracted": len([v for v in fields.values() if v is not None]),
                   "missing_fields": [k for k, v in fields.items() if v is None],
                   "untrusted_instructions_blocked": len(blocked)}, mode)


def get_masked_document_fields(ctx, args):
    doc = ctx.repo.document(ctx.case_id, args["document_id"])
    if not doc:
        raise ToolError("DOCUMENT_NOT_FOUND", args["document_id"])
    if not doc["extracted"]:
        raise ToolError("NOT_EXTRACTED", "run extract_document first")
    allow = ctx.fx["field_allowlist_for_model"]
    masked = mask_fields(doc["type"], doc["fields_raw"], allow)
    return result({"document_id": doc["id"], "document_type": doc["type"], "fields": masked,
                   "fields_withheld": len(doc["fields_raw"]) - len(masked),
                   "free_text_withheld": bool(doc["blocked"])}, "live")


KNOWN_TYPES = {"passport", "degree_certificate", "gpa_letter"}


def _names(repo, case_id):
    return [(d["id"], d["fields_raw"]["name"]) for d in repo.documents(case_id)
            if d["extracted"] and d["type"] in KNOWN_TYPES and d["fields_raw"].get("name")]


def check_document_consistency(ctx, args):
    names = _names(ctx.repo, ctx.case_id)  # RAW comparison happens here, in trusted code
    if len(names) < 2:
        return result({"match": None, "field": "name", "documents_compared": len(names)}, "live")
    return result({"match": len({n for _, n in names}) == 1, "field": "name",
                   "documents_compared": len(names)}, "live")


def retrieve_policy(ctx, args):
    p = ctx.fx["policy"]
    reqs = [r for r in p["requirements"] if not args.get("requirement_id") or r["id"] == args["requirement_id"]]
    return result({"policy_id": p["id"], "synthetic": True, "source": p["source"], "requirements": reqs},
                  "fixture", [policy_source(ctx.fx)])


def _evaluate(ctx):
    repo, cid, pol = ctx.repo, ctx.case_id, ctx.fx["policy"]
    docs = [d for d in repo.documents(cid) if d["type"] in KNOWN_TYPES]
    ext = [d for d in docs if d["extracted"]]
    out = {}
    for r in pol["requirements"]:
        rid, status, reason, extra = r["id"], "pass", "ok", {}
        if r["check"] == "present":
            same = [d for d in docs if d["type"] == r["document_type"]]
            if not same:
                status, reason = "fail", "missing_document"
            elif not any(d["extracted"] for d in same):
                status, reason = "fail", "not_analyzed"
        elif r["check"] == "gpa_numeric":
            best = None
            for d in ext:
                if d["type"] in r["document_type"] and isinstance(d["fields_raw"].get("gpa"), (int, float)):
                    scale = d["fields_raw"].get("gpa_scale") or 4.0
                    g = d["fields_raw"]["gpa"] * 4.0 / scale
                    best = g if best is None else max(best, g)
            extra = {"min_gpa": r["min_gpa"]}
            if best is None:
                status, reason = "fail", "not_supplied"
            elif best < r["min_gpa"]:
                status, reason, extra["observed_gpa"] = "fail", "below_minimum", round(best, 2)
            else:
                extra["observed_gpa"] = round(best, 2)
        elif r["check"] == "name_match":
            names = _names(repo, cid)
            if len(names) < 2:
                status, reason = "fail", "not_enough_documents"
            elif len({n for _, n in names}) > 1:
                status, reason = "flag", "name_mismatch"
        out[rid] = {"id": rid, "text": r["text"], "status": status, "reason": reason, **extra}
    return out


def check_requirements(ctx, args):
    res = _evaluate(ctx)
    prior = {r["id"]: r for r in ctx.repo.requirements(ctx.case_id)}
    items = []
    for rid, r in res.items():
        ctx.repo.save_requirement(ctx.case_id, rid, r["status"], r)
        changed = prior.get(rid, {}).get("assessed_status") != r["status"]
        items.append({**r, "changed_since_last_assessment": changed,
                      "source": f"{ctx.fx['policy']['id']} {rid}", "synthetic": True})
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("pass", "fail", "flag")}
    return result({"requirements": items, "summary": summary}, "live",
                  [policy_source(ctx.fx, i["id"]) for i in items if i["status"] != "pass"] or [policy_source(ctx.fx)])


def _task_status(task, reqs, submitted):
    deps = [reqs.get(d, "fail") for d in task["depends_on"]]
    if task["id"] == "T5":
        if submitted:
            return "done"
        return "ready" if all(x == "pass" for x in deps) else "blocked"
    return "done" if all(x == "pass" for x in deps) else "blocked"


def reassess_case(ctx, args):
    repo, case = ctx.repo, ctx.case
    reqs = repo.requirements(case["id"])
    if not reqs:
        raise ToolError("NO_REQUIREMENT_RESULTS", "run check_requirements first")
    status = {r["id"]: r["status"] for r in reqs}
    changed = sorted(r["id"] for r in reqs if r["status"] != r["assessed_status"])
    submitted = case["government_status"] == "SUBMITTED_SIMULATED"
    invalid, kept = [], []
    for t in repo.tasks(case["id"]):
        if set(t["depends_on"]) & set(changed):
            repo.set_task(case["id"], t["id"], _task_status(t, status, submitted))
            invalid.append(t["id"])
        else:
            kept.append(t["id"])
    for rid in changed:
        repo.mark_assessed(case["id"], rid)
    new_state = case["state"]
    if case["state"] == "ANALYZING":
        new_state = "ACTION_REQUIRED" if any(s in ("fail", "flag") for s in status.values()) else "READY_FOR_REVIEW"
        repo.set_state(case["id"], new_state)
    return result({"changed_requirements": changed, "invalidated_tasks": invalid, "unchanged_tasks": kept,
                   "readiness": repo.readiness(case["id"]), "state": new_state}, "live")


_DRAFTS = {
    "en": ("Request for numeric GPA evidence",
           "Dear Help Desk,\n\nI am [NAME], a graduate of your MSc programme. For a residency application I need an "
           "official letter stating my numerical GPA and its scale (my certificate does not show it).\n\n"
           "Could you please issue this letter?\n\nThank you,\n[NAME]"),
    "ar": ("طلب إثبات المعدل التراكمي الرقمي",
           "السادة مكتب المساعدة المحترمون،\n\nأنا [NAME]، خريج/ة برنامج الماجستير لديكم. أحتاج لطلب إقامة إلى خطاب رسمي "
           "يوضح معدلي التراكمي الرقمي وسلّمه (شهادتي لا تتضمنه).\n\nنرجو التكرم بإصدار الخطاب.\n\nشكراً،\n[NAME]"),
}


def prepare_communication(ctx, args):
    case, prov = ctx.case, ctx.fx["provider"]
    channel = args["channel"]
    for d in ctx.repo.drafts(case["id"]):
        if d["channel"] == channel and d["subject"] in (_DRAFTS["en"][0], _DRAFTS["ar"][0]):
            return result({"draft_id": d["id"], "channel": channel, "send_enabled": d["send_enabled"],
                           "reason": d["reason"], "already_existed": True}, "simulated")
    verified = bool((prov.get("email") if channel == "email" else prov.get("phone")) and
                    (channel == "email" or prov.get("whatsapp_verified")))
    subj, body = _DRAFTS.get(case["language"], _DRAFTS["en"])
    d = {"channel": channel, "recipient": prov["name"], "subject": subj, "body": body,
         "send_enabled": verified, "reason": "" if verified else "No verified contact: draft only, send disabled"}
    did = ctx.repo.add_draft(case["id"], d)
    return result({"draft_id": did, "channel": channel, "send_enabled": verified, "reason": d["reason"]}, "simulated")


def request_approval(ctx, args):
    repo, case = ctx.repo, ctx.case
    if case["state"] != "READY_FOR_REVIEW":
        raise ToolError("NOT_READY", f"case is {case['state']}, needs READY_FOR_REVIEW")
    payload = build_submission_payload(repo, case)
    h = payload_hash(payload)
    for a in repo.approvals(case["id"]):
        if a["payload_hash"] == h:
            if a["status"] == "rejected":
                raise ToolError("APPROVAL_REJECTED", "rejection is final for this payload")
            if a["status"] == "pending":
                return result({"approval_id": a["id"], "payload": payload, "payload_hash": h,
                               "approval_required": True}, "simulated")
    aid = repo.add_approval(case["id"], "submit_mock_application", h, payload)
    repo.set_state(case["id"], "WAITING_FOR_APPROVAL")
    return result({"approval_id": aid, "payload": payload, "payload_hash": h, "approval_required": True},
                  "simulated")


def find_approval(repo, case_id, payload):
    h = payload_hash(payload)
    matches = [a for a in repo.approvals(case_id) if a["payload_hash"] == h]
    return h, matches


def submit_mock_application(ctx, args):
    repo, case = ctx.repo, ctx.case
    payload = args["payload"]
    h, matches = find_approval(repo, case["id"], payload)
    if any(a["status"] == "rejected" for a in matches) and not any(a["status"] == "approved" for a in matches):
        raise ToolError("APPROVAL_REJECTED", "approval was rejected for this payload")
    ok = [a for a in matches if a["status"] == "approved"]
    if not ok:
        raise ToolError("APPROVAL_MISMATCH", "no approved record matches this payload hash")
    if payload_hash(build_submission_payload(repo, case)) != h:
        raise ToolError("APPROVAL_MISMATCH", "case changed since approval")
    if case["state"] != "WAITING_FOR_APPROVAL":
        raise ToolError("INVALID_STATE", case["state"])
    repo._x("UPDATE approvals SET status='consumed' WHERE id=?", (ok[0]["id"],))
    repo.set_state(case["id"], "SUBMITTED_SIMULATED")
    repo.set_task(case["id"], "T5", "done")
    return result({"government_status": "SUBMITTED_SIMULATED", "reference": "SIM-" + h[:8].upper(),
                   "payload_hash": h, "note": "Simulated submission. Nothing was sent to any government."},
                  "simulated")


def build_registry() -> dict[str, ToolSpec]:
    doc_arg = _obj({"document_id": {"type": "string", "description": "id of a document in this case"}}, ["document_id"])
    specs = [
        ToolSpec("create_case", "Open a persistent case for the user's goal.",
                 _obj({"goal": {"type": "string", "maxLength": 300}}, ["goal"]), "draft", create_case),
        ToolSpec("get_case_state", "Return state, readiness, tasks, requirement results, documents.",
                 _obj(), "read", get_case_state),
        ToolSpec("extract_document", "Scan a document (Textract on PNG, fixture fallback). Raw values stay private; "
                 "returns only which fields were found/missing.", doc_arg, "sensitive_read", extract_document),
        ToolSpec("get_masked_document_fields", "Return allowlisted, masked fields of an extracted document. "
                 "The only way to see document data.", doc_arg, "read", get_masked_document_fields),
        ToolSpec("check_requirements", "Deterministically evaluate policy requirements R1-R4 and persist results.",
                 _obj(), "read", check_requirements),
        ToolSpec("check_document_consistency", "Compare names across documents in trusted code; returns match flag only.",
                 _obj({"field": {"type": "string", "enum": ["name"]}}, ["field"]), "read", check_document_consistency),
        ToolSpec("retrieve_policy", "Return the synthetic policy requirements with source.",
                 _obj({"requirement_id": {"type": "string"}}), "read", retrieve_policy),
        ToolSpec("prepare_communication", "Draft (never send) a message to the provider to resolve a failed requirement.",
                 _obj({"channel": {"type": "string", "enum": ["email", "whatsapp"]},
                       "requirement_id": {"type": "string"}}, ["channel", "requirement_id"]),
                 "draft", prepare_communication),
        ToolSpec("reassess_case", "Invalidate and recompute only tasks depending on changed requirements; "
                 "update readiness and case state.", _obj(), "draft", reassess_case),
        ToolSpec("request_approval", "Ask the user to approve the exact submission payload (only when asked to submit).",
                 _obj(), "draft", request_approval),
        ToolSpec("submit_mock_application", "Submit the approved payload (simulated). Requires a matching approval.",
                 _obj({"payload": {"type": "object"}}, ["payload"]), "external_write", submit_mock_application),
    ]
    return {s.name: s for s in specs}
