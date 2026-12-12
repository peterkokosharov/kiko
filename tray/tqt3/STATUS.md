# STATUS - tray/tqt3

Purpose: TDE (Trinity) kicker panel applet in TQt3 (Q4OS / Linux Mint with Trinity); separate CMake project.

State: experimental, candidate for a feature freeze (not frozen yet; see open items)
Last checked: 2026-12-12 (docs, sources, CMake read; nothing built here - Windows machine, no TQt3)

Evidence:
- Own `CMakeLists.txt`: `kt_core` (shared C core `../common` incl. kt_exchange, kt_model_form, kt_model_ops + cJSON) and
  the module `kiko_applet.so`. No libcurl and no SQLite in `kt_core`; SQLite is linked by the applet for the log panel
  (the earlier STATUS text "SQLite + libcurl" was wrong for libcurl).
- Commits of 2026-12-11 (`b813b54` "repair build", `ba34ab2` "fix applet link deps", `e21340c`, `8f4d64e`) and 12
  screenshots show that it was built and run on a TDE desktop. Toolchain versions were not recorded. Not re-verified by me.
- Last verification (from its own docs): applet built with `cmake -S tray/tqt3 -B <dir> && make`, copied to
  `~/.local/lib/trinity/kiko_applet.so`, loaded in kicker (owner-confirmed 2026-12-11); test targets built; `test_models_panel`
  2/2 passed. WSL: could not be checked here (the guard denied `wsl`); a TQt3 toolchain there is not verified.

What works (per docs/commits, not verified by me):
- Menu: Start/Stop/Restart/Kill, Status, Show Logs, Edit models, Model classes, Keys, Costs, Settings,
  Export/Import/Doctor (placeholder), About, Configure.
- Edit models (shared core) plus Add/Edit/Delete model dialog. User guide: `docs/tray/tqt3.md`.

Open items / mismatches:
1. Export / Import / Doctor is a text placeholder (`kiko_applet.cpp:435`), although `kt_exchange` is linked.
2. Service control (`kiko_process.cpp`, systemctl) and log panel (direct SQLite) are a second code path next to the presenter.
3. No CI job; `tray/tools/build-q4os.sh` runs ctest but `tests/` is a separate project with no `add_test`.
4. `tests/test_info_dialogs_app.cpp` is not in `tests/CMakeLists.txt`; `tests/test_log_panel.cpp` uses `QMainWindow`
   (not `TQMainWindow`) - build not verified.
5. Unit coverage is small: 4 state-machine tests + 2 models-panel tests; panels are checked by hand (`test_panels_app`).
6. `README.bg-latin.md` is older than README.md.
7. `compat_headers/` holds 326 committed forwarding headers.
8. Other docs (`../STATUS.md`, root README, `../common/STATUS.md`) still say "never built" / "omits kt_exchange"; they predate 2026-12-11.

Next steps: build and run `tests/` on a clean Q4OS (runbook in README.md), record the toolchain versions here, then freeze.
