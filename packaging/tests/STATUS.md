# STATUS - packaging/tests

Purpose: unit tests for packaging/pkgkit plus, on Windows, an end-to-end build, install and uninstall of a fake app.

State: done
Evidence:
- git log -1 -- packaging/tests: 41ce387 2026-11-24
- Suite "pkgkit (unittest)" in tools/run_tests.py:177

What works:
- Run by `python tools/run_tests.py --only win`; not run in this audit.

Missing / known gaps:
- Nothing tests build-deb.sh or build-tray-gtk3-deb.sh (the .deb builds are only exercised by hand).

Docs accuracy: accurate
- README.md matches the one test file (test_pkgkit.py).

Duplicates / overlaps: none found.

Next steps:
1. Add a Linux smoke test that builds the .deb and checks its control file (Depends, Version).

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (ran on Windows with Python 3.14: Ran 6 tests, OK (3 s))
