# tray/tk/tests

9 test files (85 test functions per an earlier count): model, edit, checkdrop, exchange, icons, backendsview, app_backends,
app_edit, app_keyping. Run (repo root): `python -I -m unittest discover -s tray/tk/tests -t tray`
(or `python tools/run_tests.py`). Green: `OK` (the `test_app_*` Tk-window tests are skipped without a display).
Red: the named test; Tk needs Tk 9 and, for window tests, a display. Not run by me in this pass.
