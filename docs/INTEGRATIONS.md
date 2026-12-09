# Integration inventory (inspected 2026-12-09 ~14:15 Asia/Dubai)

Every claim below was checked against the live account, not assumed.

| Capability | Status | Evidence / notes |
|---|---|---|
| Starter-kit backend / mock APIs | **None found** | Workspace contained only the GovEase kit (docs, fixtures, design). Backend is built from scratch: FastAPI + boto3. |
| AWS identity | **Live** | `sts get-caller-identity` → assumed role `WSParticipantRole`. Region `us-west-2`. Credentials come from the environment (boto3 default chain); never stored in the repo. |
| Bedrock Converse + tool use | **Live** | Invoked successfully: `us.anthropic.claude-sonnet-4-5-20250929-v1:0` (~2.6 s cold), `global.anthropic.claude-sonnet-4-6`, `us.anthropic.claude-sonnet-5`, `us.anthropic.claude-haiku-4-5-20251001-v1:0`. App model ID is read from `BEDROCK_MODEL_ID` (default in `.env.example` is the verified Sonnet 4.5 profile). |
| Textract `AnalyzeDocument` (FORMS) on PNG | **Live** | Works on `fixtures/degree.png` and `fixtures/gpa-letter.png`. SVG is never sent. Fixture fallback (`mode=fixture`, `fallback_boxes`) exists if the call fails. |
| Documents without an image (passport, injection, passport-mismatch) | **Fixture** | No file exists, so fields come from `fixtures/demo.json` (`mode=fixture`), no overlays. |
| AgentCore Runtime | **Not wired** | No starter-kit deployment exists. Harness runs locally (P1 target, not done unless stated in README). |
| AgentCore Gateway | **Fallback** | Local typed tool registry (`backend/app/tools.py`). |
| DynamoDB / S3 | **Not used** | SQLite (`data/govease.db`) and local private folder. |
| Government submission | **Simulated** | `submit_mock_application` only; status `SUBMITTED_SIMULATED`. |
| Policy, deadline clock, provider contact, news | **Synthetic fixture** | Labelled "Synthetic fixture" / "SIMULATED CLOCK" in UI. |
| Voice, news ingestion, provider discovery, community Q&A, calendar, family, what-if, Browser, AgentCore Memory | **Coming soon** | Not built, shown as such. |

## Findings during the build
- At 14:15 four Claude profiles answered. By 14:25 `us.anthropic.claude-sonnet-4-5`, `global.anthropic.claude-sonnet-4-6` and haiku-4-5 returned `AccessDeniedException` (AWS Marketplace entitlement). `us.anthropic.claude-sonnet-5` and `-5-5` kept working.
- `us.anthropic.claude-sonnet-5` rejects `temperature`, so the planner does not send it.
- The app probes candidates with a 1-token call and switches model if one is denied mid-run.
- Verified live: the S0 smoke test passed with `us.anthropic.claude-sonnet-5` (about 31 s for a full S1 run). The full demo path (3/5, 4/5, approval pending) also ran with the live planner over HTTP.

## Planner modes
- `live`: `BedrockPlanner` calls Bedrock Converse with tool use. Used by the app by default and by the S0 smoke test.
- `scripted`: `ScriptedPlanner`, deterministic. Used by S1–S5 tests. Always labelled "scripted", never "AI".

Both run through the same harness, so safety checks are identical.
