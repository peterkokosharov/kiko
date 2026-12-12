<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# embedded/docs

Planning and project documents of kiko embedded (kiko-wrt, libkiko). Plain Markdown; nothing here is built or run.

| File | What |
|---|---|
| SPEC.md | draft v0 spec (endpoints, config, security); the Gemini mapping in it is superseded by the OpenAI-only policy |
| PLAN.md | module decisions, phases, lanes A-D, risks |
| TEAM.md, TESTING.md | roles and review rules; test levels (only the unit level exists) |
| LIBKIKO-REQUIREMENTS.md, .bg.md | requirements for the portable C core (English, Bulgarian copy) |
| REPORT.md, FIXES-2026-12-05.md | 2026-12-05 report and the review fix list WRT-01..20 |
| phase0-findings.md | partial measurements of the real kiko (no secrets) |
| STATUS.md | the project's own working log of lanes L1-L13 (dated 2026-12-04) |
| log/ | dated session logs (2 files) |

Nothing to run. Red = a doc contradicts the code: trust the code and `FIXES-2026-12-05.md`, then fix the doc.
Folder state: [../STATUS.md](../STATUS.md) (section "embedded/docs").
