# STATUS - tray/tqt3/tests

Purpose: tests and manual test apps for the TQt3 tray (small C++ smoke tests plus standalone panel apps).

State: partial
Evidence:
- `git log -1 -- tray/tqt3/tests` = f749d1f 2026-12-11 "docs(tqt3): add tray panel guide and screenshots".
- `tests/CMakeLists.txt` defines `run_tests`, `test_log_panel`, `test_models_panel_app`, and `test_panels_app`.

What works:
- Local build succeeded for test targets in this workspace (`cmake -S tray/tqt3/tests -B /tmp/kiko-tqt3-tests-build && make -C /tmp/kiko-tqt3-tests-build`).
- `test_models_panel` smoke test was run locally and passed (2/2) when built.
- `test_panels_app` (tabbed manual app) builds and starts; it can capture panel screenshots with `--screenshots`.

Missing / known gaps:
- No CI job runs these tests.
- Coverage is small (state-machine/log/models smoke + manual apps), not full UI behavior.
- Manual apps require a TQt3/TDE runtime and (for live data) a running local Kiko gateway/DB.

Docs accuracy: basic
- This STATUS reflects current files; there is no separate README in `tests/`.

Duplicates / overlaps: shared core has its own tests in `tray/common/tests`.

Next steps:
1. Run `run_tests` on a clean Q4OS/TDE machine.
2. Add focused tests for model dialog/panel behavior where practical.

Audited: 2026-12-11, updated after local build/test runs; evidence = CMakeLists / local build / local test run
