# STATUS - tools/win/tests

Purpose: tests of the Windows installer: portable.py (install records, rollback), tray targets, AI-header rule.

State: partial
Evidence:
- git log -1: 339ade4 2026-12-04 "docs: one INSTALL.md procedure (Windows first); kiko_chain port env override"
- test_portable.py 65 test functions, test_tray_variants.py 8, test_ai_header.py 1.

What works:
- Wired in tools/run_tests.py:175 ("windows tools (unittest)").
- Not verified: the folder has no __init__.py, so `discover -s tools/win/tests -t tools/win` fails with
  "Start directory is not importable"; a run of test_portable.py from tools/win did not finish within 3 minutes
  here and was stopped.

Missing / known gaps:
- test_tray_variants.py needs the tray sources committed (reads git HEAD) and has a network test (its docstring).
- No test file for kiko_chain.py, kiko_target.py, winlnk.py or uninstall.py by name (may be covered inside
  test_portable.py; not checked).
- test_ai_header.py checks a repo rule, not the installer.

Docs accuracy: accurate
- test_tray_variants.py docstring run command (`-s tools/win/tests -t tools/win`) fails as above without a package
  marker; run via tools/run_tests.py instead.

Duplicates / overlaps: none found.

Next steps:
1. Add tests/__init__.py or fix the documented command; keep the long tests out of a quick run.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; test_ai_header.py ran: FAILED (3 tqt3 test files lack the attribution line); test_portable.py did not finish in 280 s and showed at least one F before the timeout (not diagnosed, not verified))
