# STATUS - tray/python/tests

Purpose: unit tests for both trays in tray/python (old: config, control, backend, roles, logs, dialogs; new:
test_winapp.py).

State: partial
Evidence:
- git log -1: b0a80ca 2026-11-26 "tests: use the temp dir instead of a /tmp literal (Sonar S5443)"
- 6 test files; tests/__init__.py registers tray/python as package "tray".

What works:
- 77 tests OK, 5 skipped - ran `python -I -m unittest discover -s tray/python/tests -t tray/python` with
  PYTHONPATH=tray/wincore and PYTHONDONTWRITEBYTECODE=1 (nothing written).

Missing / known gaps:
- Most tests cover the old tray and dialogs (unreachable code); only test_winapp.py covers the tray tray-py installs.
- Needs PYTHONPATH=tray/wincore; tools/run_tests.py:149 sets it.

Docs accuracy: accurate
- README "What an LLM does" command is right once the wincore path is set.

Duplicates / overlaps: none found.

Next steps:
1. Drop the old-tray tests if the old tray is removed.

Audited: 2026-12-06, read-only; evidence = file:line / git log
