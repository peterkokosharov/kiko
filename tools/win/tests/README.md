<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# tools/win/tests

- `test_portable.py` (65 test functions) - install record, verify, rollback, uninstall of `portable.py`; slow (more than 2 minutes).
- `test_tray_variants.py` (8) - targets tray-tk and tray-py; reads the tray sources from git HEAD, has one network test.
- `test_ai_header.py` (1) - repo rule: every author header has an AI-models line (runs `tools/check_ai_header.py`).

Run from the repo root: `python -I -m unittest discover -s tools/win/tests` (or one file with `-p test_ai_header.py`), or
`python tools/run_tests.py --only win`. Green: `OK`. Red today: `test_ai_header` fails (3 files in `tray/tqt3/tests/` lack the
attribution line, 2026-12-12). The docstring command with `-t tools/win` fails (no `__init__.py`). State: [STATUS.md](STATUS.md).
