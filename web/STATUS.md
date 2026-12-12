# STATUS - web

Purpose: server-rendered admin UI for the kiko database (models, providers, classes, billing, logs, settings).

State: partial (code complete, shipped nowhere)
Evidence:
- git log -1 -- web: 1723812 2026-11-29 (static/: 6f0290e 2026-11-09, initial monorepo)
- 1483 lines of Python in web/*.py, 11 files (largest: models.py 264, billing.py 231, security.py 227)
- packaging/build-deb.sh:40-43 copies only kikolib, kiko_lite, kiko_runtime_lib, tray/tools; no web/

What works:
- Start `python -m web` (port base_port+1, README.md:12-20). Tests live in gateway/tests/kiko/test_web_ui.py,
  test_web_settings.py, test_web_timeouts.py; not run by the first audit (test_web_ui_legacy_default.py and test_webui*.py named there do not exist)
  (run_tests suite "gateway kiko_lite/kikolib/web/spy (pytest)" covers them; test-results.txt is from an older commit).

Missing / known gaps:
- Ships in no package: not in the .deb, the Windows installer targets, or the kiko-lite wheel. Only a repo clone has it.
- Three web front-ends exist: web/ (admin), gateway/kiko_lite/ui.py (`/ui` status page), spy/ (live logs). No doc
  says which one is the intended long-term UI.
- First-start default password `admin` (README.md:21-26) is mitigated by a forced change, but it is a default.

Docs accuracy: partly stale
- README no longer mentions the removed `web-ui/` (fixed in 0.4.0).
- Header line uses `LLM:` instead of the `AI models:` rule (README.md:3, ui.py:3); tools/check_ai_header.py accepts both.

Duplicates / overlaps: gateway/kiko_lite/ui.py (status page) and spy/ (log viewer) cover parts of the same ground.

Next steps:
1. Decide: package web (and spy) with the .deb and the Windows installer, or mark them source-only.
2. (done in 0.4.0) the `web-ui/` wording is gone from README.md.
3. Unify the header line format.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (ran on Windows, Python 3.14: test_web_ui 60, test_web_settings 23, test_web_timeouts 3 = 86 passed; the files test_web_ui_legacy_default.py and test_webui*.py named above do not exist; README spy and test-path sentences fixed)
