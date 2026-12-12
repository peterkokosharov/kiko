# STATUS - packaging/pkgkit (sidecar; the folder is hash-checked, no file may be added inside)

Purpose: Windows-only zip packaging kit (build.py makes <name>-<ver>-win-x64.zip with install.cmd, payload, _pkg).

State: partial (version 0.1.0, Windows part only)
Evidence:
- git log -1 -- packaging/pkgkit: e4a5bdb 2026-11-24 (winlnk.py LF endings for SHA256SUMS)
- Tag pkgkit-v0.1.0 exists; README.md:3 "Version 0.1.0 (Windows part only)"

What works:
- Unit tests in packaging/tests/test_pkgkit.py via run_tests suite "pkgkit (unittest)"; not run in this audit.
- build.py refuses to run on files missing from SHA256SUMS; not re-run in this audit.

Missing / known gaps:
- The only consumers in this repo are its own test and tools/run_tests.py (grep of the tree). The kiko Windows
  installer (tools/win/) does not use it and has its own winlnk.py, install.py, uninstall.py.
- No Linux or macOS part.

Docs accuracy: accurate
- README.md lists the files that exist (build, install, uninstall, winlnk, manifest, templates, SHA256SUMS, CHANGES.md).

Duplicates / overlaps: tools/win/winlnk.py, install.py and uninstall.py cover the same ground for kiko itself.

Next steps:
1. Decide whether tools/win is rebuilt on pkgkit or declared the kiko-specific variant.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README read, matches files; `manifest.py check packaging/pkgkit` printed OK; pkgkit tests in packaging/tests: 6 OK)
