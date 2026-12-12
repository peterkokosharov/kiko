# STATUS - gateway/kiko_lite (sidecar; also covers kiko_lite/providers/)

Purpose: the stdlib-only gateway: Anthropic /v1/messages plus OpenAI chat/responses and Gemini fronts, routing,
failover, SQLite model table + billing log, management API for the trays, CLI (`python -m kiko_lite`).

State: done (live core), one feature marked WIP
Evidence:
- `git log -1 -- gateway/kiko_lite` = 2b63b38 2026-11-29 "Tray: Add / Edit / Delete model dialog ... (WIP, not deployed)"
- 27 modules, ~11.4k lines (app.py 1222, db.py 1332, cli.py 1057, management.py 758, exchange.py 744,
  providers/openai_compat.py 670, catalog_xml.py 630); 0 imports of litellm (`tests/kiko/test_kiko_lite_no_litellm.py`)
- No change since 2026-11-29; later work happened in kiko_runtime_lib and the dist tools.

What works (run 2026-12-06, one pytest process per file, Python 3.14, no venv, stdlib + pytest only):
- 24 `test_kiko_lite_*` files + backends/management/model_dialog/models_keys_ping_exchange/writer_bounds files:
  all passed (e.g. app 61, body_validation 72, db 108+4 skipped, cli 47, toolshim 50, timeouts 26, backends_api 23,
  model_dialog_api 17). `test_kiko_lite_failover` 76 passed (67 s); `_bundle` did not finish in 150 s (not verified).
- The WIP model dialog: server side is wired and tested (`model_api.py` used by `management.py:651,655` and
  `db.py:692,715`; `test_kiko_model_dialog_api.py` 17 passed; documented in `docs/API-CONTRACT.md:176`).
  The commit message says "deploy pending"; nothing in the repo records that it was deployed.

Missing / known gaps:
- Size rules (file <= 500 lines, function <= 60) are broken by allow-listed entries (29 for kiko_lite + kiko_runtime_lib) in
  `tests/kiko/test_code_shape.py:31+` (e.g. `app.py::_Gateway._stream` 121 lines, `catalog_xml.py::_parse_model` 144).
- `providers/__init__.py:22,40-47` and `providers/quirks.py:30,68`: base URLs / quirks marked "[memory]" (5 + more)
  were never checked against provider docs.
- Header lines are mixed in one file: `app.py:3` `LLM:` and `:4` `AI models:`.
- `cli.py:219,240-248` still parses LiteLLM-style config (`model_list`, `litellm_params`) to import old configs;
  `app.py:812,1221` serves `/model/info` in LiteLLM shape for one client. Intentional compatibility, not dead.
- No README inside the folder (code only); sidecar `kiko_lite.README.md` added 2026-12-12; user-facing text is `docs/gateway/KIKO-LITE-README.md`.

Docs accuracy: partly stale
- Python floor aligned in 0.4.0: `docs/gateway/KIKO-LITE-README.md`, the PyPI package and the .deb all say 3.12
  (`kiko-lite-dist/pyproject.toml:20`, `build-deb.sh`); kikolib alone stays 3.11 (`kikolib/pyproject.toml:20`).
- The module docstrings (`app.py:5-33`, `providers/__init__.py:5-22`) match the code (OpenAI-only upstream).
- `docs/design/2026-11-28-openai-only-upstream.md` is marked "design" but the Gemini adapter is gone.

Duplicates / overlaps: `kiko_lite/yaml_lite.py` vs `kikolib/yaml_utils.py` (two YAML readers; a parity test
exists: `test_kikolib_yaml_utils.py`); status page `kiko_lite/ui.py` vs `web/` admin UI vs `spy/`.

Next steps:
1. Decide and record whether the model dialog is released. 2. Split app.py / db.py / cli.py or lower the
   allow-list. 3. Verify the [memory] provider URLs.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
