# STATUS - gateway/tests (covers tests/kiko/ and the vendored tree; sidecar file, kit-frozen folders stay untouched)

Purpose: tests of the gateway. `tests/kiko/` (115 tracked files) are the real tests; everything else under
`tests/` (4076 tracked files) is an unmodified copy of an upstream LiteLLM test suite.

State: partial (tests/kiko live but ~1/4 dead; vendored tree dead)
Evidence:
- `git log -1 -- gateway/tests/kiko` = 6f3ce68 2026-12-05 (a KIT commit); vendored tree: 6f0290e 2026-11-09
  (initial commit), later only 3958610 "neutral wording"
- `tools/run_tests.py:170` says the vendored tree "is not run"; `test-results.txt:29` (commit 54a9355, 2026-11-29):
  1631 passed, 27 skipped, 0 failed, 142 stale

What works (run 2026-12-06, one pytest process per file, Python 3.14, no venv, stdlib + pytest only):
- ~80 files pass cleanly here: all 24 `test_kiko_lite_*`, the 20 `test_kikolib_*` (e.g. websocket 60, yaml_utils
  127 + 67 skipped, winhttp 67), `test_kiko_backends_*`, `test_lib_kiko_e2e` (10 passed), `test_linux_packaging`,
  `test_code_shape` (3), `test_unit_name_consistency`, `test_kiko_tk_core`. `test_kiko_lite_failover` 76 passed in 67 s.
  `test_kiko_lite_bundle` (builds zips from git) did not finish in 150 s here: not verified.

Missing / known gaps (dead = needs the removed LiteLLM full proxy):
- 7 modules fail to import `litellm` or `fastapi`: test_kiko_auth_failclosed, _config_loader, _cred, _db,
  _master_key_credman, _nim_cost, _sqlite_logger (all listed stale in `test-results.txt:32-38`), plus
  `test_kiko_model_class` (imports `litellm.proxy.integrations.kiko_sqlite_logger`, line 27) and
  `test_kiko_contract_full_vs_lite` (469 lines; compares the dead "full" proxy with lite, so it cannot be run).
- Probably dead (full-proxy tests), and they only "error" here because `httpx` / `pytest_asyncio` are missing from my interpreter
  (the runner's venv installs them, `tools/requirements-test.txt`): test_kiko_429, _day_smoke, _full_tools,
  _gemini_generate, _gemini_stream, _messages_nonstream/_stream, _mock_backend, _models_endpoints,
  _monthly_cap, _previous_response_id, _responses_nonstream/_stream, _security, _shutdown, _step7. Test names such as
  test_messages_*, test_responses_*, test_stream_generate_* appear in the stale list `test-results.txt:40-175` (142 entries);
  the other files were not opened. Lite equivalents exist (`test_kiko_lite_*_routes`,
  `_gemini_front`, `_responses_front`), so little real coverage is lost.
- `test_kiko_local_cost_map` fails without httpx; it checks a LiteLLM cost map (legacy).
- Dead for a removed folder: `test_webui.py` (11 errors), `test_web_ui_legacy_default.py` (6 errors; also
  `test_webui_hardening` per the stale list) fail with FileNotFoundError on `gateway/web-ui/main.py`, which is
  not in the repo. `test_orjson_compat` needs litellm. `test_start_bat_*` (stale list) test the Windows zip script.
- The current `web/` and `spy/` tests pass (test_web_ui 60, test_spy 20, test_config_fix2 23, test_kiko_text_log 19)
  when `PYTHONPATH` holds the repo root and `gateway/` (as `run_tests.py:163` sets it); without it they fail to import.
- `tests/kiko/conftest.py` still holds LiteLLM fixtures (`tools/kiko_lite_tests_conftest.py:8`).
- The STALE regex hides these tests from the "failed" count; the runner lists them by name but nobody reviews them.
- Vendored tree: 3776 `.py` files (unit, e2e, integration, llm_translation, test_litellm ...), 4076 files in total incl. a
  `.wav` and `.png` (not checked file by file, no kiko import seen in a name search). It carries `AGENTS.md`, `README.MD` of the upstream project and
  `rust-python-harness/` + `test_litellm_rust/` (upstream Rust-harness tests, not the repo's `rust/` kernel tests).

Docs accuracy: partly stale - `TESTING.md` and `docs/gateway/DEV.md` still speak of the LiteLLM suites (not re-read
in full); `test-results.txt` is from 2026-11-29, not HEAD.

Duplicates / overlaps: `test_kiko_*` (full proxy) vs `test_kiko_lite_*` for the same routes; `test_web_ui.py` vs
`test_webui.py` vs `test_web_ui_legacy_default.py` (old and new web UI).

Next steps:
1. Remove the ~25 dead full-proxy modules and the vendored tree (dev copies only; kit freeze lists
   `gateway/tests/kiko/` in `rust/lib-kit/tools/check_kit.py` - ask the kit owner before deleting there).
2. Make the runner fail on collection errors that are not on a named, reviewed list.

Audited: 2026-12-06, read-only; evidence = file:line / git log
