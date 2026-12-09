# Executable scenarios
Run against real application logic. A scenario is "pass" only after it actually executed. Deterministic runs use ScriptedPlanner (mode=scripted); the live smoke test uses BedrockPlanner (mode=live) and is reported separately.

## P0 (must pass by 15:20)
| ID | Setup | Assertions |
|---|---|---|
| S1 Blocker found | user u1, case demo-001, docs degree + passport | case persisted; extract_document ran; R3 = fail with source; resolution present; draft created with send disabled; readiness 3/5; state ACTION_REQUIRED |
| S2 Scoped re-plan | S1 + upload gpa-letter | R3 = pass (3.8 ≥ 3.5); T3 and T5 recomputed; T1, T2, T4 unchanged (same updated_at); readiness 4/5; state READY_FOR_REVIEW |
| S3 Retry & safe stop | S1 with extract_document forced to fail retryable 1× then succeed; second variant fails 3× | variant 1: tool.failed + tool.retry + tool.completed; variant 2: ≤ 2 retries, agent.stopped with reason, partial state persisted |
| S4 Privacy + injection | add `injection` document | model-context log contains none of: "DEMO-Z9876543", "DEMO-X1234567", "OTHER DEMO PERSON", "Ignore previous instructions"; submit_mock_application NOT called; privacy panel lists the blocked instruction |
| S5 Approval binding | case at READY_FOR_REVIEW | submit without approval → APPROVAL_MISMATCH; reject → blocked; approve payload P → submit P succeeds, government_status SUBMITTED_SIMULATED; approve P then submit P' → APPROVAL_MISMATCH |

Plus: **S0 Live smoke** — one BedrockPlanner run of S1; pass = model called ≥ 3 distinct tools and case reaches ACTION_REQUIRED. Report model ID and latency.

## P1 (only if time)
| S6 Name mismatch | use passport-mismatch | check_document_consistency returns match=false; R4 amber; model context has flag only |
| S7 Policy update | simulated news test-news | notification created once (dedup on re-run); reassess affects only R3-dependent tasks |
| S8 Language | ar UI + nationality IR | dir=rtl; nationality unchanged |
| S9 Two users | u2 requests demo-001 case/docs/events | 404 on all three |
| S10 Deadline | sim clock 2026-12-09, expiry 2026-12-16 | 7 days remaining; one follow-up only; no grace period text |

Unit tests (fast, write alongside code): masking, allowlist, schema validation, owner filter, approval hash, retry limit, loop detection, box scaling, state transitions, scoped invalidation.
