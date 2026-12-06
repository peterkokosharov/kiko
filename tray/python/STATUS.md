# STATUS - tray/python

Purpose: pystray + Pillow tray for Windows (winapp.py, installer target tray-py) plus an older pystray tray
(app.py) kept with its tests.

State: partial
Evidence:
- git log -1: e09efb4 2026-11-29 "Sonar code-smell cleanup in kiko_lite, runtime_lib, web, tools, tray (no behaviour change)"
- Two trays live here: new winapp.py (109 lines) + launcher.py (53), and older app.py (120) + control.py, config.py,
  backend.py, roles.py, logs.py, dialogs/.

What works:
- tray/python/tests: 77 tests OK (5 skipped) - ran `PYTHONPATH=tray/wincore python -I -m unittest discover -s
  tray/python/tests -t tray/python` (no files written).
- winapp.py reuses tray/wincore/kiko_tray_core.py (launcher.py:28 adds ../wincore to sys.path).
- tools/win/install.py:364-366 stages launcher.py as kiko_tray_py.pyw (target tray-py, private venv from the pinned
  requirements.txt: pystray 0.19.5, Pillow 13.0.0, six 1.17.0).

Missing / known gaps:
- Old tray is unreachable for users: no installer target or launcher imports app.py (launcher.py:36 loads
  tray.winapp only); app.py imports only tray.config and tray.control (app.py:8-9).
- dialogs/ (424 lines) is imported by tests only; app.py and winapp.py never import it. dialogs/gtk/ holds only an
  empty __init__.py.
- winapp.py has no models/edit/export UI (tray/tk and the native trays have more).
- Tests need the package alias "tray" (tests do `import tray.config`): tools/run_tests.py:142-143 stages it.

Docs accuracy: partly stale
- README says the older tray is "kept, with its tests" - true, but it does not say nothing installs or starts it.
- README "Start-menu entry: kiko tray (python)" matches tools/win/install.py (_TRAY_PY); file list is right.

Duplicates / overlaps: app.py vs winapp.py (two trays in one folder); tray/tk and tray/win cover the same contract
(icon colour from /health on port 4000, start/stop chain, copy token). The legacy tray/kiko_tray.py also imports
tray.app.

Next steps:
1. Decide: remove (or archive) app.py, control.py, config.py, backend.py, roles.py, logs.py, dialogs/ and their
   tests, or label them reference-only.
2. Say in the README that tray-py is a comparison variant, not the default tray.

Audited: 2026-12-06, read-only; evidence = file:line / git log
