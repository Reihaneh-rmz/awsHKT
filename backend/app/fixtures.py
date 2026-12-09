import json
from functools import lru_cache
from .config import ROOT


@lru_cache(maxsize=4)
def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def doc_fixture(fx: dict, doc_id: str) -> dict | None:
    return next((d for d in fx["documents"] if d["id"] == doc_id), None)


def doc_file(fx_doc: dict) -> str | None:
    return str(ROOT / fx_doc["file"]) if fx_doc.get("file") else None
