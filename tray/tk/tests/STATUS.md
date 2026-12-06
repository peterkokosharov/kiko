# STATUS - tray/tk/tests

Purpose: unit and Tk-window tests of the tk tray (model, edit, checkdrop, exchange, icons, backends, app tabs).

State: partial
Evidence:
- git log -1: adb5f66 2026-11-28 "backends P1: tk tray variant A (Model list + per-model dialog, Backends panel, Accounts switch)"
- 9 test files, 85 test functions (grep -c "def test").

What works:
- Run command (README): `python -I -m unittest discover -s tray/tk/tests -t tray`; wired in tools/run_tests.py:178.
- Not verified: not run here, because test_app_* open real Tk windows.

Missing / known gaps:
- No test file for wizard.py, client.py, launcher.py, __main__.py; backendsui.py only through test_app_backends.py
  (2 tests).
- Tk-window tests skip without a display, so a headless run does not exercise them.

Docs accuracy: accurate
- README names tests that exist (test_edit, test_checkdrop, test_exchange, test_app_keyping, test_icons,
  test_model, test_app_edit).

Duplicates / overlaps: none found.

Next steps:
1. Run once on a Windows desktop and note the counts here.

Audited: 2026-12-06, read-only; evidence = file:line / git log
