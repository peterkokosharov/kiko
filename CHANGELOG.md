<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# Changelog

kiko 0.4.0 is the first cleaned-up version; the package version is the one in `packaging/build-deb.sh`
(0.4.0 now, 0.3.0 before). Library tags: `kikolib-v0.2.0`, `v0.2.1`, `v0.3.1`, `v0.3.2`, `pkgkit-v0.1.0`
(kikolib stays 0.3.2; its own 0.4.0 is planned).

## 0.4.0

- gateway: **log retention for the text log.** New command `kiko purge-logs [--days N] [--no-vacuum] [--db PATH]` deletes
  stored prompts/answers (`responses`) older than N days (default 1, at least 1), switches the file to
  `auto_vacuum=INCREMENTAL`, VACUUMs it and truncates the WAL; `billing` is never touched. New setting
  `[logs] log_retention_days` (default 2, 0 = off): the proxy deletes old `responses` rows at start and every 6 hours
  and frees the space with `PRAGMA incremental_vacuum` in small steps. New databases are created with
  `auto_vacuum=INCREMENTAL`; an existing one needs one `purge-logs` run to switch. Deletes run in batches of 200 rows
  (one commit each, so the proxy keeps writing); the VACUUM at the end locks the db for a while, so run the first big
  purge with the proxy stopped. **Upgrade note:** with the default `log_retention_days = 2` an existing install
  deletes Text-log history older than 2 days at the first start; set 0 to keep everything. The setting is read from kiko.toml only (it is not in the web settings page, kikolib stays at 0.3.2); the Text-log setting `store_text` is unchanged.
- tray: **Providers** screen (kiko backends) in the shared C core and the Windows tray: list with key present/missing, Add (manual or from the catalogue), Edit, Test, Delete (in_use: disable its models), Start/Stop. A tray with `KIKO_PORT` other than 4000 gets its own single-instance mutex.

### Removed: the LiteLLM-era leftovers

- The old full proxy files in `gateway/` (`kiko_build.py`, `installer.cfg`, `install.sh`, `kiko.service`, `deb/`),
  the vendored LiteLLM test tree in `gateway/tests/` (about 4,000 files), the dead full-proxy test modules and
  fixtures, the old pystray tray in `tray/python` (`winapp.py` and its launcher remain as the `tray-py` variant)
  and the old tray root files. `tools/run_tests.py` no longer has a "stale" bucket: every failure counts.
- Docs of the old fork: `docs/gateway/DEV.md`, `STRIP-MANIFEST.md`, the LiteLLM-era diagrams and `INVENTORY.md`.

### Changed: versions and docs

kiko, the `.deb` packages, the trays and the Windows resources are 0.4.0; Python floor 3.12 (the `.deb` depends on
`python3 (>= 3.12)`). kikolib is a separate package and stays 0.3.2 (Python 3.11+); its 0.4.0 will come with a native
Rust version of some components. The front pages of `rust/` and `embedded/` now say what exists (experimental); the
Qt6, macOS and TQt3 trays are marked not maintained, the Windows and GTK3 trays supported. The embedded C sources got
the `AI models:` header line.

### Tests

`tools/run_tests.py` runs every suite that can run on the machine; the checked-in `test-results.txt` was dropped
(the file is generated locally and ignored). Two test fixes and a `conftest` without LiteLLM fixtures.

### Docs

Versions, Python 3.12 and the removed passages refreshed across the docs; STATUS files added; the Gemini client page
describes kiko's own Gemini front.

## Earlier (0.3.x and before the 0.4.0 clean-up)

#### Added: one install procedure; test ports

`docs/INSTALL.md` is now one numbered procedure (Windows, then Linux); the old Linux text is `docs/INSTALL-LINUX-DETAILS.md`. `kiko_chain.py` reads `KIKO_PORT` / `KIKO_GW_PORT` (default 4000 / 4100) so a test copy can run beside the real one.

#### Fixed: no console windows at Windows logon
The chain's children (gateway, kiko-lite) and helper calls start with `CREATE_NO_WINDOW`. `install.py tray
--autostart` now writes `kiko autostart.lnk` (pythonw, `kiko_chain.py --detach --then kiko-tray.exe`): chain plus
tray, no console. Replaces a hand-made `kiko autostart.cmd`.

#### Fixed: Ping sets the model status; never-checked models say so

- `POST /kiko/v1/models/{name}/ping` (and the pings of `/enabled` and the doctor) now set the health status
  `models.status` to `ok` when they succeed (a failed ping leaves it alone, as the health prober does for an
  unclear answer, so a rate limit does not evict a healthy model). Before, a model only ever pinged kept `unknown` in the
  tray's Status column next to "last check ok".
- Native tray "Edit models": the Status cell shows `not checked` for a model never pinged whose status is only
  `ok` / `unknown` (from an import or old traffic) and `ping failed` after a failed ping; a real `error` stays visible. A finished Ping updates the cell at once.

#### Changed: portable installer copies the split gateway

- `tools/win/install.py kiko` also copies `scripts/cgw/*.py` from a sibling checkout's git HEAD to `gateway/scripts/cgw/`
  (the upstream gateway was split from `claude_cli_gateway.py` into that package; without it the gateway stops with
  `No module named 'cgw'`). The files are in the install record, hash check and uninstall. A checkout without
  `scripts/cgw/` still installs. New tests: with and without cgw, tamper check, and a `python -I ... --help`
  smoke from the installed layout.

#### Changed: kikolib 0.3.0 (kikolib review follow-up)

- `yaml_lite` moved out of kikolib into the private `kiko_lite/yaml_lite.py` (still serves `kiko import` of an
  old kiko.yaml and the exchange reader). kikolib 0.3.0 no longer has it; vendored copies (some pin 0.2.1) must
  carry their own YAML reader or stay on 0.2.1. Kept after a usage check: websocket (spy), winhttp (Windows
  default, `KIKO_HTTP_IMPL=stdlib` switch documented), dcop keystore backend, tomlwrite, server watchdog/RSS/drain.

#### Added: backends and routing (schema v13, phase 1)

- Schema v13: `backends` table; models gain `backend`, `upstream_model`, `confidential_ok`. The migration from
  v12 only adds: one backend per provider (FREE only for nvidia, groq, gemini, openrouter), the Claude CLI gateway
  rows become `claude-comp` (aliases unchanged), class REVIEWER, record in `settings` `migration.v13.backends`.
  v12 kiko still opens a v13 file.
- Routing: alias -> full id `<backend>/<upstream>` (never falls through) -> globs / classes / direct.
  `haiku` / `sonnet` / `opus` follow the active Anthropic account (`account.active.anthropic`, manual switch).
  Chains keep one profile; FREE and `confidential_ok = 0` never join a WORK chain.
- Key references `/<profile>/NAME` (keystore `KIKO/<PROFILE>/NAME`, legacy fallback, `kiko-lite move-keys`).
- Management API for backends, v13 models and accounts; BackendSupervisor (cgw launcher, config folder only
  `<home>/sessions/<backend>`); CLI `backends`, `add-backend`, `start-backend`, `stop-backend`, `account`,
  `account-launchers`, `move-keys`, `add-model --backend/--upstream`; tk tray: Model list, Backends, Accounts.
- Backend children and `kiko_chain.py` no longer pass `ANTHROPIC_*`, `CLAUDE_CODE_OAUTH_TOKEN`,
  `CLAUDE_CODE_USE_*`, `OPENAI_*`, Codex/Gemini/Google keys, GitHub tokens or `CLAUDE_CONFIG_DIR` on.
- OpenRouter is a built-in provider again.

#### Removed (v13)

- The `ANTHROPIC_DEFAULT_<CLASS>_MODEL` routing fallback of the DB resolver (doctor `env_default_ignored`).

#### Policy: upstream = OpenAI chat-completions format only

kiko talks **only the OpenAI chat-completions format** to upstream providers (owner decision 2026-11-28). The
client-facing fronts stay: Anthropic `/v1/messages` (Claude Code), `/v1/chat/completions`, `/v1/responses` and
the Gemini-CLI front (`/v1beta/models/...:generateContent`). "OpenAI only" is about the upstream side. The native
Anthropic `/v1/messages` front keeps its full Anthropic semantics. The future C/OpenWrt kiko (kiko-wrt) supports
only the OpenAI format upstream. Design: `docs/design/2026-11-28-openai-only-upstream.md`.

#### Removed

- **Native Gemini API removed** (`gateway/kiko_lite/providers/gemini.py`, the `generateContent` translation).
  **Last version with it: 0.3.0** (the last tag before this change is `backup-before-depath-20261126`; there is
  no kiko release tag). Gemini now goes through its OpenAI-compatible endpoint
  `https://generativelanguage.googleapis.com/v1beta/openai/` with the Gemini key as Bearer token. Model rows
  `gemini/<id>` keep working unchanged.

#### Changed

- The upstream request is no longer built from a whitelist: OpenAI fields a client sends (chat front, or
  `kiko_openai` from the Anthropic front) pass through unchanged, minus a per-provider deny-list. Fields that
  would steer the target or the key (`api_base`, `api_key`, `extra_headers`, `model` ...) are never forwarded.
- Per-provider quirks are a data table (`providers/quirks.py`): Mistral (no `stream_options`, `any`, schema
  strip), Groq (deny `logprobs`/`logit_bias`/`top_logprobs`/`name`, temperature 0 -> 1e-8), OpenAI/Azure
  (`max_completion_tokens`), Ollama (no `tool_choice`), vLLM (explicit `tool_choice: auto`), llama.cpp
  (`--jinja` note), xAI (grok-4 model rule), Azure (api-version for legacy deployment URLs), Gemini
  (`extra_body.google`, thought signatures), DeepSeek (`thinking`).
- Provider extras round-trip losslessly: Gemini `extra_content.google.thought_signature`, DeepSeek
  `reasoning_content` (needed back with tools), OpenRouter-style `reasoning_details`. The Gemini-CLI front now
  also keeps the signature on streamed function calls.
- New providers: `deepseek`, `xai` (fixed base); `azure`, `ollama`, `vllm`, `llamacpp`, `lmstudio` (base from the
  model row; local servers default to their usual localhost port and need no key).
- Database schema v12 (automatic): native Gemini API bases in `providers` (and in custom model rows) move to the
  OpenAI-compatible base; every changed value is recorded in `settings` key `migration.v12.gemini`. `gemini/`
  model rows are untouched, so the LiteLLM export (`gemini/<id>`) stays valid.
