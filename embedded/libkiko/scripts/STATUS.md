# STATUS - embedded/libkiko/scripts

Purpose: one host check script (`check.sh`, 11 lines) for libkiko.

State: partial
Evidence: `cat check.sh`; uses presets debug and asan from `../CMakePresets.json` (both exist).
Not verified: not run (no cmake or C compiler on this host). The project log claims it passed on its author's host.
Gap: not called from CI or from `tools/run_tests.py`.

Last checked: 2026-12-12
