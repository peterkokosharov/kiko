<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# gateway/tests (sidecar README; `tests/kiko/` is kit-frozen, do not add files there)

`tests/kiko/` holds the real tests (`test_kiko_*`, `test_kikolib_*`, `test_lib_kiko_e2e`, `test_web_*`, `test_spy`,
`test_code_shape`, ...), `tests/kiko/data/` the SQL/DB fixtures. `tests/test_litellm/` (if present) is an empty
untracked leftover, not a test.

Run, from `gateway/`, repo root and `gateway/` on `PYTHONPATH` (separator `;` on Windows, `:` elsewhere):

    python -m pytest tests/kiko -q -p no:cacheprovider

or `python tools/run_tests.py` at the repo root (sets the path itself). Full run about 9 minutes on Windows.
Green = exit 0, 0 failed; about 85+ skips are normal (platform-specific). Red: without the `PYTHONPATH` the web and
spy tests fail to import, fix that first; then rerun the failing file alone. State and counts: `tests/STATUS.md`.
