# STATUS - tray/tqt3/src

Purpose: sources of the TQt3 applet: applet (331 lines), process control (193), log panel (390), models panel (354).

State: partial
Evidence:
- `git log -1 -- tray/tqt3/src` = 7f7dd0b 2026-11-28 "not compiled yet"; 8 files, 1.6k lines.

What works:
- Not verified (no TQt3 toolchain on the audit machine).

Missing / known gaps:
- `kiko_process.cpp` runs systemctl itself: a second copy of service control (the presenter has one).
- `kiko_log_panel.cpp:145` opens SQLite directly; other ports use the management API.
- `kiko_models_panel.*` uses `kt_edit` from the shared core; no model form, no exchange.

Docs accuracy: partly stale
- `tqt3/README.md` file table omits kiko_models_panel.* and the "Edit models" files.

Duplicates / overlaps: kiko_process vs `common/kt_presenter.c` control.

Next steps:
1. See tqt3/STATUS.md.

Audited: 2026-12-06, read-only; evidence = file:line / git log
