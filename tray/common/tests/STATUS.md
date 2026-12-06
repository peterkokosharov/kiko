# STATUS - tray/common/tests

Purpose: C unit tests for the portable tray core (no GUI), run through CTest.

State: done
Evidence:
- `git log -1 -- tray/common/tests` = dd200f6 2026-11-30.
- 10 test programs in `tray/CMakeLists.txt:176-177`: json, http, mask, ini, util_icon, edit, exchange, presenter,
  socket, model_dialog. Helpers: fake_view.h (a fake `kt_view`), kt_test.h.

What works:
- Linux CI builds and runs them (`.github/workflows/tests.yml:45-70`). Windows CI only builds (`win-tray.yml:23-27`).
- Not run by me: no cmake or compiler here - not verified.

Missing / known gaps:
- No separate test for kt_model_ops.c; no test of any real view (GTK, Win32, Qt, Cocoa).
- tqt3 has its own test tree (`tray/tqt3/tests`); qt6 and mac have none.

Docs accuracy: partly stale
- `tray/gtk3/README.md` says ctest has 7 tests; CMake registers 10. `docs/BUILD.md:4` says "6/6".

Duplicates / overlaps: none found.

Next steps:
1. Fix the test counts in README and BUILD.md (or drop the numbers).
2. Run ctest in the Windows CI job too.

Audited: 2026-12-06, read-only; evidence = file:line / git log
