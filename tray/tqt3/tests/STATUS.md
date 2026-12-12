# STATUS - tray/tqt3/tests

Purpose: smoke tests and manual panel apps for the TQt3 applet.

State: broken (does not build, review H6)
Last checked: 2026-12-12 (CMake and sources read; not built or run here - needs TQt3/TDE on Linux)

Evidence:
- `CMakeLists.txt` defines 5 targets: `run_tests` (test_main + test_state_machine + kiko_process; 4 cases),
  `test_models_panel` (2 cases), `test_log_panel` (manual window), `test_models_panel_app` (manual),
  `test_panels_app` (manual, tabbed, `--screenshots <dir>`), plus the custom target `check` (runs `./run_tests`).
- Earlier notes (2026-12-11) said the targets built and `test_models_panel` passed 2/2. The review of 2026-12-12 (H6) shows this cannot hold now: `test_state_machine.cpp` calls a C API that does not exist, `kiko_process.cpp` has no moc in `run_tests`, `test_models_panel` lacks `kiko_model_dialog.cpp`, `test_log_panel` lacks moc and uses `QMainWindow`. Tests do not build; see `../docs/review-2026-12-12.md`.

Open items:
- No `add_test`/ctest registration; no CI job.
- `test_info_dialogs_app.cpp` (104 lines) is not built by any target.
- `test_log_panel.cpp` uses `QMainWindow`, not `TQMainWindow` - compile not verified.
- `test_main.cpp` registers only the state-machine suite; `test_models_panel` is a separate executable.
- `tests/build/` is created by `bin/build-tests` (git-ignored via `build/`).
