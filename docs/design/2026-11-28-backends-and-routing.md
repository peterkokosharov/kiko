<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko backends and routing (LiteLLM style) - design

Status: design 2026-11-28, revised after an independent review the same day; phase 1 implemented the same day (sec. 10). Owner decision:
instead of "session auth" (docs/design/2026-11-28-session-auth.md, now parked), kiko lets the user **register
backends** - local CLI gateways, remote OpenAI-compatible endpoints, API-key providers - and **routes** to them.
Every model is addressable as `<backend>/<upstream>` and by a short alias, like LiteLLM's `model_name` ->
`litellm_params.model`.

Fixed rules: production code stdlib only; upstream = OpenAI chat completions only (openai-only-upstream design); a
secret value is never stored in the DB, returned, logged or exported (keys-ping-exchange design); every
`/kiko/v1/*` route is loopback + management token.

Owner decisions (2026-11-28):
* kiko on **4000 is the only front door**; clients never talk to 4100 / 4101 / 4002 (loopback, per-backend token).
* `claude-comp` (cgw, work account, 4100, WORK) and `claude-personal` (cgw, personal account, 4101, PERSONAL).
* **OpenRouter stays available** ("if someone wants it, they can use it"): the `openrouter/` block in `resolver.py`
  is lifted in P1; profile FREE by default, user-editable (paid credits are possible).
* Free API-key providers = profile **FREE**, role **REVIEWER**; no automatic fallback into FREE (used explicitly).
* `haiku` / `sonnet` / `opus` follow the **active Anthropic account**, switched by hand (sec. 2.1); no automatic
  balancing between accounts.

## 1. Data model (schema v13)

### 1.0 Providers / backends catalogue (the defaults kiko offers)

| backend | kind | base_url | auth | default profile | managed |
|---|---|---|---|---|---|
| `nvidia` | provider (OpenAI format) | `https://integrate.api.nvidia.com/v1` | key `/free/NVIDIA_API_KEY` | FREE | external |
| `gemini` | provider (Google OpenAI compat) | `https://generativelanguage.googleapis.com/v1beta/openai/` | key `/free/GEMINI_API_KEY` | FREE | external |
| `groq` | provider | `https://api.groq.com/openai/v1` | key `/free/GROQ_API_KEY` | FREE | external |
| `openai` | provider | `https://api.openai.com/v1` | key, e.g. `OPENAI_API_KEY` | NULL (set by the user) | external |
| `openrouter` | openai_compat | `https://openrouter.ai/api/v1` | key `/free/OPENROUTER_API_KEY` | FREE (editable) | external |
| `opencode` | openai_compat (OpenCode Zen) | `https://opencode.ai/inference/openai/v1` (models: `GET https://opencode.ai/inference/v1/models`) | Bearer, key `/free/OPENCODE_API_KEY` | FREE, `confidential_ok = 0` | external |
| `opencode-local` | cli_gateway over `opencode run` (fallback only) | `http://127.0.0.1:4002/v1` | backend token | FREE, `confidential_ok = 0` | managed (P3) |
| `claude-comp` (owner also says "claude-local") | cli_gateway (cgw), work account | `http://127.0.0.1:4100/v1` | backend token | WORK | managed |
| `claude-personal` | cli_gateway (cgw), personal account | `http://127.0.0.1:4101/v1` | backend token | PERSONAL | managed (needs M5 rule, sec. 3.2) |

OpenCode Zen (docs checked 2026-11-28): plain model ids (`big-pickle`, `deepseek-v4.1-flash-free`,
`nemotron-3.5-super-vl-free`); an Anthropic route `.../inference/anthropic/v1/messages` also exists (not used:
OpenAI format only). Free Zen models are time-limited and several log or train on the data, hence
`confidential_ok = 0`. Streaming and tool calls on the hosted route: **verify live in P1**. `opencode serve` is
**not** used: it is OpenCode's own API with pairing auth, not OpenAI-compatible. mistral, deepseek, xai, azure and
the local servers stay available as built-in providers. Base URLs not named in Sources are from memory and are
checked when the row is built.

### 1.1 `backends` (new table)

| column | meaning |
|---|---|
| `name` PK | routing prefix `[a-z][a-z0-9-]{0,31}` |
| `kind` | `provider` (built-in `providers.PROVIDERS` entry: fixed base, own quirks) / `openai_compat` (https, remote) / `local_proxy` (loopback URL) / `cli_gateway` (cgw-like process) |
| `provider_type` | for `provider`: the built-in name; else NULL |
| `base_url` | OpenAI API root; fixed for `provider`, https for remote, http only to loopback |
| `quirks` | quirk set of `providers/quirks.py`; default from the provider, else `custom` |
| `managed`, `launcher`, `port`, `config_dir`, `autostart` | managed process (sec. 3); `launcher` = `cgw` (P1), `opencode`, `custom` (P3) |
| `auth`, `key_ref` | `none` / `key_ref`; `key_ref` = the key REFERENCE (sec. 1.4), never the value |
| `allow_env_keys` | 0 (default) = with a profile set, the key must be a keystore path (sec. 1.4); 1 = env/dotenv allowed |
| `confidential_ok` | 1 (default) / 0 = the provider may log or train on data: never WORK (sec. 2.2) |
| `vendor` | account vendor of a cli_gateway: `anthropic` / NULL (`openai` later); the backends of one vendor are its accounts |
| `profile` | `WORK` / `PERSONAL` / `FREE`; NULL = unset (doctor `profile_unset`; joins no chain of another profile) |
| `enabled`, `sort`, `note`, `status`, `status_at`, `status_error`, `status_ms` | last health check `ok` / `down` / `starting` / `auth_failed`; error redacted, max 200 chars |

P2 adds: `restart`, `args_json` / `env_json` / `env_unset_json` (custom launcher), `allow_unlisted`,
`last_limit_at` / `last_limit_msg`, `auth = managed_token` (kiko-generated per-backend bearer). In P1 cgw keeps
today's token mechanism: `claude-comp` uses `env:CGW_TOKEN` with `allow_env_keys = 1` (the token kiko_chain
already creates); `claude-personal` gets its own token file and env name the same way.

### 1.2 `models` (new nullable columns, kiko-full keeps working)

* `backend TEXT` (a `backends` name; no FK, kiko-full writes rows without it), `upstream_model TEXT` (the id sent
  upstream), `confidential_ok INTEGER` (NULL = the backend's value; 0 overrides).
* Existing: `alias`, roles (`model_roles`), `context_window`, `max_output`, `enabled`, `key_ref` (now an
  **override** of the backend's key; NULL = the backend's), prices, ping fields.
* The legacy columns `provider`, `api_base`, `api_key_env` are still **written** on every save, derived from the
  backend (a valid LiteLLM string where one exists, else `openai/<upstream>` + `api_base`), so kiko v12, kiko-full
  and the old CLI keep routing the same rows. When `backend` is set it is the truth for kiko v13.

### 1.3 Names

* **Alias** `[A-Za-z0-9._:-]{1,64}`, unique ignoring case (already enforced), **no `/`** for new rows. Legacy
  aliases with `/` keep working (doctor `alias_has_slash`, P2). Such an alias wins at rule 1 and can shadow a full
  id (`acme/m1` as alias and as backend `acme` + upstream `m1`); the P2 doctor names the shadowed full id. An alias equal to a class keyword wins over class
  routing, as today.
* **Full id** `<backend>/<upstream>`: addressable for every enabled row; when two rows share backend + upstream,
  the lowest priority value wins (doctor `duplicate_full_id`, P2).
* A backend name equal to a built-in provider prefix (`nvidia`, `groq`, `google` ...) is allowed only for
  `kind = provider` with that `provider_type`, so `nvidia/x` means the same before and after v13.

### 1.4 Key references with profile paths

The owner writes keys as WCM-style paths, e.g. `/free/NVIDIA_API_KEY`. `keys.parse_key_ref` returns
`(source, profile_or_None, NAME)`:

| form | source, profile | lookup |
|---|---|---|
| `/<profile>/NAME` or `keystore:/<profile>/NAME` | keystore, `work`/`personal`/`free` | WCM `KIKO/<PROFILE>/NAME` (keychain service `KIKO/<PROFILE>`, libsecret attribute `profile`); keystore only, never env |
| `NAME`, `keystore:NAME`, `env:NAME`, `dotenv:NAME` | as today, profile None | as today (`KIKO/KIKO_IDENTITY/NAME` in the keystore) |

Invariant (replaces the v11 text): `models.api_key_env` is **always the bare NAME**; the stored `key_ref` NAME
equals `api_key_env` (profile part ignored in the comparison); `set_key_ref` and `_upsert_in` write both together,
and `effective_key_ref` treats a NAME mismatch as stale as before. Validation: NAME rules unchanged; the profile
must equal the backend's (400 `key_profile_mismatch`); a backend with a profile and `allow_env_keys = 0` accepts
only the path form (400 `key_source_not_allowed`). Because two profiles may hold the same NAME, the gateway resolves
a path ref by the full path.

Keystore migration (one release): a path ref looks up `KIKO/<PROFILE>/NAME` first, then the legacy
`KIKO/KIKO_IDENTITY/NAME`; a hit on the legacy target gives doctor `key_legacy_target`. The tray offers "Move keys
to profile folders": it copies each value locally from the legacy to the profile target (value never over the API,
never shown) and deletes the legacy entry only after a successful read-back. The next release drops step two.

### 1.5 Migration v12 -> v13 (one transaction, only additions)

1. Create `backends`; add the model columns; seed class **REVIEWER** (keyword `kiko-reviewer`).
2. One backend per `providers` row (same name; `kind provider` when built-in, else `openai_compat` / `local_proxy`
   by host; `key_ref` = its `api_key_env`, `allow_env_keys = 1` so today's keys keep working). Profile **FREE only
   for the allowlist** `nvidia`, `groq`, `gemini`, `openrouter` and the aliases that point at them (`nvidia_nim`,
   `google`); their models gain the role REVIEWER. Every other backend: profile NULL, doctor `profile_unset`.
3. Model rows: the cgw rows (`provider cgw/*`, loopback base, made by `kiko_chain --init`) -> backend **`claude-comp`**
   (`cli_gateway`, vendor `anthropic`, managed, launcher `cgw`, port 4100, `config_dir` NULL = the CLI's default
   folder, `key_ref env:CGW_TOKEN`, profile WORK). Their aliases `haiku` / `sonnet` / `opus` are **not renamed**.
   A built-in prefix -> that provider's backend (created if missing); an own base matching a backend's base + key
   -> that backend; another own base -> new backend `custom-<host>` (profile NULL); unmappable -> backend NULL
   (legacy path, doctor `no_backend`). `upstream_model` = the id `map_row` computes today.
4. Setting `account.active.anthropic = claude-comp`.
5. Every created backend and assignment goes to `settings` key `migration.v13.backends` (JSON).
Reversible: v12 code sees `user_version >= 12`, does not migrate, ignores the new table and columns, serves the rows
by their (still filled) legacy columns. Undo by hand: drop `backends`, the columns, the settings key. Tested from a
real v12 file. The `providers` table stays (frozen). `claude-personal` is not created by the migration; it is added
from the catalogue (sec. 3.2).

## 2. Routing

Resolution of a request's `model` (`DBResolver`), first hit wins:

1. **Alias** exact, then case-insensitive. An alias listed in the code constant
   `ACCOUNT_ALIASES = {"anthropic": ("haiku", "sonnet", "opus")}` on a row of a vendor backend **follows the active
   account**: kiko serves the row with the same `upstream_model` on `account.active.<vendor>` (404
   `model_not_on_active_account` if that backend has none). Other aliases (`opus-comp`, `opus-personal`) are pinned.
2. **Full id** `<backend>/<upstream>`: split at the first `/`. When the first part **is a known backend name**, the
   answer comes from that backend only: the enabled row with that upstream, or an error (404 / 409 / 503) - it
   **never falls through** to rule 3 (else `claude-personal/opus` could land on the static table or a class).
   Full ids ignore the account switch.
3. **Legacy**: alias globs (`aliases` table), class keywords (`claude-opus-...` -> class routing; for a vendor's
   rows only the active account's backend is a candidate), the static direct `provider/model` form. The
   `ANTHROPIC_DEFAULT_<CLASS>_MODEL` env rule is **dropped** in v13 (the account switch replaces it; doctor notes a
   set variable as `env_default_ignored`).

### 2.1 Accounts: manual switch of the active vendor account

Use case: the work plan is used up -> one click to the personal account -> Claude Code (asking kiko on 4000 for
`opus` or `claude-opus-...`) works again. P1: the active account is the settings key `account.active.<vendor>`;
vendors, their account aliases and classes are code constants. The switch only changes where the account aliases
and the vendor's class routing land; it rewrites no alias and no row. **Manual only** (tray menu, API, CLI
`kiko-lite account anthropic claude-personal`); each switch writes one line to the kiko log
(`account switch anthropic: claude-comp -> claude-personal (tray)`). After the switch `opus` lands in PERSONAL by
the owner's choice; chains still never mix profiles, other profiles are untouched. Nothing switches on a 429.

```
Tray menu                                   Accounts panel (P2: tk / Win32 / web)
  kiko (ok)                                 + Accounts ------------------------------------------------+
  Anthropic account >  (*) claude-comp      | Vendor     Active           Others          Limit state      |
                       ( ) claude-personal  | anthropic  claude-comp      claude-personal 429 at 14:02:    |
  Models...                                 |            (WORK) ok        (PERSONAL) ok   "usage limit..." |
  Backends...                               |                    [Switch to claude-personal]  [Log...]    |
                                            | openai     - (TODO, Codex)                                  |
                                            +-----------------------------------------------------------+
```

API: `GET /kiko/v1/accounts` -> `{"accounts":[{vendor, active, backends:[{name, profile, status}]}]}`;
`POST /kiko/v1/accounts/{vendor}/active` `{"backend":"claude-personal"}` (400 wrong vendor, 409 disabled).
P2: `account_log(ts, vendor, from_backend, to_backend, source)` + `GET .../accounts/log`, the limit columns, the panel.

**TODO - Codex / ChatGPT accounts (later, same pattern).** Vendor `openai` on a Codex CLI gateway (shared core,
sec. 3.1, `codex exec` adapter), account aliases chosen then, same manual switch and log.

### 2.2 Failover and isolation

Applies to automatic routing (sec. 2.3); an explicit full id is not filtered. Only class routing yields several
candidates. The chain takes the profile of the best candidate and keeps only rows
of the **same profile**: WORK never to PERSONAL or FREE, PERSONAL never to WORK or FREE; FREE rows join no WORK or
PERSONAL chain (reached by alias, full id or `kiko-reviewer`). Rows with `confidential_ok = 0` are never in a WORK
chain, and a backend with `confidential_ok = 0` cannot get profile WORK (400; doctor `not_confidential` when a WORK
model points there). A `down` backend drops its rows to the end of the chain. Errors (OpenAI and Anthropic shapes):
`404 model_not_found`, `409 backend_disabled`, `503 backend_down` (redacted reason), upstream 401/403 ->
`backend_auth_failed`.

`GET /v1/models` lists, for enabled rows on enabled backends, every alias and full id, then the class keywords that
resolve; `owned_by` = backend; extra fields `kiko_backend`, `kiko_upstream`, `kiko_alias`. All fronts
(`/v1/messages`, chat, responses, Gemini-CLI) use the same resolver.

### 2.3 Profile at the front door (owner decision: one master key)

There is one master key and no profile at the front door. An **explicit full id** (`claude-personal/opus`,
`opencode/big-pickle`) is allowed from any connection: it is the user's explicit choice. Profile isolation (sec. 2.2)
and `confidential_ok` apply to **automatic routing** only: account aliases, class routing, failover chains and the
account switch. Keys, exports and the env rules keep their profile checks regardless.

## 3. Managed local proxies

A `BackendSupervisor` (generalises `kiko_runtime_lib.backend.BackendProcess`) runs inside the kiko server process:
`kiko_chain.py` starts kiko-lite, kiko-lite starts every enabled `managed + autostart` backend from the DB.
Start / stop are management API calls too. Health: `/health` every 30 s and on demand; `starting` until the first
answer (max 60 s). External backends are only pinged. Stop = the whole process tree. P2: restart on failure
(2, 4, 8, 16, 32 s; `crashed` after 5 failures in 10 min), log rotation and tail API.

### 3.1 Launchers (templates in code, not argv from the DB)

| launcher | command | phase |
|---|---|---|
| `cgw` | `<python> -I <cgw script> --port P --token-file <file>`; `CLAUDE_CONFIG_DIR = config_dir` when set | P1 |
| `opencode` | `<python> -I <opencode gateway script> --port 4002 ...` wrapping `opencode run --model M --format json`; models from `opencode models` (draft `docs/openrouter-local-proxy.md`, origin/main) | P3, fallback only |
| `custom` | `args_json` as argv, only when `kiko.toml [backends] allow_custom_commands = true` (file, not DB) | P3 |

Both CLI gateways share **one generic CLI-gateway core** (HTTP server, auth, host check, concurrency queue,
messages -> prompt, tool-call envelope, batch-then-SSE) with a small per-CLI adapter (argv, output parser, model
list, status command): one source, not a copy per CLI. Where the core lives is decided when opencode-local is built.
Upstream ids keep their own `/`: `opencode-local/opencode/deepseek-v4.1-flash-free`; the hosted Zen backend uses
plain ids: alias `deepseek-flash` -> `opencode/deepseek-v4.1-flash-free`.

### 3.2 Environment and config folder (P1 prerequisite, tested)

**Env scrub.** `BackendProcess.child_env` (`kiko_runtime_lib/backend.py`) today removes `MASTER_KEY`, `CGW_TOKEN`,
`*_API_KEY` and `KIKO_*` tokens but **keeps every `CLAUDE_*`** and anything else. v13 removes, for every backend
child: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_OAUTH_TOKEN`,
`CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`,
`OPENAI_*` (all), `CODEX_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GH_TOKEN`, `GITHUB_TOKEN`,
`COPILOT_GITHUB_TOKEN`, plus kiko's own secrets as today; `CLAUDE_CONFIG_DIR` is then set by kiko (or removed when
`config_dir` is NULL); other `CLAUDE_*` settings stay. Reason: an API key beats the CLI login, and the owner's
Claude Code points `ANTHROPIC_BASE_URL` at kiko - a child inheriting it would call kiko again.
`kiko_chain.py` (which copies the whole `os.environ` into kiko-lite today) removes `ANTHROPIC_BASE_URL`,
`ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_USE_*` and `CLAUDE_CONFIG_DIR`
before starting kiko-lite (provider keys read by `env:` refs stay). Tests: a fake backend script dumps its env;
none of the names above may appear, for both spawn paths.

**Config folder (M5).** `config_dir` is NULL (the CLI's default folder; only the migrated `claude-comp`) or exactly
`<kiko home>/sessions/<backend>/`, created by kiko with private permissions (0700 / owner-only ACL); any other value
is 400 `config_dir_not_allowed`. Never inside a synced folder; never exported or backed up. `claude-personal` is
offered only together with this rule (P1 if the rule lands in P1, else P2).

**Token files.** `BackendProcess._private` sets 0600 on POSIX and does nothing on Windows
(`kiko_runtime_lib/backend.py`), so backend token files rely on the folder's ACL: they live only under the user
profile (`<kiko home>` inside `%USERPROFILE%` / `%LOCALAPPDATA%`), never in `%PROGRAMDATA%` or a shared folder; the
supervisor refuses to start a backend whose token path is outside the user profile.

### 3.3 Account launcher commands (P1)

So the owner can start the interactive Claude CLI on either account with one command:
* `claude` = the company account, unchanged (the CLI's default folder, as `claude-comp` uses).
* `claude-personal` = a small wrapper, `claude-personal.cmd` (Windows) and `claude-personal` (POSIX sh), that sets
  `CLAUDE_CONFIG_DIR = <kiko home>/sessions/claude-personal` (the same folder as the `claude-personal` cgw backend,
  M5 rule), removes `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_OAUTH_TOKEN` and
  `CLAUDE_CODE_USE_*` (so neither a key nor kiko's base URL leaks in), then runs the real `claude` with all
  arguments (`exec claude "$@"` / `claude %*`). First use: `claude-personal auth login`.
* Generated by kiko (`kiko-lite account-launchers`, also run by the installer) with the absolute home path written
  in, installed next to the kiko tools on PATH, removed by the uninstaller; documented in `docs/KIKO-AND-CLI.md`.
  Test: a fake `claude` on PATH dumps its env and argv through both wrappers.

## 4. Panels: Backends and Models

### 4.1 Backends panel (tk in P1; Win32 and web in P2)

```
+ Backends ------------------------------------------------------------------------------+
| Search [________]                        [Add] [Edit] [Delete] [Test] [Start] [Stop]    |
| Name            Kind          Profile  Base / port               Managed  Status        |
| claude-comp     cli_gateway   WORK     127.0.0.1:4100            auto     ok  12:04 18ms|
| claude-personal cli_gateway   PERSONAL 127.0.0.1:4101            auto     down: not logged in |
| opencode        openai_compat FREE !c  opencode.ai/inference/... -        ok  12:02     |
| nvidia          provider      FREE     integrate.api.nvidia.com  -        ok  11:58     |
+-----------------------------------------------------------------------------------------+
Edit backend: Name [claude-personal]  Kind (cli_gateway v)  Profile (PERSONAL v)  [ ] Confidential OK
  Base URL [http://127.0.0.1:4101/v1]   Key [/personal/NAME]   [ ] Allow env keys
  [x] Managed  Launcher (cgw v)  Port [4101]  Config dir: <kiko home>\sessions\claude-personal (fixed)
  [x] Autostart                                                  [Test] [OK] [Cancel]
```

`!c` = `confidential_ok = 0`. "Test" = health + `GET /v1/models` of the backend; its ids fill the "Upstream model"
picker of the model dialog.

### 4.2 Models: what every variant must show and keep

Columns: Alias | Backend | Upstream model | Roles | Key | Status / last check | Context | Max out. Roles shows
static text until it gets focus, then a multi-select list (primary marked, at least one); Key shows a glyph
(present / missing / profile mismatch / legacy target) + the key_ref path and the 4-char hint, never the value; Ping
+ last check (time, ms); a red status always shows its reason. Setting a key: the user types NAME and the value
once; the **tray writes the value straight into the OS keystore** under `KIKO/<PROFILE>/NAME` (tk:
`kikolib.keystore`; Win32: `CredWriteW` in `tray/common`; web: the web process via `kikolib.keystore`, CSRF form,
loopback); only the reference goes to the management API.

## 5. UX variants for the owner to choose

**A. Compact table + per-model dialog with tabs**
```
+ Models ---------------------------------------------------+   +- Model: nemotron-ultra -------------------+
| Search [nemo___]  Backend (all v)    [Add] [Edit] [Delete]  |   | [General] [Key] [Limits] [Test]           |
| Alias           Backend      Status                        |   | Alias     [nemotron-ultra]                |
| nemotron-ultra  nvidia       ok 12:01                      |   | Backend   (nvidia v)                      |
| opus            claude-comp  ok 12:04                      |   | Upstream  [nvidia/nemotron-3-ultra-55B v] |
| opus-personal   claude-pers  down: not logged in           |   | Roles     REVIEWER  (list on focus)       |
| Enter = Edit   Del = Delete   F5 = Ping                    |   | [x] Enabled            [OK] [Cancel]      |
+-----------------------------------------------------------+   +-------------------------------------------+
```
+ Small main window fits a tray popup; the dialog grows by tabs, not columns.
+ Same shape as today's native `kt_dialog` table + `kt_edit` dialog and the web list page + edit page.
- One more window; comparing two models means opening two dialogs.
- Key/Limits behind tabs: the table needs Key and Status glyphs to stay useful at a glance.

**B. Master-detail split (no extra dialog)**
```
+ Models ------------------------------------------------------------------------------+
| Search [____]         | Alias [nemotron-ultra]  Backend (nvidia v)                     |
| > nemotron-ultra  ok  | Upstream [nvidia/nemotron-3-ultra-55B]  Roles REVIEWER         |
|   opus            ok  | Key  * /free/NVIDIA_API_KEY ...WXYZ  [Set...]                  |
|   opus-personal down  | Context [1M] Max out [64k]  Last check 12:01 412ms [Ping]      |
| [Add] [Delete]        | Status: ok                         [Save] [Revert]             |
+---------------------------------------------------------------------------------------+
```
+ Everything for one model visible, fast keyboard browsing; no modal windows.
- Needs a wide window and a splitter: awkward in a Win32 tray popup and a narrow browser.
- Dirty-state handling when the selection moves is extra presenter logic.

**C. Tree grouped by backend + detail pane**
```
+ Models and backends -----------------------------------------------------------------+
| Search [____]                     | (detail of the selected node: backend or model     |
| v claude-comp  WORK      ok       |  form, as in B)                                    |
|     haiku, sonnet, opus           |                                                    |
| v claude-personal PERSONAL down   |  Backend claude-personal: down - not logged in     |
|     opus-personal, ...            |  [Start] [Stop] [Test]                             |
| v nvidia       FREE      ok       |                                                    |
|     nemotron-ultra                |                                                    |
+---------------------------------------------------------------------------------------+
```
+ Backends and models in one place; a down backend explains all its red models at once.
- Search across a tree is harder in all three hosts; the column view is lost.
- Win32 needs a TreeView plus a second form: the most new native code.

**D. Inline-editable grid + slide-in detail**
```
+ Models ------------------------------------------------------------------------------+
| Search [____]  Alias          Backend       Upstream               Roles    Key   St  |
|                nemotron-ultra nvidia v      nvidia/nemotron-3-...  REVIEWER *     ok  |
|                opus           claude-comp v opus                   OPUS     -     ok  |
|                                                           [More >] opens a side panel |
+---------------------------------------------------------------------------------------+
```
+ Quick edits without leaving the table.
- Inline combo / multi-select cells are hard in Win32 ListView and tk Treeview; ten columns do not fit a tray.

**Owner's choice: A** (recommended), with the Backend filter (C's grouping without a tree), Key glyph and status reason in the
compact table, and the same dialog pattern for Backends. Plain controls in tk (Treeview + Toplevel +
ttk.Notebook), Win32 (ListView + tabbed dialog) and web (list + edit page); keyboard-first (type to search, Enter,
Del, F5); reuses the native core (`kt_presenter` list state and search, `kt_edit` Roles/Key cells, Ping and status
reason, `kt_exchange` Export/Import).

## 6. Management API (loopback + token)

| route | body / reply | phase |
|---|---|---|
| `GET /kiko/v1/backends` | `{"backends":[{name, kind, provider_type, base_url, quirks, managed, launcher, port, config_dir, autostart, auth, key_ref, key_present, allow_env_keys, confidential_ok, vendor, profile, enabled, status, status_at, status_error, status_ms, pid, models:N}]}` | P1 |
| `POST /kiko/v1/backends` | create; 400 bad name / URL / launcher / port / key ref / config_dir / WORK + not confidential; 409 exists | P1 |
| `POST /kiko/v1/backends/{name}` | partial update; rename refused | P1 |
| `POST /kiko/v1/backends/{name}/delete` | 409 while models use it, unless `{"models":"disable"}` | P1 |
| `POST /kiko/v1/backends/{name}/test` | `{"ok","ms","error","upstream_models":[...]}` | P1 |
| `POST /kiko/v1/backends/{name}/start` / `stop` | managed only, else 409 | P1 |
| `POST /kiko/v1/backends/{name}/restart`, `GET .../log` | | P2 |
| `POST /kiko/v1/models` | create `{alias, backend, upstream_model, roles, key_ref?, confidential_ok?, context_window?, max_output?}`; added disabled, enable pings first | P1 |
| `POST /kiko/v1/models/{name}` | partial update incl. alias rename; changing backend/upstream disables | P1 |
| `POST /kiko/v1/models/{name}/delete` | | P1 |
| `GET /kiko/v1/accounts`, `POST /kiko/v1/accounts/{vendor}/active` | sec. 2.1 | P1 |

`GET /kiko/v1/models` keeps every field (`name` = alias, `class`, `roles` ...) and adds `alias`, `backend`,
`upstream_model`, `full_id`, `profile`, `confidential_ok`, `backend_status`. Old trays ignore unknown fields;
path key refs show as text. `POST .../key_ref` accepts the path form. Doctor (P1): `no_backend`, `backend_down`,
`profile_unset`, `key_profile_mismatch`, `key_source_not_allowed`, `key_legacy_target`, `not_confidential`,
`env_default_ignored`. CLI: `add-backend`, `backends`, `start-backend`, `stop-backend`, `account`; `add-model` gains
`--backend` / `--upstream` (old `--provider/--api-base` still work and pick or create the backend).

Compatibility: `tools/win/kiko_chain.py --init` (hard-coded `MODELS = haiku/sonnet/opus`, `add-provider cgw` and
`add-model --provider cgw/<alias> --api-base ...`) must keep working unchanged: v13 `add-model` maps those rows to
`claude-comp` exactly as the migration does, and the aliases are not renamed (M6). The supervisor path (backends
from the DB) supersedes `--init` later; until then both give the same rows. The model routes stay **alias-only**:
`management._NAME` has no `/`, so no `/kiko/v1/models/{full id}` endpoints are added; a full id is resolved only
on the request path.

## 7. Export / import (P2)

* kiko XML/YAML **version 2**: `backends` before `models` (launcher, port, profile, key_ref, confidential_ok;
  `config_dir` as `${KIKO_HOME}/sessions/<name>`; never a token or value). Version 1 files still import. An
  import may add backend rows of any profile; profiles are enforced at run time (routing, key rules), not at import.
* LiteLLM `config.yaml`: `model_name` = alias; `litellm_params.model` stays a **valid LiteLLM string**
  (`nvidia_nim/...`, `openrouter/<upstream>`, else `openai/<upstream>` + `api_base`); the kiko form goes into
  `model_info.kiko_backend` / `kiko_upstream` / `kiko_profile`. `api_key: os.environ/NAME` (a path ref exports
  its NAME). cli_gateway backends export their loopback base with a header note; `?skip_local=1` leaves them out.
  `?profile=WORK` filters by profile.

## 8. Notes

**Security.** No value in DB, exports, logs or replies (tests extended to backends, path refs, child env). Profile
isolation in five places: key path vs backend profile, env-key rule, failover chains, `confidential_ok`, exports.
Custom launch commands only via kiko.toml.

**Terms.** Running `claude -p` through cgw with a personal or a company plan uses the vendor's own CLI as the
session-auth design (sec. 2) describes: kiko never touches the login tokens, and a cgw backend shares the plan's
limits with interactive use. Whether a company seat may be used this way is the owner's question 1 there; this
design does not change that answer.

**Tests (written first).**
* Migration from a real v12 file: cgw rows -> `claude-comp` with aliases unchanged; providers -> backends; FREE only
  for the allowlist (a v12 DB with `mistral` and a custom provider stays NULL); legacy columns unchanged; settings
  record; v12 code still opens a v13 file.
* Resolver: alias, account alias follows the switch, pinned alias does not, full id ignores the switch;
  **known backend name never falls through** (`claude-personal/unknown` is 404, not the static table or a class);
  `ANTHROPIC_DEFAULT_*_MODEL` ignored; profile-isolated failover; FREE and `confidential_ok = 0` never in a WORK chain.
* Keys: `parse_key_ref` triples; `api_key_env` always the bare NAME after `set_key_ref` and `_upsert_in`;
  profile mismatch and env-key refusal; path ref resolved by full path, env ignored; two-step lookup with legacy
  hit -> `key_legacy_target`; tray key move with read-back.
* Env scrub: both spawn paths (supervisor child, kiko_chain -> kiko-lite) with a fake script dumping its env.
* `config_dir` outside `<home>/sessions/<backend>/` -> 400; created folder is private.
* Supervisor with a fake proxy (start, health, stop tree, port taken); API auth on every new route; no value in any
  reply or log; `/v1/models` lists aliases and full ids; account switch logged, nothing switches on a 429.
* Live (manual, P1): OpenCode Zen streaming and tool calls on the hosted route.

**Phases.**
* **P1**: env scrub (prerequisite); schema v13 + migration; backends API; resolver (alias, account aliases, full id
  without fall-through, legacy without the env rule); key paths, env-key rule, two-step lookup; `confidential_ok`
  flag + validation + docs; lift the `openrouter/` block; models API create / update / delete; supervisor with the
  `cgw` launcher (`claude-comp`; `claude-personal` together with the config_dir rule); Accounts as a settings key +
  code constants (API, CLI, tray menu); account launcher `claude-personal` (sec. 3.3); tk tray Backends panel +
  chosen Models variant; CLI.
* **P2**: native Win32 tray (on `kt_presenter` / `kt_edit` / `kt_exchange`) and web pages; Accounts panel,
  `account_log`, limit fields; `allow_unlisted`; `managed_token`; restart policy, log tail; export v2 + LiteLLM;
  doctor `duplicate_full_id`, `alias_has_slash`.
* **P3**: `opencode` launcher (opencode-local, fallback) on the shared CLI-gateway core; `custom` launcher; Codex
  accounts; upstream discovery into the model picker for every backend; drop the legacy keystore lookup.

## 9. Questions for the owner

None open: front-door profile = one master key (sec. 2.3); UX = variant A (sec. 5).

## 10. Implementation notes (P1, 2026-11-28)

Phase 1 is built (commits after 057875a, branch main). Where the code differs from the text above, or the text
left a choice open, this is what was done and why:

1. **FREE in class routing.** Taken literally, "the chain takes the profile of the best candidate" lets a WORK
   class request fall into FREE as soon as the WORK rows report `error` (status ranks before priority, as in v12).
   That contradicts "no automatic fallback into FREE". Implemented: FREE rows are class candidates only for
   REVIEWER, or when no other profile has a candidate (a pure FREE home setup keeps working); the best candidate
   of that pool sets the chain's profile. Rows of other profiles (WORK vs PERSONAL vs NULL) still compete by
   status and priority as in v12.
2. **Full id on a built-in provider backend.** `nvidia/<unlisted id>` kept working before v13 (static
   `provider/model` form). Kept: a `kind = provider` backend whose name is its provider type answers an unlisted
   upstream with its own static entry (same provider, so no fall-through elsewhere); every other backend
   (`claude-personal/unknown`) is 404 `model_not_found`. 503 `backend_down` is not raised in P1: a `down`
   backend's rows go to the end of a chain, a single target is still tried (it may have recovered).
3. **claude-comp autostart vs kiko_chain.** `kiko_chain.py` still starts the gateway on 4100 itself. The
   supervisor finds the port answering and *adopts* it (checks it, never stops it). Autostart and the 30 s health
   loop run only in `serve_forever` (the app), not in an embedded `Server.start()`, unless
   `Config(backends_autostart=True)`. External backends are tested only on request (no traffic to remote
   providers every 30 s).
4. **kikolib unchanged.** kikolib is pinned at 0.2.1 (copied by other projects with SHA256SUMS). The profile
   keystore targets (`KIKO/<PROFILE>/NAME`, keychain service `KIKO/<PROFILE>`, libsecret attribute `profile`;
   kwallet/dcop and other stores: entry `<PROFILE>/<NAME>`) live in `kiko_lite/keys.py` on top of kikolib's
   store objects, until a kikolib release takes them over.
5. **Key move.** "Move keys to profile folders" is the CLI `kiko-lite move-keys` (local, read-back before the
   legacy entry is deleted), not a tray button yet (P2 with the other trays).
6. **Migration details.** The `cgw` providers row becomes no backend of its own (its rows make `claude-comp`);
   provider aliases (`google`, `nvidia_nim`) map to their canonical backend; a custom provider name with `_`
   (not a valid backend name) gets no backend, its rows get `custom-<host>`. `account.active.anthropic` is set
   only when `claude-comp` exists. The record `migration.v13.backends` is written for upgrades (not for a brand-new
   empty file). REVIEWER joins the default class list (`DEFAULT_CLASSES`). A model created through the v13 API
   keeps `key_ref` NULL (= the backend's key); migrated rows keep their v11 `key_ref`.
7. **Legacy columns of new rows.** Non-provider backends write `openai/<upstream>` + the backend base (valid for
   LiteLLM and v12 kiko); built-in providers write `<provider>/<upstream>`.
8. **Config folder on Windows.** The sessions folder is made private with `icacls /inheritance:r /grant:r
   <USERNAME>:(OI)(CI)F`, best effort and only when kiko creates it; the token-path rule refuses a home outside
   `%USERPROFILE%` / `%LOCALAPPDATA%` / `%APPDATA%`.
9. **kiko_chain gateway env.** Besides kiko-lite's env, the gateway child that `kiko_chain.py` starts itself
   gets the full backend scrub (it is a backend child too).
10. **Launchers.** `kiko-lite account-launchers [--dir DIR]` writes them (default: the app folder of a portable
    install, else `<home>/bin`). Hooking it into the installer / uninstaller is left for the next install change.
12. **Alias equal to a class keyword.** Sec. 1.3 says such an alias "wins over class routing, as today", but in
    v12 the class won (`opus` went to the best OPUS model, not the `opus` row). Implemented: an alias that *is* a
    class keyword keeps v12's class routing, except an account alias on a vendor backend (`opus` on
    `claude-comp`), which is rule 1 and follows the account switch. An alias that only *contains* a keyword
    (`kimi-sonnet`) is rule 1. This keeps today's catalogs routing as before (tested with the 2026-11-26 shape).
13. **`__call__` vs `candidates`.** The single target (used for model limits and `/v1/models`) is, for a class,
    the best ok / unknown row as in v12; `candidates` (the request path) gives the whole profile-pure chain.
11. **Not verified live (needs the owner's machine or network):** OpenCode Zen streaming and tool calls; the
    real cgw under the supervisor with `CLAUDE_CONFIG_DIR`; `claude-personal auth login` through the launcher.

## Sources

* LiteLLM proxy config (`model_list`, `model_name`, `litellm_params.model`, `api_base`, `os.environ/`) -
  https://docs.litellm.ai/docs/proxy/configs - checked 2026-11-28 for the keys-ping-exchange design (no page date);
  not re-fetched for this document.
* OpenCode Zen docs - https://opencode.ai/docs/zen/ - accessed 2026-11-28 (by the coordinator; summarised here):
  OpenAI base `https://opencode.ai/inference/openai/v1`, models list, Bearer key, plain model ids, Anthropic route,
  free-model data use.
* kiko repo, read 2026-11-28: docs/design/2026-11-28-openai-only-upstream.md, -session-auth.md,
  -kiko-models-keys-ping-exchange.md, -kiko-runtime-lib.md; gateway/kiko_lite/db.py (v12), resolver.py, keys.py,
  management.py, providers/; gateway/kiko_runtime_lib/backend.py; tools/win/kiko_chain.py;
  docs/WINDOWS-PORTABLE-INSTALL.md; tray/tk/app.py.
* rex `scripts/claude_cli_gateway.py` (C:\private\rex), read 2026-11-28: `/v1/models` lists `haiku`, `sonnet`, `opus`.
* OpenCode CLI gateway draft, `docs/openrouter-local-proxy.md` on origin/main (2026-11-28, status Draft), read
  2026-11-28; its `opencode run` / `opencode models` facts are the draft's, not verified here.
