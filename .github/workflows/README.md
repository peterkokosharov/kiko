<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# .github/workflows

GitHub Actions of the kiko repo. Only these five files are workflows.

| File | Trigger | What it does |
|---|---|---|
| tests.yml | every push, pull request, manual | `python tools/run_tests.py` on Ubuntu, Windows, macOS (Python 3.12), uploads test-results.txt; second job builds the GTK3 tray with cmake and runs ctest |
| win-tray.yml | manual, push touching tray/** | builds the native Windows tray with cmake, runs ctest, uploads artifact win-kiko-tray |
| kiko-lite-pypi.yml | tag `kiko-lite-v*` | checks tag == kiko_runtime_lib.__version__, builds, then publishes to PyPI (Trusted Publishing, no token) |
| kikolib-pypi.yml | tag `kikolib-v*` | checks tag == kikolib.__version__, manifest check, build, publish to PyPI |
| kernel-gates.yml | push to branch rust-lib | judges every new commit of the push with the trusted kit (rust/lib-kit); KIT-OWNED, change only in a "KIT:" commit |

Release steps: ../../docs/PUBLISHING-KIKO-LITE.md and ../../docs/PUBLISHING-KIKOLIB.md.
Local equivalents: `python tools/run_tests.py`; gateway/tests/kiko/test_kikolib_workflow.py and
test_lib_kiko_e2e.py replay the tag and build checks.
Green run: all jobs pass. Red: open the failing step's log; a red tag run publishes nothing.
