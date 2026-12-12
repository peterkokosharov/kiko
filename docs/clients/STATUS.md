# STATUS - docs/clients

Purpose: Setup pages for CLI agents (Aider, Codex, Gemini CLI, Goose, OpenCode) that run through the local kiko gateway, plus an index README.

State: partial
Evidence: `git log -1 -- docs/clients`: cc77b39 2026-11-30 "docs: OpenCode through kiko (tested, safe permission setup)"
- gateway/kiko_lite/app.py:1210-1220 (routes: /v1/chat/completions, /v1/responses, Gemini generateContent / streamGenerateContent / models)
- gateway/kikolib/config.py:46 (DEFAULT_BASE_PORT = 4000, as the pages assume)

What works:
- Port 4000 and /v1 base URLs in all pages - verified in code (config.py:46, app.py:1210-1220)
- Codex /v1/responses front - verified in code (app.py:1213); not run live
- Gemini generateContent / streamGenerateContent routes - verified in code (app.py:1215-1218); not run live
- No Codex item in the tray (CODEX.md:69) - verified by grep of tray/common for "Codex" (no hits)
- Client A/B test results on all pages - not verified (outputs kept outside the repo; no tests run per audit scope)
- Index README lists all five client pages - verified by ls and reading

Missing / known gaps:
- GEMINI.md:14 says `:countTokens` is served; no such route exists (app.py:1213-1218 has only generateContent and streamGenerateContent)
- GEMINI.md:14 says translation uses LiteLLM google_genai adapters; gemini_front.py has no litellm import and converts itself (gemini_front.py:5-8)
- GEMINI.md no longer links to the removed docs/gateway/DEV.md (0.4.0). GEMINI.md:44-60 describes an adapter "not built"; the Gemini routes now exist, so the section is stale
- Root README.md:31 index list omits OpenCode, which docs/clients/README.md lists

Docs accuracy: partly stale
- AIDER.md base URL `/v1` + `openai/` prefix vs /v1/chat/completions (app.py:1212): accurate
- CODEX.md:11 `/v1/responses` vs app.py:1213: accurate
- GOOSE.md:33 `OPENAI_BASE_PATH=v1/chat/completions` vs app.py:1212: accurate
- OPENCODE.md:97 and CODEX.md:64 "free API-key models removed on purpose" vs resolver.py:332-340 (FREE profile still exists, used only when named): partly stale
- GEMINI.md:14 countTokens and LiteLLM claims vs app.py:1213-1218 and gemini_front.py: wrong

Duplicates / overlaps: docs/KIKO-AND-CLI.md (Gemini table rows at :18-20, Codex section at :139) overlaps CODEX.md and GEMINI.md. docs/gateway/HOME-TEST.md is superseded per CODEX.md:71.

Next steps:
1. Fix GEMINI.md:14 (drop countTokens and LiteLLM claims) and replace GEMINI.md:44-60 with a note that the routes exist.
2. Add OpenCode to the list in README.md:31.
3. Replace the Codex and Gemini sections in docs/KIKO-AND-CLI.md with links to the two pages.
4. Re-run the A/B tests on a dated record if the pages are to keep "tested" claims.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added, file lists re-counted; other claims not re-verified)
