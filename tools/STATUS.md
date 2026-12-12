# STATUS - tools

Purpose: repo-level dev tools: test runner, header check, kikolib guide builder, tray icon builder, injector, Windows installer (tools/win).

State: partial
Evidence:
- git log -1 -- tools: 339ade4 2026-12-04 (tools/win); run_tests.py last changed d5e4528 2026-11-29
- run_tests.py suites: header, win (5 unittest folders, lines 174-180), tray-python, gateway, lite-pypi, ctest (main(), ~300-330)

What works:
- `python tools/run_tests.py --out <file>` is the single entry; CI runs it on Linux, Windows and macOS
  (.github/workflows/tests.yml:14-31). Not run in this audit (it writes into the repo and a venv).

Missing / known gaps:
- Not covered by run_tests: rust/, embedded/, tray/qt6, tray/mac, tray/tqt3 (no suite names them).
- The "stale" classifier was removed in 0.4.0 (ef83436): every error or failure counts. `test-results.txt` is still
  from before the clean-up (54a9355, 2026-11-29); regenerate it with a full run.
- check_ai_header.py:38-45 accepts `LLM:` as well as `AI models:`, so the older header never fails; headers are mixed.
- KIKOLIB_PYPI = "0.3.1" (run_tests.py:182) vs source HEAD 0.3.2.
- tools/win/install.py:110-120 copies claude_cli_gateway.py, cgw/ and procutil.py from a separate repository at git
  HEAD (default ~/rex): the Windows install depends on a second repo and a moving target.
- tools/win/kiko_target.py:23 installs kikolib from PyPI `>=0.3.1,<0.4`, while the .deb copies the source tree: the
  two systems can run different kikolib builds.

Docs accuracy: accurate
- README.md gives .deb 0.4.0, matching `packaging/build-deb.sh`.

Duplicates / overlaps: tools/win/{winlnk,install,uninstall}.py overlap packaging/pkgkit; the Windows installer does not use pkgkit.

Next steps:
1. Add run_tests suites for rust, embedded, qt6/mac/tqt3, or state that they are out of scope.
2. Pin or vendor the external gateway files instead of reading git HEAD.
3. Decide `LLM:` vs `AI models:` and make the checker strict.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; tools/tests 14 tests OK; check_ai_header.py exits 1 today (3 files in tray/tqt3/tests have no attribution line, so the header suite is red); run_tests.py not run in full)
