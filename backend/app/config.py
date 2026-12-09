"""Runtime configuration. Everything comes from env; nothing is hardcoded as a guess."""
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(os.environ.get("GOVEASE_ROOT") or Path(__file__).resolve().parents[2])


def _deployed_arn() -> str:
    """ARN written by scripts/deploy_agentcore.py, only if the runtime reached READY. Disable with AGENTCORE_RUNTIME_ARN=off."""
    import json
    f = ROOT / "data" / "agentcore.json"
    try:
        d = json.loads(f.read_text())
        return d["arn"] if d.get("status") == "READY" else ""
    except Exception:
        return ""


@dataclass
class Limits:
    max_tool_calls: int = 12
    max_retries: int = 2
    run_timeout_s: float = 90.0
    max_replans: int = 2
    max_consecutive_failures: int = 3
    retry_backoff_s: float = 0.4
    tool_timeout_s: float = 40.0


@dataclass
class Config:  # noqa: D101
    db_path: str = os.environ.get("GOVEASE_DB", str(ROOT / "data" / "govease.db"))
    fixtures_path: str = os.environ.get("GOVEASE_FIXTURES", str(ROOT / "fixtures" / "demo.json"))
    region: str = os.environ.get("AWS_DEFAULT_REGION") or os.environ.get("AWS_REGION") or "us-west-2"
    model_id: str = os.environ.get("BEDROCK_MODEL_ID", "")
    textract_enabled: bool = os.environ.get("TEXTRACT_ENABLED", "1") == "1"
    limits: Limits = field(default_factory=Limits)
    agentcore_runtime_arn: str = ("" if os.environ.get("AGENTCORE_RUNTIME_ARN") == "off"
                                  else os.environ.get("AGENTCORE_RUNTIME_ARN", "") or _deployed_arn())
    enable_test_hooks: bool = False  # fault injection allowed only for Test Lab / pytest apps
