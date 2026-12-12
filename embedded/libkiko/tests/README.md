<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# libkiko/tests

- `test_main.c` - the unit tests (about 150 assertions) for buf, str, sse, retry, tokens, posix, keystore, http1, json;
  registered as ctest `kiko_tests` by `CMakeLists.txt`.
- `mock_upstream.py` - stdlib mock OpenAI-format upstream (stream, non-stream, 429, 500, slow). Run by hand:
  `python mock_upstream.py --help` for options; no test uses it yet.

Run: `bash ../scripts/check.sh` or `ctest --test-dir ../build --output-on-failure` after a build.
Green: `100% tests passed, 0 tests failed out of 1`. Red: the output names the failing assertion line in `test_main.c`.
Not verified here (no cmake/compiler on the 2026-12-12 host). State: [STATUS.md](STATUS.md).
