# GovEase: UAE government-services copilot (hackathon vertical slice)

A user states a goal ("I graduated and want a Golden Visa"). The agent opens a persistent case, scans their documents,
finds the blocker (no numeric GPA), cites the requirement, drafts a fix, **re-plans only the affected tasks** when new
evidence arrives, and pauses for a payload-bound approval before a **simulated** submission. English and Arabic (RTL).

> **Impact statement (TEAM TO COMPLETE before submission):** name one real person or persona and one measurable claim.
> Kiro did not invent numbers.

All data is synthetic. Policy values are labelled "Synthetic fixture". Nothing is sent to any government system.

## Run
Needs Python 3.11+, Node 18+ and AWS credentials in the environment (region us-west-2).

    GOVEASE_CREDENTIALS=/path/to/credentials-file scripts/run.sh
    # open http://127.0.0.1:8000

The optional credentials file may contain `set AWS_ACCESS_KEY_ID=...` lines (hackathon format), or export AWS_* yourself.
Dev UI with hot reload: `cd frontend && npm run dev` (proxies /api to :8000). Settings are listed in `.env.example`.
No secrets are stored in this repo.

## Tests

    cd backend && ../.venv/bin/python -m pytest -q            # S1-S10, scripted planner, fixture extraction
    LIVE_BEDROCK=1 ../.venv/bin/python -m pytest -q -k s0     # live Bedrock smoke test (needs credentials)

The Test Lab page runs S0-S5 through the real API and saves `test-report.json`.
Each result states its mode: `scripted` planner or `live` Bedrock planner. A scripted run is never labelled live.

## What is real
See `docs/INTEGRATIONS.md`. In short: Bedrock Converse tool use (live planner), Textract on PNG (live, with labelled
fixture fallback), everything else local (SQLite, local tool registry). Submission is simulated.

## Architecture
React + TypeScript + Vite + Tailwind, FastAPI, SQLite. One harness (validate, authorize, approval gate, execute with
timeout and retry, verify, checkpoint, SSE event) runs either `BedrockPlanner` or `ScriptedPlanner`, so safety is
enforced by code, not by the model. Masking and allowlisting, raw-value name comparison, owner checks (X-Demo-User) and
the approval hash (sha256 of canonical JSON) all live in code.

## Limitations
- Only the Golden Visa (graduate) journey exists; any goal text opens that case.
- Textract works on the two PNG fixtures; passport and injection documents have no image (fixture data).
- "Upload" attaches a synthetic sample file; arbitrary file upload is not implemented.
- Arabic covers UI chrome, roadmap, requirements and the draft; agent feed lines stay in English.
- No AgentCore Runtime, Gateway or Memory (local harness and registry instead). No DynamoDB or S3.
- Voice, news, service explorer, provider discovery, calendar: "Coming soon".
- Bedrock model access on the hackathon account changed during the build (some models returned AccessDenied), so the app
  probes models with a real call and falls back automatically. If Bedrock is unreachable, use the Scripted planner.
