# What was fixed in v2 and why

## Timing
- The old plan was a relative "90 minutes" with no time for the REQUIRED deliverables (GitHub repo + narrated MP4 video + deck — the slides say a missing item means the entry is not accepted). New plan uses clock times: code freeze 15:30, video 15:30–15:45, submit by 15:55. Humans build deck/README/video script in parallel with Kiro.
- Three hard checkpoints (14:50 / 15:10 / 15:20) with an explicit cut order.
- Flagged that the agenda photo shows the build ending at 15:00 — confirm your real cut-off.

## Scope (was impossible for one session)
- 21 tools → 10 P0 tools. 10 scenarios → 5 P0 + live smoke test. News crawling, provider discovery, community Q&A, voice, calendar, Browser, AgentCore Memory → "Coming soon".
- Arabic/RTL moved into P0 (regional relevance is 10% of judging and it is cheap).

## Logic / design bugs
1. **Textract cannot read SVG.** Fixtures were SVG only → added degree.png and gpa-letter.png and a labelled fixture-geometry fallback.
2. **No bounding boxes existed** although "accurate overlays" was P0 → added normalized boxes to demo.json.
3. **Live LLM vs exact test assertions conflict** ("model chooses tools dynamically" + "no fake passes") → Planner interface: BedrockPlanner for live, ScriptedPlanner for deterministic tests, same harness, mode always shown.
4. **Name comparison on masked data is impossible** → raw comparison in trusted code, model receives only a boolean flag.
5. **"Invalidate only affected tasks" had no dependency data** → added requirements R1–R4 and a task graph with depends_on.
6. **Policy had no threshold** (`requires_numeric_gpa` only, so 3.8 vs anything was undecidable) → synthetic min_gpa 3.5, labelled synthetic.
7. **Deadline was relative (7 days) with no clock** → absolute expiry date + simulated clock.
8. **Injection fixture doubled as the name-mismatch case** → split into `injection` (S4) and `passport-mismatch` (S6). Free-text fields never reach the model, which neutralises the injection by design.
9. **Approval binding was undefined** → sha256 of canonical JSON payload; mismatch → APPROVAL_MISMATCH.
10. **Two-user test had no auth mechanism** → synthetic X-Demo-User header with owner filter on every query.
11. **State machine allowed undefined jumps** → explicit transition table.
12. **News fixture didn't say which requirement it affects** → `affects_requirements: ["R3"]`, and "mentioned" vs "explicitly affected" nationalities split.
13. Scenario IDs were out of order (1,2,4,5,7,3…) → renumbered S1–S10, P0 = S1–S5.
