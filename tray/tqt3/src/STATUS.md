# STATUS - tray/tqt3/src

Purpose: sources of the TQt3 kicker applet: applet UI/actions, service control, log panel, models panel, and model add/edit dialog.

State: partial
Evidence:
- `ls tray/tqt3/src` = applet/log/models/process sources + `kiko_model_dialog.*`.
- `git log -1 -- tray/tqt3/src` = e21340c 2026-12-11 "feat(tqt3): add model editor dialog and improve panels".

What works:
- Builds locally in this workspace (`cmake -S tray/tqt3 -B /tmp/kiko-tqt3-build && make -C /tmp/kiko-tqt3-build` produced `kiko_applet.so`).
- Installed applet binary was copied to `~/.local/lib/trinity/kiko_applet.so`; user confirmed it works in kicker.
- Status/Classes/Keys/Costs/Settings/About dialogs are implemented (Keys/Costs are table dialogs; Settings/About are plain text).
- Edit models panel loads live data via shared core (`kt_presenter`/`kt_edit`) and supports enable/role/key-ref/ping/save/cancel/refresh.
- Model add/edit/delete dialog exists (`kiko_model_dialog.*`) using shared `kt_model_form`/`kt_model_ops`.

Missing / known gaps:
- `kiko_process.cpp` controls the service via `systemctl --user` directly (separate from presenter control).
- `kiko_log_panel.cpp` reads SQLite directly (`~/.kiko/kiko.db`), not the management API.
- Export / Import / Doctor menu actions are placeholders (no TQt3 UI yet).
- No verified TDE CI build job for this target.

Docs accuracy: improved
- `tray/tqt3/README.md` lists the main source files and install steps.
- `tray/tqt3/docs/guide.md` documents panels/screens.

Duplicates / overlaps: `kiko_process.cpp` overlaps with `common/kt_presenter.c` control; qt6/gtk3 provide similar tray features on other desktops.

Next steps:
1. Build/test on a clean Q4OS/TDE machine.
2. Decide whether to move process control fully onto the shared presenter.
3. Implement Export/Import/Doctor UI or keep as explicit placeholder.

Audited: 2026-12-11, updated after local build/manual checks; evidence = file list / git log / local build
