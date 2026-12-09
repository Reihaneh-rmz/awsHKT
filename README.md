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
- **AgentCore Runtime deploy was blocked by the event IAM policy.** `CreateAgentRuntime` is denied for the participant
  role (`AccessDeniedException ... no identity-based policy allows the bedrock-agentcore:CreateAgentRuntime action`).
  The app runs the same harness locally with real Bedrock. The AgentCore client code (`backend/app/agentcore_client.py`,
  `agentcore/main.py`, `scripts/deploy_agentcore.py`) is included but stays disabled while no runtime is configured.
- The home page sends questions to real Bedrock. It answers general questions and opens a case only for the one
  supported service, Golden Visa (graduate). Other services are "Coming soon".
- Uploading your own file is not implemented; "Upload" attaches the synthetic GPA letter sample.
- Textract works on the two PNG fixtures; passport and injection documents have no image (fixture data).
- Arabic covers UI chrome, roadmap, requirements and the draft; agent feed lines stay in English.
- No AgentCore Gateway or Memory (local tool registry and SQLite case store instead). No DynamoDB or S3.
- Voice, news, service explorer, provider discovery, calendar: "Coming soon".
- Bedrock model access on the hackathon account changed during the build (some models returned AccessDenied), so the app
  probes models with a real call and falls back automatically. If Bedrock is unreachable, use the Scripted planner.
