# STATUS - tray/python/dialogs

Purpose: logic layer for dialogs (about, control, costs, keys, logs, roles, settings, status) of the older pystray
tray; no GUI code.

State: dead
Evidence:
- git log -1: e09efb4 2026-11-29 (Sonar cleanup, no behaviour change); 424 lines in 9 modules.
- No import of `dialogs` in tray/python/app.py or winapp.py (grep); only tray/python/tests/test_kiko_dialogs.py:24-25
  imports it.

What works:
- Its unit tests pass as part of tray/python/tests (77 OK, 5 skipped; see tray/python/STATUS.md).

Missing / known gaps:
- No GUI front-end: dialogs/gtk/ contains only __init__.py. Nothing renders these dialogs.
- Not used by winapp.py, the tray that tray-py installs.

Docs accuracy: partly stale
- tray/python/README.md lists dialogs/ with the "older pystray tray" but not that nothing calls it.

Duplicates / overlaps: tray/tk (edit.py, keydialog.py, exchange.py) and tray/win (C dialogs) implement the same
functions (roles, keys, status) in current form.

Next steps:
1. Remove together with the old tray, or keep as reference and say so in the README.

Audited: 2026-12-06, read-only; evidence = file:line / git log
