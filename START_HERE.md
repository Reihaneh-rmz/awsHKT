# GovEase — START HERE (deadline 16:00 Asia/Dubai)

## Paste this into Kiro (one message)
> Read START_HERE.md, BUILD_PROMPT.md, everything in .kiro/steering and .kiro/specs/govease, tests/SCENARIOS.md, design/DESIGN.md and fixtures/. BUILD_PROMPT.md is authoritative. Inspect the existing starter kit and AWS access for at most 5 minutes, write the integration inventory to docs/INTEGRATIONS.md, then implement the tasks in .kiro/specs/govease/tasks.md in order. Hit each checkpoint time; if a checkpoint is missed, cut P1 and keep P0 working. Code freeze 15:30. Run the tests after every phase. Report actual AWS integrations, test results and limitations — never fake a pass or a model call.

## Clock plan (Kiro builds while the humans prepare deliverables)
| Time | Kiro (build) | Humans (in parallel) |
|---|---|---|
| 14:10–14:15 | Inspect starter kit, Bedrock model IDs, Textract, region → docs/INTEGRATIONS.md | Create GitHub repo; start deck from template |
| 14:15–14:25 | Contracts, SQLite repo, fixtures loader, app shell | README impact statement (named person + measurable claim) |
| 14:25–14:50 | Harness + Planner interface + 10 tools + SSE + approval | Draft 4-min demo script |
| **14:50 Checkpoint A** | `pytest` S1 passes via API with ScriptedPlanner; one live Bedrock run works | Check A |
| 14:50–15:10 | UI: globe, case workspace, document overlays, activity feed, Arabic/RTL | Deck: problem, demo flow, architecture |
| **15:10 Checkpoint B** | Full demo path clickable end-to-end | Rehearse demo once on the real app |
| 15:10–15:20 | Approval modal, privacy panel, Test Lab (S1–S5 + Run All) | Architecture diagram (export PDF) |
| **15:20 Checkpoint C** | All P0 tests green → P1 allowed until 15:30; else fix only | |
| **15:30 CODE FREEZE** | README run commands, test-report.json, push to GitHub | |
| 15:30–15:45 | — | Record narrated video (1080p MP4, best moment first: the re-plan after GPA upload) |
| 15:45–15:55 | — | Submit repo + video + deck (submit early, then improve) |
| 15:55–16:00 | — | Buffer |

Note: the agenda photo in references/ shows the build session ending at 15:00 and presentations 15:15–16:00. If 15:00 is your real cut-off, freeze at Checkpoint B (15:10 → move to 14:55) and skip Test Lab UI (keep pytest).

## Cut order if behind (drop from the top)
1. P1 items (AgentCore Runtime deploy, Service Explorer, news)
2. Globe animation states beyond IDLE/THINKING (keep static gold globe)
3. Test Lab UI → keep `pytest` output + test-report.json
4. Arabic for the case workspace (keep Arabic home screen + RTL)
Never cut: real Bedrock tool loop, overlays, re-plan after new document, payload-bound approval, PII masking.

## Kit contents
- BUILD_PROMPT.md — scope, architecture, contracts (authoritative)
- .kiro/steering — product / tech / security rules
- .kiro/specs/govease — requirements, design, tasks
- tests/SCENARIOS.md — executable scenarios (S1–S5 are P0)
- fixtures/ — demo.json (synthetic case, policy, task graph, boxes, sim clock), degree.png, gpa-letter.png (Textract input), SVG originals
- design/ — DESIGN.md + reconstructed SVG concepts; references/ — photos of the hackathon slides
- CHANGES.md — what was fixed in this version and why
