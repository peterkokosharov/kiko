# STATUS - spy

Purpose: read-only live viewer, one page with two logs (LLM request rows from the kiko DB and the server log file).

State: partial (code complete, untouched since 2026-11-09, shipped nowhere)
Evidence:
- git log -1 -- spy: 6f0290e 2026-11-09 chore: initial monorepo
- 512 lines in spy/*.py (app.py 163, sources.py 155, ring.py 81, ui.py 64, __main__.py 45, __init__.py 4)
- Not copied by packaging/build-deb.sh:40-43, not a Windows installer target, not in the kiko-lite wheel

What works:
- `python -m spy` on base_port+2 (README.md:6-9). Tests: gateway/tests/kiko/test_spy.py (not run by this audit).
- README safety claims (mode=ro DB, textContent only, Origin check) were not re-verified in code.

Missing / known gaps:
- No package ships it; the only way to run it is a repo checkout.
- Log text is not secret-masked (README.md "Safety").

Docs accuracy: partly stale
- Test path in the README fixed 2026-12-12 (file is gateway/tests/kiko/test_spy.py). Header uses `LLM:` rather than `AI models:`.

Duplicates / overlaps: gateway/kiko_lite/ui.py `/ui` status page and the web/ Logs pages (live view) overlap.

Next steps:
1. Decide whether spy stays, merges into web/, or is dropped; one live-log viewer is enough.
2. Fix the test path in README.md.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (ran gateway/tests/kiko/test_spy.py on Windows, Python 3.14: 20 passed in 1.8 s; safety claims still not re-verified)
