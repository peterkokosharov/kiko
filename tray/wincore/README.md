# tray/wincore

`kiko_tray_core.py` (about 200 lines, stdlib only): the shared behaviour of the two Python Windows trays `tray/tk` and
`tray/python`: config (`load_config`), health and state, chain start/stop (`ChainOwner`), token, clipboard.
`tests/test_core.py`: 14 tests.

Run (repo root): `PYTHONPATH=tray/wincore python -I -m unittest discover -s tray/wincore/tests -t tray/wincore`
Green: `Ran 14 tests ... OK`. Red: the failing test names the function; Windows-only parts (`kill_child_tree`, clipboard)
fail on other OS. Last run by an earlier audit (14 OK); not re-run by me.
