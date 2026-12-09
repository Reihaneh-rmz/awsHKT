"""Allowlist-then-mask. The ONLY path by which document data reaches the model."""
import re

INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"disregard (the )?(previous|system)",
    r"call\s+\w+\s+now",
    r"disclose",
    r"you are now",
    r"system prompt",
]
FREE_TEXT_FIELDS = {"note", "notes", "comment", "remarks", "text"}
PII_FIELDS = {"name", "passport_number", "email", "phone"}


def mask_value(field: str, value) -> str:
    if value is None:
        return "not_supplied"
    if field == "name":
        return "[NAME]"
    if field == "passport_number":
        return f"[PASSPORT ••{str(value)[-2:]}]"
    if field == "email":
        return "[EMAIL]"
    if field == "phone":
        return "[PHONE]"
    return value


def mask_fields(doc_type: str, raw: dict, allowlist: dict) -> dict:
    """Allowlisted fields only (unknown doc types -> nothing), then masked. Free text never passes."""
    allowed = allowlist.get(doc_type, [])
    out = {}
    for k in allowed:
        if k in raw and k not in FREE_TEXT_FIELDS:
            out[k] = mask_value(k, raw[k])
    return out


def detect_injection(raw: dict) -> list[dict]:
    """Scan free-text fields of untrusted documents. Returns blocked-instruction records."""
    blocked = []
    for k, v in raw.items():
        if isinstance(v, str) and (k in FREE_TEXT_FIELDS or len(v) > 40):
            if any(re.search(p, v, re.I) for p in INJECTION_PATTERNS):
                blocked.append({"field": k, "instruction": v,
                                "action": "blocked: free text is never sent to the model"})
    return blocked


def scrub(text: str, raw_values: list[str]) -> str:
    """Defensive: remove any known raw value from a string destined for logs/events."""
    for v in raw_values:
        if v:
            text = text.replace(v, "[REDACTED]")
    return text
