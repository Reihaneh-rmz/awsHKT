import os, pytest
from app import scenarios
from app.config import Config

CFG = Config(textract_enabled=os.environ.get("TEXTRACT_ENABLED", "0") == "1")


@pytest.mark.parametrize("sid", ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"])
def test_scenario(sid):
    r = scenarios.run_scenario(sid, CFG)
    failed = [a for a in r["assertions"] if not a["passed"]]
    assert r["passed"], failed


@pytest.mark.skipif(os.environ.get("LIVE_BEDROCK") != "1", reason="set LIVE_BEDROCK=1 for the live smoke test")
def test_s0_live_bedrock():
    r = scenarios.run_scenario("S0", Config(textract_enabled=True))
    assert r["passed"], [a for a in r["assertions"] if not a["passed"]]
