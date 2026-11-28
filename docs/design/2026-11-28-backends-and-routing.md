<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko backends and routing (LiteLLM style) - design

Status: design only, 2026-11-28. No code changed. Owner decision of the same day: instead of "session auth"
(docs/design/2026-11-28-session-auth.md, now parked), kiko lets the user **register backends** - local proxies,
CLI gateways, remote OpenAI-compatible endpoints, API-key providers - and **routes** to them. Every model ends up
in kiko as `<backend>/<upstream>` plus a short alias, like LiteLLM's `model_name` -> `litellm_params.model`.

Fixed rules: production code stdlib only; upstream = OpenAI chat completions only (openai-only-upstream design); a
secret value is never stored in the DB, returned, logged or exported (keys-ping-exchange design); every
`/kiko/v1/*` route is loopback + management token.

Owner decisions (2026-11-28, second round), built into this version:
* **OpenRouter stays available** ("if someone wants it, they can use it"): the block in `resolver.py` is lifted in
  P1; backend `openrouter`, profile FREE by default (paid credits are possible, so the profile is user-editable).
* Backends `claude-comp` (port 4100, WORK) and `claude-personal` (port 4101, PERSONAL). kiko on **4000 stays the
  only front door**: clients never talk to 4100/4101/4002 (loopback, per-backend token).
* API-key free providers (nvidia, groq, gemini; more Google/GPT/NVIDIA later) = profile **FREE**, role
  **REVIEWER**. No automatic fallback into FREE: FREE models are used explicitly (reviews).
* The short names `haiku` / `sonnet` / `opus` follow the **active Anthropic account**, switched by hand in an
  Accounts panel (sec. 2.1). No automatic balancing between accounts.

## 1. Data model (schema v13)

### 1.0 Providers / backends catalogue (owner's list, the defaults kiko offers)

| backend | kind | base_url | auth | default profile | managed |
|---|---|---|---|---|---|
| `nvidia` | provider (remote, OpenAI format) | `https://integrate.api.nvidia.com/v1` | key_ref `/free/NVIDIA_API_KEY` | FREE | external |
| `gemini` | provider (remote, Google OpenAI compat) | `https://generativelanguage.googleapis.com/v1beta/openai/` | key_ref `/free/GEMINI_API_KEY` | FREE | external |
| `openai` | provider (remote) | `https://api.openai.com/v1` | key_ref (e.g. `/free/OPENAI_API_KEY`) | FREE (editable) | external |
| `openrouter` | openai_compat (remote) | `https://openrouter.ai/api/v1` | key_ref `/free/OPENROUTER_API_KEY` | FREE (editable: paid credits) | external |
| `opencode` | openai_compat (remote, OpenCode Zen) | `https://opencode.ai/zen/v1` **[to verify: does Zen offer an OpenAI-compatible API]** | key_ref `/free/OPENCODE_API_KEY` | FREE | external |
| `opencode-local` | cli_gateway over `opencode run` | `http://127.0.0.1:4002/v1` | managed_token | FREE | managed (launcher `opencode`) |
| `claude-comp` (owner also says "claude-local") | cli_gateway (cgw), work account | `http://127.0.0.1:4100/v1` | managed_token | WORK | managed (launcher `cgw`) |
| `claude-personal` | cli_gateway (cgw), personal account | `http://127.0.0.1:4101/v1` | managed_token | PERSONAL | managed (launcher `cgw`, own `CLAUDE_CONFIG_DIR`) |

groq, mistral, deepseek, xai, azure and the local servers stay available as before (built-in providers). Base URLs
other than nvidia, gemini, openai and the two cgw ports are from memory and are checked when the row is built.

### 1.1 `backends` (new table)

| column | meaning |
|---|---|
| `name` PK | the routing prefix: `[a-z][a-z0-9-]{0,31}`, e.g. `claude-comp`, `claude-personal`, `opencode`, `nvidia`, `groq` |
| `kind` | `provider` (a built-in entry of `providers.PROVIDERS`: fixed base, own quirks) / `openai_compat` (any https URL, remote) / `local_proxy` (loopback URL) / `cli_gateway` (a cgw instance) |
| `provider_type` | for `provider`: the built-in name (`nvidia`, `groq` ...); else NULL |
| `base_url` | OpenAI API root (`.../v1`); fixed for `provider`, https for remote, http only to loopback |
| `quirks` | quirk set name of `providers/quirks.py`; default from the provider, else `custom` |
| `managed` | 1 = kiko starts and watches the process (sec. 3); 0 = external, only pinged |
| `launcher` | managed only: `cgw` / `opencode` / `custom` (a template, sec. 3.1) |
| `args_json`, `env_json`, `env_unset_json` | managed only: extra argv, env NAME -> value (non-secret) or -> key ref (resolved at launch), names removed |
| `workdir`, `config_dir`, `port` | managed only: working folder, per-instance config folder (`CLAUDE_CONFIG_DIR`), loopback port |
| `autostart`, `restart` | managed only: 1/0; `never` / `on-failure` |
| `health_path` | `/health` (cgw) or `/v1/models`; default `/v1/models` |
| `auth` | `none` / `key_ref` / `managed_token` (kiko generates a bearer per managed backend, sec. 3) |
| `key_ref` | when `auth = key_ref`: the key REFERENCE (sec. 1.4), never the value |
| `vendor` | account vendor of a `cli_gateway`: `anthropic` (cgw) / `openai` (Codex, later) / NULL; the backends of one vendor are its accounts (sec. 2.1) |
| `last_limit_at`, `last_limit_msg` | last plan-limit reply seen (HTTP 429 or the CLI's usage-limit text), message redacted, max 200 chars |
| `profile` | `WORK` / `PERSONAL` / `FREE`; NULL = unset (doctor warning; joins no fallback chain of another profile) |
| `allow_unlisted` | 1 = `<backend>/<anything>` is passed through without a model row (default 0) |
| `enabled`, `sort`, `note` | |
| `status`, `status_at`, `status_error`, `status_ms` | last health check: `ok` / `down` / `starting` / `crashed` / `auth_failed`; error redacted, max 200 chars |

### 1.2 `models` (new nullable columns, kiko-full keeps working)

* `backend TEXT` - name of a `backends` row (no FK: kiko-full writes rows without it).
* `upstream_model TEXT` - the id sent upstream (`nvidia/nemotron-3-ultra-55B`, `opus`, `gpt-4`).
* Existing: `alias` (the short name), roles (`model_roles`), `context_window`, `max_output`, `enabled`,
  `key_ref` (now an **override** of the backend's key; NULL = the backend's), prices, ping fields.
* The legacy columns `provider`, `api_base`, `api_key_env` are still **written** on every save, derived from the
  backend (a valid LiteLLM string where one exists: `nvidia_nim/...` stays `nvidia/...`,
  everything else `openai/<upstream>` + `api_base`). So kiko v12, kiko-full and the old CLI keep
  routing the same rows. When `backend` is set it is the truth for kiko v13.

### 1.3 Names

* **Alias**: `[A-Za-z0-9._:-]{1,64}`, globally unique ignoring case (already enforced by the snapshot), **no `/`**
  for new rows (so an alias never looks like a backend id). Legacy aliases with `/` keep working; doctor
  `alias_has_slash` (info). An alias equal to a class keyword (`opus`, `sonnet`) wins over class routing, as today.
* **Full id** `<backend>/<upstream>`: always addressable for an enabled row; unique by (backend, upstream). Two
  rows on the same backend+upstream (e.g. different thinking flags) are allowed; the full id then resolves to the
  lowest priority value, the others are reached by alias only (doctor `duplicate_full_id`, info).
* A backend name equal to a built-in provider prefix (`nvidia`, `groq`, `ollama`, aliases like `google`) is allowed
  only for `kind = provider` with that `provider_type`, so `nvidia/x` means the same thing before and after v13.

### 1.4 Key references with profile paths

The owner writes keys as WCM-style paths: `/free/NVIDIA_API_KEY`. Accepted forms (`keys.parse_key_ref`):

| form | lookup | WCM target / keychain / libsecret |
|---|---|---|
| `/<profile>/NAME` (new; also `keystore:/<profile>/NAME`) | OS keystore only, that profile folder | `KIKO/<PROFILE>/NAME`; keychain service `KIKO/<PROFILE>` account NAME; libsecret attribute `profile` |
| `NAME`, `keystore:NAME`, `env:NAME`, `dotenv:NAME` | as today | `KIKO/KIKO_IDENTITY/NAME` (unchanged) |

`<profile>` is `work` / `personal` / `free` (any case; stored lower case). Validation: NAME as today (never
value-shaped, max 64); the profile must equal the backend's `profile` (400 `key_profile_mismatch`); a WORK
backend may not use a `/personal/...` key and the reverse. Because two profiles may hold the same NAME, the
gateway resolves a path ref **by the full path** (keystore only, no env fallback, so a work env variable never
answers for a personal backend); `api_key_env` keeps the bare NAME for old readers. Doctor gains
`key_profile_mismatch`, `key_missing` per path.

### 1.5 Migration v12 -> v13 (one transaction, only additions)

1. Create `backends`; add the two columns.
2. One backend per `providers` row (same name; `kind provider` when built-in, else `openai_compat` or
   `local_proxy` by host; `auth key_ref` = its `api_key_env`). Built-in API-key providers get profile **FREE**
   and their models gain the role **REVIEWER** (a new class, keyword `kiko-reviewer`, seeded by v13); other
   backends: profile NULL (doctor `profile_unset`).
3. Model rows: the cgw rows (`provider cgw/*` with a loopback base, made by `kiko_chain --init`) -> backend
   **`claude-comp`** (`cli_gateway`, managed, launcher `cgw`, port 4100, `config_dir` NULL = the CLI's default
   folder, auth `managed_token` with the existing `data/gwtoken`, profile `WORK`); a built-in prefix -> that
   provider's backend (created if missing); a row with its own base matching a backend's base + key -> that backend;
   another own base -> a new `openai_compat` backend `custom-<host>`; an unmappable row -> backend NULL (still
   served by the legacy path, doctor `no_backend`). `upstream_model` = the model id `map_row` computes today.
   The cgw rows `haiku` / `sonnet` / `opus` are renamed `haiku-comp` / `sonnet-comp` / `opus-comp`; the short names
   become **account aliases** (sec. 2.1, table `account_aliases(vendor, alias, upstream)`, seeded
   `anthropic: haiku, sonnet, opus`) with setting `account.active.anthropic = claude-comp`. v13 also seeds backend
   `claude-personal` (4101, PERSONAL, `config_dir = <home>/sessions/claude-personal`, disabled until the user has
   logged in there) with rows `haiku-personal` / `sonnet-personal` / `opus-personal`.
4. Every created backend and every assignment is written to `settings` key `migration.v13.backends` (JSON).
Reversible: v12 code sees `user_version >= 12`, does not migrate, ignores the table and columns and serves the rows
by their legacy columns (still filled). Full undo by hand: drop `backends`, the two columns, the settings key.
Tested from a real v12 file. The `providers` table stays (frozen; the v13 web/CLI write `backends`).

## 2. Routing

Resolution of a request's `model` string (`DBResolver`), first hit wins:

1. **Alias** exact, then case-insensitive (unique by rule 1.3).
1b. **Account alias** (`haiku` / `sonnet` / `opus`): the model row with that upstream on the vendor's **active**
   account backend (sec. 2.1).
2. **Full id** `<backend>/<upstream>`: split at the first `/`; backend must exist and be enabled; then a model row
   with that upstream; without a row only when `allow_unlisted = 1` (then the backend's key, quirks, no limits).
3. **Legacy**: alias globs (`aliases` table), class keywords (`opus`, `claude-sonnet-...` -> class routing),
   `ANTHROPIC_DEFAULT_*_MODEL`, the static direct `provider/model` form. Class routing skips the rows of a
   vendor's **inactive** accounts (else a used-up work plan would silently fall to the personal one - automatic
   balancing, which is not wanted). Full ids are never filtered by the account switch.

Fallback (gateway failover, `candidates`): only class routing produces more than one candidate. The chain takes
the profile of the best candidate and keeps only rows of the **same profile**; WORK never falls to PERSONAL or
FREE, PERSONAL never to WORK or FREE. FREE rows join no WORK or PERSONAL chain; they are reached explicitly
(alias, full id, or the REVIEWER class keyword `kiko-reviewer`). A backend that is `down` or `crashed` drops its rows to the end of the chain (like status `error` today).
Errors (OpenAI and Anthropic error shapes): `404 model_not_found` (unknown name, or a backend without the
upstream), `409 backend_disabled`, `503 backend_down` (`status_error` text, redacted), `401/403` from upstream
mapped to `backend_auth_failed`.

`GET /v1/models` (OpenAI front) lists, for enabled rows on enabled backends: every alias and every full id, then
the class keywords that resolve; `owned_by` = backend; extra fields `kiko_backend`, `kiko_upstream`, `kiko_alias`.
The Anthropic `/v1/messages` front, the chat, responses and Gemini-CLI fronts all call the same resolver; no front
has its own routing. Per-model flags (thinking, toolshim, timeout) stay on the model row.

### 2.1 Accounts: manual switch of the active vendor account

Use case: the work plan is used up -> one click to the personal account -> Claude Code (which asks kiko on 4000
for `opus`, `sonnet`, `claude-opus-...`) works again. Per vendor exactly one backend is active (setting
`account.active.<vendor>`). The switch changes only where the account aliases and the vendor's class routing land;
it is **manual only** (tray, web, API, CLI `kiko-lite account anthropic claude-personal`). Each switch writes a log
line (`account switch anthropic: claude-comp -> claude-personal (tray)`) to the kiko log and a row to
`account_log(ts, vendor, from_backend, to_backend, source)`. Profiles stay as they are: after the switch `opus`
lands in PERSONAL by the owner's own choice; failover chains still never mix profiles, and other profiles and FREE
are not touched.

Limit state: the gateway sets a backend's `last_limit_at` / `last_limit_msg` when a reply is a plan limit (429 or
the CLI's usage-limit text); `claude auth status` gives login state where available. Nothing switches by itself.

```
Tray menu                                   Accounts panel (tk / Win32 / web)
  kiko (ok)                                 + Accounts ------------------------------------------------+
  Anthropic account >  (*) claude-comp      | Vendor     Active           Others          Limit state      |
                       ( ) claude-personal  | anthropic  claude-comp      claude-personal 429 at 14:02:    |
  Models...                                 |            (WORK) ok        (PERSONAL) ok   "usage limit..." |
  Backends...                               |                    [Switch to claude-personal]  [Log...]    |
  Accounts...                               | openai     - (TODO, Codex)                                  |
                                            | Last switch: 14:05 claude-comp -> claude-personal (tray)   |
                                            +-----------------------------------------------------------+
```

API: `GET /kiko/v1/accounts` -> `{"accounts":[{vendor, active, backends:[{name, profile, status, last_limit_at,
last_limit_msg}], last_switch}]}`; `POST /kiko/v1/accounts/{vendor}/active` `{"backend":"claude-personal"}`
(400 when the backend is not of that vendor, 409 when disabled); `GET /kiko/v1/accounts/log?lines=50`.

**TODO - Codex / ChatGPT accounts (later, same pattern).** Vendor `openai`: backends on a Codex CLI gateway (the
shared CLI-gateway core, sec. 3.1, with a `codex exec` adapter), account aliases chosen then, one row in the
Accounts panel, the same manual switch and log. Not built until the owner has a plan to use it.

## 3. Managed local proxies

A `BackendSupervisor` (generalises `kiko_runtime_lib.backend.BackendProcess`) runs inside the kiko server process,
so `kiko_chain.py` no longer hard-codes the cgw start: it starts kiko-lite, kiko-lite starts every enabled
`managed + autostart` backend from the DB. Start/stop/restart are also management API calls.

### 3.1 Launchers (templates in code, not free argv from the DB)

| launcher | command | per-instance |
|---|---|---|
| `cgw` | `<python> -I <cgw script> --port P --token-file <home>/backends/<name>/token` | `CLAUDE_CONFIG_DIR = config_dir` when set; env scrub of session-auth sec. 4 (no `ANTHROPIC_*` keys or base URL, no other vendor keys) |
| `opencode` | `<python> -I <opencode gateway script> --port P --token-file ...` (wraps `opencode run --model M --format json`) | `workdir`; same env scrub; models from `opencode models` |
| `custom` | `args_json` as argv | only when `kiko.toml [backends] allow_custom_commands = true` (file, not DB: a management-token holder must not be able to make kiko run any program) |

Several cgw instances = several rows: `claude-comp` (port 4100, default config folder), `claude-personal` (port
4101, `config_dir = <home>/sessions/claude-personal`). Ports must be loopback and free; start refuses a taken port.
OpenCode is a second **cli_gateway**, not `opencode serve` (that is OpenCode's web UI server with its own auth,
not an OpenAI API). The draft `docs/openrouter-local-proxy.md` (origin/main) wraps `opencode run --format json`
as an OpenAI-compatible server on 127.0.0.1:4002: `/v1/models` from `opencode models` (cached 60 s), max 4
processes, batch-then-SSE. It becomes backend `opencode-local` (port 4002, health `/health`; `opencode` is the
remote Zen backend); its upstream ids keep their own `/`, so alias `deepseek-flash` -> full id
`opencode-local/opencode/deepseek-v4.1-flash-free` (split at the first
`/`). **Both gateways share one generic CLI-gateway core** (HTTP server, auth, host check, concurrency queue,
messages -> prompt, tool-call JSON envelope, batch-then-SSE) with a small per-CLI adapter (argv, output parser,
model list, status command): one source, not a copy of cgw per CLI. Where the core lives (rex or kiko) is decided
when the opencode gateway is built; kiko only needs the launcher row.

Restart: `on-failure` restarts after 2, 4, 8, 16, 32 s; after 5 failures in 10 minutes status `crashed`, no more
tries until a manual start. Stop = the whole process tree (as today). Logs:
`<home>/logs/backend-<name>.log`, size-rotated (2 x 5 MB), tail via API. Health: `health_path` every 30 s and on
demand; `starting` until the first answer (max 60 s). External backends (managed 0) are only pinged.

## 4. Panels: Backends and Models

### 4.1 Backends panel (same in tk, Win32, web)

```
+ Backends ----------------------------------------------------------------------------+
| Search [________]                              [Add] [Edit] [Delete] [Test] [Start] [Stop] |
| Name            Kind         Profile  Base / port              Managed  Status        |
| claude-comp     cli_gateway  WORK     127.0.0.1:4100           auto     ok  12:04 18ms|
| claude-personal cli_gateway  PERSONAL 127.0.0.1:4101           auto     down: not logged in |
| opencode-local  cli_gateway  FREE     127.0.0.1:4002           auto     ok  12:02     |
| openrouter      openai_compat FREE    openrouter.ai/api/v1     -        ok  12:01     |
| nvidia          provider     FREE     integrate.api.nvidia.com -        ok  11:58     |
+---------------------------------------------------------------------------------------+
Edit backend: Name [claude-personal]  Kind (cli_gateway v)  Profile (PERSONAL v)
  Base URL [http://127.0.0.1:4101/v1]   Auth (o) managed token ( ) key: [/personal/NAME] ( ) none
  [x] Managed  Launcher (cgw v)  Port [4101]  Config dir [...\sessions\claude-personal] [Browse]
  [x] Autostart  Restart (on-failure v)   [ ] Allow unlisted models     [Test] [View log] [OK] [Cancel]
```

"Test" = health + `GET /v1/models` of the backend; the upstream ids it returns fill the "Upstream model"
picker of the model dialog.

### 4.2 Models: what every variant must show and keep

Columns: Alias | Backend | Upstream model | Roles | Key | Status / last check | Context | Max out. Rules carried
over: Roles shows static text until it gets focus, then a multi-select list (primary marked, at least one);
Key shows a glyph (present / missing / profile mismatch) + the key_ref path (`/free/NVIDIA_API_KEY`) and
the 4-char hint, never the value; Ping button + last check (time, ms); a red status always shows its reason.
Add/edit model: alias, backend, upstream name (picker from backend Test, or typed), roles, key override, limits,
flags. Setting a key: the user types NAME and the value once; the **tray writes the value straight into the OS
keystore** under `KIKO/<PROFILE>/NAME` (tk: `kikolib.keystore`; Win32: `CredWriteW` in `tray/common`; web: the web
process via `kikolib.keystore`, CSRF form, loopback); only the reference goes to the management API.

## 5. UX variants for the owner to choose

**A. Compact table + per-model dialog with tabs**
```
+ Models ---------------------------------------------------+   +- Model: nemotron-ultra -------------------+
| Search [nemo___]  Backend (all v)    [Add] [Edit] [Delete]  |   | [General] [Key] [Limits] [Test]           |
| Alias           Backend      Status                        |   | Alias     [nemotron-ultra]                |
| nemotron-ultra  nvidia       ok 12:01                      |   | Backend   (nvidia v)                      |
| opus-comp       claude-comp  ok 12:04                      |   | Upstream  [nvidia/nemotron-3-ultra-55B v] |
| opus-personal   claude-pers  down: not logged in           |   | Roles     REVIEWER  (list on focus)       |
| Enter = Edit   Del = Delete   F5 = Ping                    |   | [x] Enabled            [OK] [Cancel]      |
+-----------------------------------------------------------+   +-------------------------------------------+
```
+ Small main window fits a tray popup; the dialog has room for every field and grows by tabs, not columns.
+ Same shape as today's native `kt_dialog` table + `kt_edit` dialog and the web list page + edit page.
- One more window; comparing two models means opening two dialogs.
- Key/Limits hidden behind tabs: the table needs Key and Status glyphs to stay useful at a glance.

**B. Master-detail split (no extra dialog)**
```
+ Models ------------------------------------------------------------------------------+
| Search [____]         | Alias [nemotron-ultra]  Backend (nvidia v)                     |
| > nemotron-ultra  ok  | Upstream [nvidia/nemotron-3-ultra-55B]  Roles REVIEWER         |
|   opus-comp       ok  | Key  * /free/NVIDIA_API_KEY ...WXYZ  [Set...]                  |
|   sonnet-p      down  | Context [1M] Max out [64k]  Last check 12:01 412ms [Ping]      |
| [Add] [Delete]        | Status: ok                         [Save] [Revert]             |
+---------------------------------------------------------------------------------------+
```
+ Everything for one model visible, fast up/down browsing with the keyboard.
+ No modal windows; the web page works the same way.
- Needs a wide window and a splitter: awkward in a Win32 tray popup and on a narrow browser.
- Dirty-state handling when moving selection (save/discard prompt) is extra presenter logic.

**C. Tree grouped by backend + detail pane**
```
+ Models and backends -----------------------------------------------------------------+
| Search [____]                     | (detail of the selected node: backend form or      |
| v claude-comp  WORK      ok       |  model form, as in B)                              |
|     opus-comp, sonnet-comp, ...   |                                                    |
| v claude-personal PERSONAL down   |  Backend claude-personal: down - not logged in     |
|     opus-personal, ...            |  [Start] [Stop] [Test] [View log]                  |
| v nvidia       FREE      ok       |                                                    |
|     nemotron-ultra                |                                                    |
+---------------------------------------------------------------------------------------+
```
+ Backends and models in one place; a down backend explains all its red models at once.
+ Matches the `<backend>/<model>` mental model.
- Search across a tree (expand/collapse matches) is harder in all three hosts; column view is lost.
- Win32 needs a TreeView plus a second form; the most new native code of all variants.

**D. Inline-editable grid + slide-in detail**
```
+ Models ------------------------------------------------------------------------------+
| Search [____]  Alias          Backend       Upstream               Roles    Key   St  |
|                nemotron-ultra nvidia v      nvidia/nemotron-3-...  REVIEWER *     ok  |
|                opus-comp      claude-comp v opus                   OPUS     -     ok  |
|                                                           [More >] opens a side panel |
+---------------------------------------------------------------------------------------+
```
+ Quick edits without leaving the table; spreadsheet feel.
- Inline editors (combo in a cell, multi-select roles in a cell) are hard in Win32 ListView and tk Treeview.
- Easy to change something by accident; ten columns do not fit a tray window.

**Recommendation: A**, with the Backend filter (gives C's grouping without a tree), a Key glyph and the status
reason in the compact table, and the same dialog pattern for Backends. It is buildable with plain controls in tk
(Treeview + Toplevel + ttk.Notebook), Win32 (ListView + property-sheet style tabs) and web (list + edit page),
keyboard-first (type to search, Enter = edit, Del, F5 = ping), and it reuses the native core that just landed
(`kt_presenter` for list state and search, `kt_edit` for the Roles/Key cells, Ping and status reason, `kt_exchange`
for Export/Import) instead of adding a split or tree host per toolkit.

## 6. Management API (loopback + token)

| route | body / reply |
|---|---|
| `GET /kiko/v1/backends` | `{"backends":[{name, kind, provider_type, base_url, quirks, managed, launcher, port, config_dir, autostart, restart, auth, key_ref, key_present, profile, enabled, allow_unlisted, status, status_at, status_error, status_ms, pid, models:N}]}` |
| `POST /kiko/v1/backends` | create; 400 on a bad name, URL, launcher, port or key ref; 409 when it exists |
| `POST /kiko/v1/backends/{name}` | partial update; a rename is refused (delete + add) |
| `POST /kiko/v1/backends/{name}/delete` | 409 while models use it, unless `{"models":"disable"}` (they are disabled, `backend` kept) |
| `POST /kiko/v1/backends/{name}/test` | health + upstream list: `{"ok","ms","error","upstream_models":[...]}` |
| `POST /kiko/v1/backends/{name}/start` / `stop` / `restart` | managed only, else 409 |
| `GET /kiko/v1/backends/{name}/log?lines=200` | redacted tail |
| `POST /kiko/v1/models` | create `{alias, backend, upstream_model, roles, key_ref?, context_window?, max_output?, ...}`; added disabled, enable pings first (existing rule) |
| `POST /kiko/v1/models/{name}` | partial update incl. `alias` rename; changing backend/upstream disables the model |
| `POST /kiko/v1/models/{name}/delete` | |
| `GET /kiko/v1/accounts`, `POST /kiko/v1/accounts/{vendor}/active`, `GET /kiko/v1/accounts/log` | sec. 2.1 |

`GET /kiko/v1/models` keeps every existing field (`name` = alias, `class`, `roles` ...) and adds `alias`,
`backend`, `upstream_model`, `full_id`, `profile`, `backend_status`. Old trays ignore unknown fields; `key_ref`
values may now be paths, which old trays show as text. `POST .../key_ref` accepts the path form. Doctor gains
`no_backend`, `backend_down`, `backend_crashed`, `profile_unset`, `key_profile_mismatch`, `alias_has_slash`,
`duplicate_full_id`. The CLI gets `add-backend`, `backends`, `start-backend`, `stop-backend`; `add-model` gains
`--backend` and `--upstream` (old `--provider/--api-base` still work and pick/create the backend).

## 7. Export / import

* kiko XML/YAML **version 2**: a `backends` list before `models` (launcher, port, profile, key_ref; `config_dir`
  written relative to the kiko home as `${KIKO_HOME}/...`; never a token or value). Version 1 files still import
  (backends derived as in the migration).
* LiteLLM `config.yaml`: `model_name` = alias; `litellm_params.model` stays a **valid LiteLLM string** so the file
  runs (`nvidia_nim/...`, `openrouter/<upstream>`, else `openai/<upstream>` + `api_base`); the kiko form
  `<backend>/<upstream>` goes into `model_info.kiko_backend` / `kiko_upstream` / `kiko_profile` for a lossless way
  back. `api_key: os.environ/NAME` (a path ref exports its NAME; the header lists it). Managed and cli_gateway
  backends are exported with their loopback `api_base` and a header note that the colleague needs the same proxy
  running; with `?skip_local=1` they are left out and listed as losses.

## 8. Notes

**Security.** No value in DB, exports, logs or replies (existing tests extended to backends, paths, launcher env).
Managed tokens live in `<home>/backends/<name>/token` (0600 / profile ACL), never returned. `env_json` refuses
value-shaped text; secrets for a child go in as key refs resolved at launch. Custom commands only by kiko.toml.
Profile isolation is enforced in three places: key path vs backend profile, fallback chains, and exports (an
export may be filtered `?profile=WORK`).

**Terms.** Running `claude -p` through cgw with a personal or a company plan uses the vendor's own CLI as the
session-auth design (sec. 2) describes: kiko never touches the login tokens, and a cgw backend shares the plan's
limits with interactive use. Whether a company seat may be used this way is the owner's question 1 there; this
design does not change that answer.

**Tests (written first).** Migration from a real v12 file (cgw rows -> `claude-comp`, providers -> backends,
legacy columns unchanged, settings record); v12 code still opens a v13 file; resolver order (alias, full id,
`allow_unlisted`, legacy), profile-isolated failover; key path parse and profile mismatch; gateway resolves a path
ref by full path and ignores env; supervisor with a fake proxy script (start, health, crash/backoff, `crashed`,
stop tree, port taken); API auth on every new route and no value in any reply/log; `/v1/models` lists aliases and
full ids; account aliases follow the switch, full ids ignore it, class routing skips inactive accounts, every
switch is logged, nothing switches on a 429; FREE never joins a chain; export v2 and LiteLLM round trip; tray presenter tests (search, filter, dialog dirty state).

**Phases.**
* **P1**: schema v13 + migration; backends table and API; resolver with alias/full id/profile fallback; key paths;
  lift the `openrouter/` block in `resolver.py` (backend `openrouter` from the catalogue, sec. 1.0);
  models API create/update/delete with alias + upstream; `kiko_chain` runs `claude-comp` through the supervisor
  (cgw launcher only, no restart extras); `claude-personal`; Accounts switch (API, CLI, tk tray menu + panel);
  tk tray Backends panel + chosen Models variant; CLI.
* **P2**: native Win32 tray (on `kt_presenter`/`kt_edit`/`kt_exchange`) and the web pages, Accounts included; export v2 + LiteLLM.
* **P3**: supervisor extras (restart backoff, log rotation/tail, `custom` launcher), the `opencode` launcher on the
  shared CLI-gateway core,
  Codex accounts (TODO in sec. 2.1), per-profile master keys, upstream discovery into the model picker for every backend.

## 9. Questions for the owner

1. Which UX variant (sec. 5): A (recommended), B, C or D?
2. Per-account model aliases `opus-comp` / `opus-personal` (the short `opus` follows the switch) - fine?

## Sources

* LiteLLM proxy config (`model_list`, `model_name`, `litellm_params.model`, `api_base`, `os.environ/`) -
  https://docs.litellm.ai/docs/proxy/configs - checked 2026-11-28 for the keys-ping-exchange design (no page date);
  not re-fetched for this document.
* kiko repo, read 2026-11-28: docs/design/2026-11-28-openai-only-upstream.md, -session-auth.md,
  -kiko-models-keys-ping-exchange.md, -kiko-runtime-lib.md; gateway/kiko_lite/db.py (v12), resolver.py, keys.py,
  management.py, providers/; tools/win/kiko_chain.py; docs/WINDOWS-PORTABLE-INSTALL.md; tray/tk/app.py.
* rex `scripts/claude_cli_gateway.py` (C:\private\rex), read 2026-11-28: `/v1/models` lists `haiku`, `sonnet`, `opus`.
* OpenCode CLI gateway draft, `docs/openrouter-local-proxy.md` on origin/main (2026-11-28, status Draft), read
  2026-11-28; its `opencode run` / `opencode models` facts are the draft's, not verified here.
