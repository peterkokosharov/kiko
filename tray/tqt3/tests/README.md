# tray/tqt3/tests

Tests for the TQt3 applet. A separate CMake project (needs TQt3/TDE, Linux, a `DISPLAY`).

| File | What it is |
|---|---|
| `test_runner.{h,cpp}` | Tiny test framework (`test_suite_add`, `run_all_tests`) |
| `test_main.cpp`, `test_state_machine.cpp` | Program `run_tests`: 4 cases on `kiko_process` (initial_state_is_stopped, state_transitions, state_to_string, service_name_handling) |
| `test_models_panel.cpp` | Program `test_models_panel`: 2 cases (constructs_hidden, has_expected_caption) |
| `test_log_panel.cpp` | Manual window of the log panel |
| `test_models_panel_app.cpp` | Manual window of the models panel + model dialog |
| `test_panels_app.cpp` | Manual tabbed app with every panel; `--screenshots <dir>` saves images |
| `test_info_dialogs_app.cpp` | Manual info dialogs; NOT built by CMake |
| `bin/build-tests`, `bin/run-tests` | Build into `tests/build/`, run `run_tests` |

Run: `bash bin/build-tests` then `bash bin/run-tests`; the second model test: `build/test_models_panel`.
Intended green: `Total: 4, Passed: 4, Failed: 0`, exit code 0 (and 2/2 for the models panel). **Current state: the build is broken (review H6), so no green result exists.**
Red: a `[FAIL] suite::test` line names the case; `Tests not built` means run build-tests; a Qt error about
the display means set `DISPLAY` (or use `xvfb-run`, not verified). If the build itself fails, see the runbook in `../README.md`.
