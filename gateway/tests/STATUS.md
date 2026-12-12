# STATUS - gateway/tests (covers tests/kiko/; sidecar file, kit-frozen folders stay untouched)

Purpose: tests of the gateway. `tests/kiko/` (84 tracked files) are the real tests; the vendored LiteLLM test tree and
the dead full-proxy modules were removed in 0.4.0.

State: done
Evidence:
- Part 1 of the clean-up: 6ed4164 (removed the vendored tree, about 4,000 files, and the dead modules), ef83436
  (`conftest.py` without the LiteLLM fixtures; `tools/run_tests.py` without the "stale" bucket: every error is a failure).
- `git ls-files gateway/tests` = 86 files (checked 2026-12-12). `pytest tests/kiko --collect-only` (cwd `gateway`, PYTHONPATH = repo root and
  `gateway`) collected 1,859 tests on 2026-12-06; collect-only on 2026-12-12 gave 1,837 (difference not reconciled); coordinator full run 2026-12-12: 0 failed, about 85+ skipped.

What works:
- All modules left target the live code: `test_kiko_lite_*`, `test_kikolib_*`, `test_kiko_backends_*`,
  `test_lib_kiko_e2e`, `test_kiko_runtime_lib*`, `test_web_*`, `test_spy`, `test_code_shape`, packaging and unit-name checks.
- Full run: not repeated in this documentation pass (about 9 minutes on Windows); `test-results.txt` predates the
  clean-up.

Missing / known gaps:
- Without `PYTHONPATH` holding the repo root and `gateway/` (as `tools/run_tests.py` sets it), the web and spy tests fail
  to import: run the tests through the runner (`TESTING.md`).
- `test_kiko_lite_bundle` builds zips from git and takes long; `test_kiko_lite_failover` takes about 67 s.
- `gateway/tests/test_litellm/` may exist on disk as an empty folder with only `__pycache__` (untracked).

Docs accuracy: accurate - `TESTING.md` was updated (Python 3.12+, no stale bucket).

Duplicates / overlaps: none known.

Next steps:
1. Regenerate `test-results.txt` with a full `python tools/run_tests.py` run before the tag.
2. Ask the kit owner before touching this folder (`rust/lib-kit/tools/check_kit.py` freezes `gateway/tests/kiko/`).

Audited: 2026-12-06 (refreshed after the 0.4.0 clean-up); evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
