# STATUS - tray/python/tests

Purpose: unit tests of the Windows pystray tray (`winapp.py`). The tests of the old pystray tray were removed in 0.4.0.

State: done
Evidence:
- One test file, `test_winapp.py`; `tests/__init__.py` registers `tray/python` as the package `tray`.

What works:
- Run `python -I -m unittest discover -s tray/python/tests -t tray/python` with `PYTHONPATH=tray/wincore` (the runner,
  `tools/run_tests.py`, stages the package alias and sets the path). Not re-run in this documentation pass.

Missing / known gaps:
- Needs `PYTHONPATH=tray/wincore`.
- The icon test skips without Pillow.

Docs accuracy: accurate - the README "What an LLM does" command is right once the wincore path is set.

Audited: 2026-12-06 (refreshed after the 0.4.0 clean-up); evidence = file:line / git log
