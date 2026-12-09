# GovEase — master build prompt (v2, fixed for a hard 4:00 PM deadline)

You are an autonomous senior AWS engineer and product engineer. Build a WORKING, DEMOABLE vertical slice — not a plan.
Hard rules:
- Code freeze at **15:30 (Asia/Dubai)**. After 15:30 only bug fixes, README, push to GitHub.
- Planning ≤ 5 minutes. Make routine decisions yourself. Do not ask questions unless blocked on credentials.
- Inspect the existing starter kit (mock APIs, data, templates, AWS region, IAM, enabled Bedrock models) FIRST and reuse it. Do not rebuild working code. Do not invent model IDs or permissions — list what is actually available.
- No paid external APIs, no real government submission, no real personal data.
- After every phase: run the tests and the build. If the core path breaks, stop new work and fix it.

## Product in one line
A UAE government-services copilot: the user states a goal, the agent opens a persistent case, reads their documents, finds the blocker, cites the requirement, drafts the fix, re-plans when new evidence arrives, and pauses for approval before a (mock) submission. Arabic + English with RTL.

## Demo story (build exactly this, in this order)
1. Home: golden particle globe, one prompt box, language toggle EN / العربية.
2. User types "I graduated and want a Golden Visa" → agent creates case demo-001 (Golden Visa – graduate).
3. Case workspace shows the live agent activity feed (real tool events via SSE).
4. Degree document is scanned → overlays: name ✓, degree ✓, classification ✓, GPA ✗ "not supplied" (red).
5. Agent cites requirement R3 "Numeric GPA evidence" (Synthetic fixture), proposes resolution, drafts an email to the university help desk (draft only; send disabled — no verified contact).
6. User uploads the GPA letter → agent re-assesses: ONLY T3 and T5 are invalidated and recomputed; T1, T2, T4 stay done. Readiness goes 3/5 → 4/5 (T5 completes only after approval → 5/5).
7. Privacy panel: shows exactly what the model saw ([NAME], [PASSPORT ••67]) and the blocked injected instruction.
8. Approval card shows the exact payload + hash → Approve → mock submission → status SUBMITTED_SIMULATED.
9. Test Lab: Run All → S1–S5 with real assertions, durations, mode.

## Scope
**P0 (must ship by 15:20):** items 1–9 above. Arabic/RTL toggle for the home screen and case workspace chrome (regional relevance is 10% of judging).
**P1 (only if all P0 tests are green at 15:20):** deploy the harness to AgentCore Runtime if the starter kit already has it wired; static Service Explorer with 5–8 cards marked "unverified"; one simulated news item that triggers re-assessment (S7).
**Out of scope today — show as "Coming soon", never fake:** voice, news ingestion/crawling, provider discovery, community Q&A, push notifications, calendar, family workspace, what-if simulator, Browser research, AgentCore Memory.

## Architecture (keep it a modular monolith)
- Frontend: React + TypeScript + Vite + Tailwind. Globe: Canvas 2D or Three.js, 1,200 points, states IDLE / THINKING / EXECUTING / WAITING_FOR_USER / COMPLETED / ERROR; `prefers-reduced-motion` → static. **Time-box the globe to 10 minutes.**
- Backend: reuse the starter kit backend; otherwise FastAPI + boto3. SQLite repository (DynamoDB only if the starter kit already has the table). Files stay local/private (S3 only if already provisioned).
- Agent: ONE supervisor loop using **Bedrock Converse API with tool use** (model: whatever the starter kit/account has enabled — prefer Claude Sonnet; read the ID from config, never hardcode a guess).
- Tools live in a local typed registry (this is the "Gateway" fallback). Each tool: name, JSON schema, category (read | draft | sensitive_read | external_write), handler.
- Events: SSE `GET /api/cases/{id}/events`.

### Planner interface — fixes the "LLM is non-deterministic but tests must be exact" problem
`Planner.next_action(context) -> ToolCall | Final`
- `BedrockPlanner` — real model, used in the live app and in the live smoke test.
- `ScriptedPlanner` — deterministic sequence, used by the automated tests and Test Lab "deterministic" mode.
Both run through the **same harness**, so every safety guarantee is enforced by code, not by the model. Test Lab shows which mode each run used. Never label a scripted run as live.

### Harness loop
For each step: validate tool args against schema → authorize (case owner + tool category) → if `external_write`, require a matching approval → execute with timeout → validate result → persist checkpoint → emit safe event → rebuild minimal masked context.
Limits (config): 12 tool calls/run, 2 retries per tool (retryable errors only), 90 s/run, 2 replans, stop after 3 consecutive failures, detect the same tool+args called twice in a row (loop) → stop. On stop: persist partial results and emit `agent.stopped` with the reason.

### P0 tools (10 — do not build the other 11 today)
| Tool | Category | Notes |
|---|---|---|
| create_case | draft | |
| get_case_state | read | |
| extract_document | sensitive_read | Textract `AnalyzeDocument` on the **PNG** (Textract does NOT accept SVG). If Textract unavailable → read fixture fields + `fallback_boxes`, mode=`fixture`. |
| get_masked_document_fields | read | allowlist then mask — this is the ONLY way document data reaches the model |
| check_requirements | read | deterministic: evaluates policy R1–R4 in code; returns pass/fail/flag per requirement |
| check_document_consistency | read | compares RAW names in trusted code, returns only `{match: bool, field: "name"}` to the model |
| retrieve_policy | read | returns the synthetic policy with `source` + `synthetic: true` |
| prepare_communication | draft | email/WhatsApp draft; send buttons disabled unless contact is verified |
| reassess_case | draft | invalidates only tasks whose `depends_on` intersects changed requirements |
| request_approval / submit_mock_application | external_write | see Approval |

Every tool result: `{status, data, sources[], retryable, durationMs, errorCode, mode: live|fixture|simulated}`.

### Approval (payload-bound)
`payload_hash = sha256(canonical_json(payload))` (sorted keys, no whitespace). Approval record = `{case_id, tool, payload_hash, approved_by, status}`. `submit_mock_application` recomputes the hash; mismatch or no approved record → reject with `APPROVAL_MISMATCH`. Rejection is final for that hash.

### Privacy
- Extraction output is stored raw only in the case repository. Before anything goes to Bedrock: apply `field_allowlist_for_model` from fixtures/demo.json, then mask. Free-text fields (e.g. `note`) are never sent — this is what neutralizes the injected instruction.
- Comparisons that need raw values (name match) run in code; the model only gets the flag.
- Logs/events/traces contain masked values only. Test S4 greps the stored model-context log for raw IDs.
- Auth for the demo: header `X-Demo-User: u1|u2` (synthetic users). EVERY repository query filters by owner; wrong owner → 404.

### Case model
States and allowed transitions (reject anything else in code): CREATED→ANALYZING; ANALYZING→ACTION_REQUIRED|READY_FOR_REVIEW; ACTION_REQUIRED⇄WAITING_FOR_USER; ACTION_REQUIRED|WAITING_FOR_USER→ANALYZING (new evidence); READY_FOR_REVIEW→WAITING_FOR_APPROVAL; WAITING_FOR_APPROVAL→SUBMITTED_SIMULATED|READY_FOR_REVIEW (rejected). Store `internal_status` and `government_status` (NOT_SUBMITTED / SUBMITTED_SIMULATED) separately.
Readiness = completed tasks / total tasks. Never call it approval probability.
Deadline: compute from `visa_expiry_date` and the SIMULATED clock in fixtures (7 days). Show "SIMULATED CLOCK". No invented grace periods.

## UI
Follow design/DESIGN.md colours exactly. Screens: Home, Case Workspace (left: roadmap/tasks, centre: document viewer with overlays, right: activity feed + evidence), Privacy panel (drawer), Approval modal, Test Lab. Other nav items visible but labelled "Coming soon".
Overlays: draw normalized boxes over the image (scale to rendered size; recompute on resize). Field with no coordinates → separate "Missing fields" list (the GPA on the degree has a box because the line exists; mark it red).
Arabic: i18n keys for all chrome text; `dir="rtl"` on `<html>` when Arabic; nationality stays independent of language.
Every synthetic thing shows a small "Synthetic" badge.

## API (minimum)
POST /api/cases · GET /api/cases · GET /api/cases/{id} · POST /api/cases/{id}/documents · POST /api/cases/{id}/agent/run · POST /api/cases/{id}/approvals · GET /api/cases/{id}/events (SSE) · GET /api/test/scenarios · POST /api/test/scenarios/{id}/run · POST /api/test/run-all · GET /api/test/results
Events: `{case_id, run_id, event_id, ts, type, payload}` with types tool.started / tool.completed / tool.failed / tool.retry / plan.updated / approval.required / case.updated / agent.completed / agent.stopped.

## Fallbacks (decide in the first 5 minutes, report honestly)
AgentCore Runtime not wired → local harness + real Bedrock · Gateway → local typed registry · Textract denied → fixture extraction (mode=fixture) · DynamoDB → SQLite · S3 → local private folder. **If Bedrock itself is unavailable, say so loudly; the ScriptedPlanner keeps the demo running but must be labelled "scripted", never "AI".**

## Deliverables (the event rejects entries missing any REQUIRED item)
Required: GitHub repo with README (impact statement, run commands, no secrets, `.env.example`), narrated demo video (MP4, 1080p, best moment first), presentation deck.
Optional: architecture diagram, running URL, "what we'd build next" paragraph.
Kiro produces: code, README, `.env.example`, `docs/INTEGRATIONS.md` (what is live / fixture / simulated), `test-report.json` from a real run.
