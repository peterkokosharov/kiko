# STATUS - tray/tqt3

Purpose: TDE (Trinity) kicker panel applet in TQt3 for Q4OS; a separate CMake project.

State: experimental (own code base; latest changes never compiled)
Evidence:
- `git log -1 -- tray/tqt3` = 7f7dd0b 2026-11-28 "Edit models window on the shared C core - not compiled yet".
- Own `tqt3/CMakeLists.txt`; its `kt_core` takes only some common files (:73-76). No CI job.

What works:
- The older applet code has its own tests (`tests/`); I could not run them (no TQt3 here) - not verified.

Missing / known gaps:
- Controls the service itself via `systemctl --user` (`src/kiko_process.cpp`), not through the shared presenter.
- Log panel reads the SQLite database directly (`kiko_log_panel.cpp:145`); other ports use the management API.
- Only "Edit models..." (`kiko_applet.cpp:154`); no Export/Import, no Add/Edit/Delete.
- `compat_headers/` is a large set of generated tq*.h forwarding headers committed to the repo.
- `tests/bin/{build-tests,run-tests}` are committed with CRLF line endings (bash will fail on them).

Docs accuracy: partly stale (README now opens with "experimental")
- README "The 11 fixes" is a history list, not user docs; README.bg-latin.md is the original in Latin letters.
- CMake and source headers use `LLM:` instead of the repo's `AI models:` line.

Duplicates / overlaps: qt6 and gtk3 (same job on other desktops); `kiko_process.cpp` duplicates presenter control.

Next steps:
1. Build on Q4OS (`tray/tools/build-q4os.sh`); decide whether to move onto the shared presenter.
2. Fix CRLF in tests/bin.

Audited: 2026-12-06, read-only; evidence = file:line / git log
