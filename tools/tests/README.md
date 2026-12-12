<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# tools/tests

Unittests of the dev tools: `test_run_tests.py` (ctest summary parser, kiko-lite vs PyPI suite without network) and
`test_kikolib_guide.py` (guide demos in sync, HTML is the build of the Markdown, PDF exists).
Run from the repo root: `python -I -m unittest discover -s tools/tests` (do not add `-t tools`: the folder is not a package).
Green: `Ran 14 tests ... OK` (0.1 s on 2026-12-12, Windows, Python 3.14). Red: the failing test names the file; for the
guide run `python -I tools/kikolib_guide.py sync` then `html`. State: [STATUS.md](STATUS.md).
