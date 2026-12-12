<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# tools

Repo-level dev tools. Standard library only, except the test packages in `requirements-test.txt` (tests may use pip).

| File | What |
|---|---|
| `run_tests.py` | the one test entry: `python tools/run_tests.py [--no-venv] [--only header,win,tray-python,gateway,lite-pypi,ctest] [--out FILE]`; writes `test-results.txt`; exit 0 = no suite failed (suites that cannot run here are "NOT RUN") |
| `check_ai_header.py` | `python -I tools/check_ai_header.py`: fails if a file with an author header has no `AI models:` (or old `LLM:`) line |
| `kikolib_guide.py` | `python -I tools/kikolib_guide.py [all\|sync\|check\|html\|pdf]`: builds the kikolib user guide (Markdown to HTML to PDF) |
| `inject.py` | `python tools/inject.py FILE.xml [--dry-run] [--db PATH]`: load a models catalog XML into the kiko database |
| `build_tk_icons.py` | regenerates `tray/tk/icons.py` from the tray icon; `--check` exits 1 if out of date |
| `requirements-test.txt` | pytest and friends for the pytest suites |
| `win/` | portable Windows installer (README inside) |
| `tests/` | unittests of `run_tests.py` and `kikolib_guide.py` |

Green: `python tools/run_tests.py` ends with no FAIL line and exit 0. Red: open the named suite in `test-results.txt`; for a
header failure the file names are printed. Result of 2026-12-12 (Windows, Python 3.14): `tools/tests` 14 OK;
`check_ai_header.py` currently exits 1: 3 files in `tray/tqt3/tests/` lack the attribution line. Full `run_tests.py`
not run. Folder state: [STATUS.md](STATUS.md).
