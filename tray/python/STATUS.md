# STATUS - tray/python

Purpose: the pystray + Pillow tray for Windows (`winapp.py` + `launcher.py`, installer target `tray-py`), kept as a
comparison variant next to `tray/tk` and the native `tray/win`.

State: partial (comparison variant; not the default tray)
Evidence:
- The old pystray tray (`app.py`, `control.py`, `config.py`, `backend.py`, `roles.py`, `logs.py`, `dialogs/`) and its tests
  were removed in 0.4.0 (commit 6ed4164). `git ls-files tray/python` = README, STATUS, `__init__.py`, `launcher.py`,
  `winapp.py`, `requirements.txt`, `tests/` (one test file).

What works:
- `tests/test_winapp.py`; run `PYTHONPATH=tray/wincore python -I -m unittest discover -s tray/python/tests -t tray/python`
  (also what `tools/run_tests.py` does). Not re-run in this documentation pass.
- `winapp.py` reuses `tray/wincore/kiko_tray_core.py` (`launcher.py` adds `../wincore` to `sys.path`).
- `tools/win/install.py` stages `launcher.py` as `kiko_tray_py.pyw` (target `tray-py`, private venv from the pinned
  `requirements.txt`: pystray 0.19.5, Pillow, six).

Missing / known gaps:
- `winapp.py` has no models / edit / export UI (`tray/tk` and the native trays have more).
- It needs PyPI at install time (pystray, Pillow), unlike the stdlib-only `tray/tk`.
- `dialogs/` may exist on disk as an empty folder with only `__pycache__` (untracked).

Docs accuracy: accurate - README lists only `winapp.py`, `launcher.py`, `requirements.txt` and `tests/`.

Duplicates / overlaps: `tray/tk` and `tray/win` cover the same contract (icon colour from /health on port 4000,
Start/Stop chain, copy token).

Next steps:
1. Decide whether to keep `tray-py` at all (it exists for comparison; the owner decides).

Audited: 2026-12-06 (refreshed after the 0.4.0 clean-up); evidence = file:line / git log
