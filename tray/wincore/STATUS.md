# STATUS - tray/wincore

Purpose: one shared, stdlib-only behaviour core (kiko_tray_core.py, 200 lines) for the non-native Windows trays
(tk and python): config, health state, chain start/stop, token, clipboard.

State: done
Evidence:
- git log -1: 165aeaa 2026-11-26 "tests: fix stale Models-panel column index and venv-launcher pid mismatch in wincore tests; results PASS"
- Real single shared logic: used by tray/tk/__main__.py:20-26, tray/python/launcher.py:28, staged by
  tools/win/install.py:318 (`archive_head("tray/wincore")`); tools/run_tests.py:149,179.

What works:
- tests/test_core.py: 14 tests OK - ran `PYTHONPATH=tray/wincore python -I -m unittest discover -s
  tray/wincore/tests -t tray/wincore` (4.4 s, nothing written).
- Functions: load_config, health/state, chain_command, ChainOwner (start/stop child, pid-file check),
  kill_child_tree, copy_to_clipboard, tray_ini_text (lines 30-197).

Missing / known gaps:
- Only the tk and python trays use it; the native C trays (tray/win, gtk3, qt6) have their own copy of the same
  contract in C (tray/common), so "single shared logic" holds for the Python trays only.
- No README in the folder (the tk and python READMEs describe it).
- Windows-only paths (kill_child_tree, clipboard) not checked on Linux or macOS.

Docs accuracy: accurate
- Root README tray table (README.md:57) names it as the shared logic of tray/tk; it lacks its own row.

Duplicates / overlaps: tray/common (C core) does the same job for native trays; the old pystray tray
(with its own start/stop code) was removed in 0.4.0.

Next steps:
1. Add a one-line README.md or a row in the root tray table.

Audited: 2026-12-06, read-only; evidence = file:line / git log
