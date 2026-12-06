# STATUS - web

Purpose: server-rendered admin UI for the kiko database (models, providers, classes, billing, logs, settings).

State: partial (code complete, shipped nowhere)
Evidence:
- git log -1 -- web: 1723812 2026-11-29 (static/: 6f0290e 2026-11-09, initial monorepo)
- 1131 lines of Python in web/*.py (largest: models.py 264, billing.py 231, security.py 227)
- packaging/build-deb.sh:40-43 copies only kikolib, kiko_lite, kiko_runtime_lib, tray/tools; no web/

What works:
- Start `python -m web` (port base_port+1, README.md:12-20). Tests live in gateway/tests/kiko/test_web_ui.py,
  test_web_settings.py, test_web_timeouts.py, test_web_ui_legacy_default.py, test_webui*.py; not run by this audit
  (run_tests suite "gateway kiko_lite/kikolib/web/spy (pytest)" covers them; test-results.txt is from an older commit).

Missing / known gaps:
- Ships in no package: not in the .deb, the Windows installer targets, or the kiko-lite wheel. Only a repo clone has it.
- Three web front-ends exist: web/ (admin), gateway/kiko_lite/ui.py (`/ui` status page), spy/ (live logs). No doc
  says which one is the intended long-term UI.
- README.md still refers to the old `web-ui/` (removed from the repo).
- First-start default password `admin` (README.md:21-26) is mitigated by a forced change, but it is a default.

Docs accuracy: partly stale
- README names `web-ui/` as a comparison point; the folder no longer exists.
- Header line uses `LLM:` instead of the `AI models:` rule (README.md:3, ui.py:3); tools/check_ai_header.py accepts both.

Duplicates / overlaps: gateway/kiko_lite/ui.py (status page) and spy/ (log viewer) cover parts of the same ground.

Next steps:
1. Decide: package web (and spy) with the .deb and the Windows installer, or mark them source-only.
2. Remove the `web-ui/` wording from README.md.
3. Unify the header line format.

Audited: 2026-12-06, read-only; evidence = file:line / git log
