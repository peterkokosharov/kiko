# STATUS - tray/tqt3

Purpose: TDE (Trinity) kicker panel applet in TQt3 for Q4OS; separate CMake project.

State: partial / experimental
Evidence:
- `git log -1 -- tray/tqt3` = f749d1f 2026-12-11 "docs(tqt3): add tray panel guide and screenshots".
- Own `tray/tqt3/CMakeLists.txt` builds `kiko_applet.so` and `kt_core` (shared C core + cJSON + SQLite + libcurl).

What works:
- Builds locally in this workspace (`cmake -S tray/tqt3 -B /tmp/kiko-tqt3-build && make -C /tmp/kiko-tqt3-build`).
- Applet binary was installed to `~/.local/lib/trinity/kiko_applet.so` and user confirmed it loads in kicker.
- Menu actions: Start/Stop/Restart/Kill, Status, Show Logs, Edit models, Model classes, Keys, Costs, Settings, Export/Import/Doctor placeholder, Configure, About.
- Edit models panel uses shared core and includes model add/edit/delete dialog.
- Manual panel guide/screenshots exist in `tray/tqt3/docs/`.

Missing / known gaps:
- Service control is implemented in `src/kiko_process.cpp` via `systemctl --user` (not fully routed through presenter control).
- Log panel reads SQLite directly (`src/kiko_log_panel.cpp`), not the management API.
- Export / Import / Doctor are placeholders in TQt3 UI.
- `compat_headers/` contains a large set of committed TQt forwarding headers.
- No CI job builds/tests this target.

Docs accuracy: mostly current
- `README.md` describes build/install and main files.
- `docs/guide.md` describes panels and includes screenshots.
- `README.bg-latin.md` is older/original Latin-letter notes and may lag behind current behavior.

Duplicates / overlaps: qt6 and gtk3 trays cover similar functionality on other desktops; process control overlaps with common presenter.

Next steps:
1. Build and smoke-test on a clean Q4OS/TDE machine.
2. Decide whether to move process control to shared presenter.
3. Implement Export/Import/Doctor UI.
4. Consider reducing/cleaning committed `compat_headers/` if build allows.

Audited: 2026-12-11, updated after local build/manual checks; evidence = git log / local build / source inspection
