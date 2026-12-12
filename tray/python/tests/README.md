# tray/python/tests

`test_winapp.py`: unit tests of the pystray Windows tray (`../winapp.py`). Run (repo root):
`PYTHONPATH=tray/wincore python -I -m unittest discover -s tray/python/tests -t tray/python` (or `python tools/run_tests.py`,
which sets the path). Green: `OK` (the icon test skips without Pillow). Red: the named test; check `PYTHONPATH`. Not run by me in this pass.
