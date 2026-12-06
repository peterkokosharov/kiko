# STATUS - tray/tqt3/tests

Purpose: tests for the TQt3 applet (state machine, log panel) with a tiny own runner.

State: unknown
Evidence:
- `git log -1 -- tray/tqt3/tests` = 6f0290e 2026-11-09 initial import (older than the applet changes of 2026-11-28).
- `tests/CMakeLists.txt:69,77`: targets run_tests, test_log_panel. In no CI job.

What works:
- Not run by me (needs TQt3) - not verified.

Missing / known gaps:
- Nothing covers kiko_models_panel or the link to the shared core.
- `bin/build-tests`, `bin/run-tests` have CRLF line endings.

Docs accuracy: none (no README here).

Duplicates / overlaps: the portable core has its own ctest in tray/common/tests.

Next steps:
1. Run once on Q4OS; convert the scripts to LF.

Audited: 2026-12-06, read-only; evidence = file:line / git log
