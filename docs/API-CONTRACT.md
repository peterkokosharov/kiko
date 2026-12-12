# kiko management API contract (v1) — what the tray needs

Status: **implemented in kiko-lite** (`gateway/kiko_lite/management.py`, verified on Linux Mint 22.3).
`GET /health` stays unauthenticated; the tray reads it for the icon colour. Every dialog below is served
by `/kiko/v1/*`. A gateway that predates this module still degrades gracefully: the dialogs then show
"Management API not available" and only the `/health` state, icon colour and start/stop work.

## General rules

- Base URL `http://127.0.0.1:<port>` (default port 4000). **Loopback only**: the server must bind
  127.0.0.1 and refuse requests whose peer address is not loopback. No TLS. The tray never connects elsewhere.
- Prefix `/kiko/v1/`. JSON in and out, UTF-8, `Content-Type: application/json`.
- `GET /health` stays unauthenticated and unchanged: `{"status":"ok"}` (kiko-lite) or
  `{"status":"healthy",...}` (kiko-full). The tray treats `ok` and `healthy` as green; any other answer
  as orange; no answer as red.
- Auth: every `/kiko/v1/*` request carries `Authorization: Bearer <token>`. The token comes from env
  `KIKO_API_TOKEN` or the first line of `~/.kiko/api-token` (created by kiko on first start, mode 0600,
  random 32+ bytes). The tray sends it only to `/kiko/v1/*`, never to `/health`, and never shows or logs it.
  Missing or wrong token: `401`.
- **Secrets never leave kiko**: no endpoint returns an API key value, ever. Log lines are redacted by the
  server (the tray redacts again as a second line of defence).
- Errors: HTTP status + body `{"error":{"code":"<machine_code>","message":"<human text>"}}`.
  `400 bad_request`, `401 unauthorized`, `404 not_found`, `405 method_not_allowed`, `409 conflict`,
  `500 internal`, `503 unavailable`. The tray treats `404`/`405` on `/kiko/v1/*` as "API not available".

## Endpoints

### GET /kiko/v1/status
```json
{"api_version":1,"version":"0.4.0","state":"ok","uptime_s":3601,"pid":4242,
 "db_path":"C:\\Users\\me\\.kiko\\kiko.db","models_enabled":5}
```

### GET /kiko/v1/models
```json
{"models":[{"name":"opus-4","class":"OPUS","roles":["OPUS","EYES","CODER"],"roles_text":"OPUS, EYES, CODER","enabled":true,"status":"ok","context_window":1000000,"max_output":64000,
            "key_ref":"keystore:ANTHROPIC_API_KEY","key_present":true,"key_hint":"WXYZ",
            "last_ping_at":"2026-11-28T10:00:00+00:00","last_ping_ok":true,"last_ping_ms":412,"last_ping_error":null},
           {"name":"haiku-3","class":"HAIKU","roles":["HAIKU"],"roles_text":"HAIKU","enabled":false,"status":"unknown","context_window":null,"max_output":null,
            "key_ref":"GEMINI_API_KEY","key_present":false,"key_hint":null,
            "last_ping_at":null,"last_ping_ok":null,"last_ping_ms":null,"last_ping_error":null}]}
```
`key_ref` (schema v11) says where the key lives: `NAME` (env, then the OS keystore, then the kiko `.env`: today's
order), `env:NAME`, `keystore:NAME` or `dotenv:NAME`; `null` when the row has no valid key NAME. `key_present` honours the
source. `key_hint` is the last 4 characters of the value when it has at least 16, else `null` - never more of it.
The `last_ping_*` fields are the last ping through `/ping`, `/enabled` or the doctor (`null` = never pinged).
`class` is the PRIMARY class (a class name from `/kiko/v1/classes`); `roles` are all classes the model serves
(schema v10, primary first, at least one); `roles_text` is the same joined with `", "` for tables (the tray Models panel
shows it in its Roles column). `status` is a free short word (`ok`, `down`, `unknown`). `context_window` / `max_output` are token counts
(integers) or `null` when unknown; the tray shows them as `1M` / `128k` / `?` (same rule as `kiko-lite list-models`).

### GET /kiko/v1/models.xml
The same catalog as XML for tools and humans (one `<model>` per row: human name, full model id, key NAME, one `<role>` tag per
role, `<context>`, `<max_output>`, `<price per="1M">`). Loopback and token rules as every route here; `200`
`Content-Type: application/xml; charset=utf-8`. Schema `docs/schema/kiko-models.xsd`, description in `docs/MODELS.md`.
Also written by `kiko-lite export-models --xml [--out FILE]`. No key value is ever in it.
The reverse is the CLI `kiko-lite import-models --xml FILE` / `tools/inject.py` (docs/MODELS.md); it is not an HTTP route.

### GET /kiko/v1/classes
```json
{"classes":[{"name":"OPUS","keyword":"opus","role":"architect"}]}
```

### POST /kiko/v1/models/{name}/class
Request `{"class":"HAIKU"}`. `{name}`: `[A-Za-z0-9._:-]+`; class: `[A-Z0-9_]+`. Reply `200`
`{"name":"haiku-3","class":"HAIKU"}`; `404` unknown model; `400` unknown class. Atomic: the new class is
visible to the next request. Only the primary role moves (the old primary role is replaced, the other roles stay).
(The native trays use `/roles` and `/enabled` below through their "Edit models" window; this `/class` call stays as the C hook `kt_presenter_set_model_class`.)

### POST /kiko/v1/models/{name}/roles
Request `{"roles":["OPUS","CODER","EYES"],"primary":"OPUS"}`; `primary` is optional (default: the current primary if it is
still listed, else the first role). Roles: a non-empty list of up to 64 class names `[A-Z0-9_]+`. Reply `200`
`{"name":"opus-4","class":"OPUS","roles":["OPUS","EYES","CODER"]}`; `404` unknown model; `400` empty list or unknown class
(a model keeps at least one role). Replaces the whole set; a class alias then picks the model by role membership.

### POST /kiko/v1/models/{name}/enabled
Request `{"enabled":true}` (a JSON boolean). Reply `200` `{"name":"haiku-3","enabled":true}`; `404` unknown model; `400`
not a boolean or not JSON. Disabling is immediate. Enabling a disabled model first sends one minimal request
(`max_tokens` 1) straight to that model's own upstream through the gateway's probe (no routing, so the model's own
target is tested even while it is disabled; at most 40 s; shown in billing with route `probe`) and answers `409`
`{"error":{"code":"ping_failed","message":"... left disabled"}}` when it does not answer 200 (also on 429 or an odd
reply); the model then stays disabled. Used by the tk tray "Edit models" tab (its POST timeout is 60 s).

### POST /kiko/v1/models/{name}/ping
Body ignored (send `{}`). Sends one minimal request (`max_tokens` 1) straight to the model's own upstream through the
gateway's probe - the same path and the same 40 s limit as enabling - and stores the result. Reply `200`
`{"name":"haiku-3","ok":false,"ms":40012,"error":"no answer","at":"2026-11-28T10:00:00+00:00"}`; `error` is `null` when
`ok`, else a short redacted reason (at most 200 characters). `404` unknown model; `409`
`{"error":{"code":"cap_reached",...}}` for a paid model while the monthly cap refuses traffic (nothing sent, nothing
stored). The ping is billed with route `probe` like the health probes. Enabling (`/enabled`) stores its ping too.
A successful ping also sets the model's `status` to `ok` (with `last_check`); a failed one leaves `status` unchanged.

### POST /kiko/v1/models/{name}/key_ref
Request `{"key_ref":"keystore:ANTHROPIC_API_KEY"}`. Reply `200` `{"name":"opus-4","key_ref":"keystore:ANTHROPIC_API_KEY",
"key_present":true}`; the model's key NAME (`api_key_env`) becomes the NAME of the reference, so the gateway uses that key at
once. `400` for another form, a NAME longer than 64 characters or text shaped like a key VALUE (the message never repeats
it); `404` unknown model. The key value itself is never sent over this API.

### GET /kiko/v1/export?format=xml|yaml|litellm
The model list as a file (`Content-Disposition: attachment`): `xml` = the catalog of `/models.xml` (schema
`docs/schema/kiko-models.xsd`), `yaml` = the same content as kiko YAML, `litellm` = a LiteLLM proxy `config.yaml` that runs
as it is (`litellm --config config.yaml`; the header comment lists the environment variables to set; `api_key:
os.environ/NAME`; `general_settings.master_key: os.environ/LITELLM_MASTER_KEY`). Mapping and losses:
`docs/design/2026-11-28-kiko-models-keys-ping-exchange.md`. `400` unknown format. No key value is ever in it.

### POST /kiko/v1/import?format=xml|yaml|litellm&dry_run=1|0[&allow_retarget=1][&prune=1]
Body = the file. `dry_run` defaults to `1` (nothing written). Reply:
```json
{"format":"yaml","dry_run":true,"applied":false,"backup":null,
 "added":[{"name":"newbie","model":"groq/llama-4-scout","roles":["HAIKU"]}],
 "changed":[{"name":"fast","fields":["priority"]}],"unchanged":["ultra"],"removed":["old"],
 "losses":[],"errors":[]}
```
`dry_run=0` writes everything in one transaction after a backup next to the DB (`backup` = its file name). New models are
added DISABLED (enable them with `/enabled`, which pings first). A model whose model id, key or api_base would change is
refused unless `allow_retarget=1` (then it is changed and disabled). `removed` = in the DB but not in the file; they are
deleted only with `prune=1`. `losses` = what the format could not carry (LiteLLM). Any error (invalid file, an unknown YAML
construct or key - `line N: ...` -, a key value in the file, a refused re-point) answers `400` with the same body and
writes nothing.

### GET /kiko/v1/doctor[?ping=1]
The model-list report for the wizard:
```json
{"generated_at":"...","schema_version":11,"live_ping":false,
 "summary":{"models":5,"enabled":4,"keys_missing":1,"errors":1,"warnings":2},
 "models":[{"name":"fast","enabled":true,"provider":"gemini/gemini-flash-lite-latest","class":"HAIKU",
            "key_ref":"GEMINI_API_KEY","key_present":true,"key_source":"env","mappable":true,
            "last_ping":{"at":"...","ok":true,"ms":412,"error":null},"live_ping":null,"problems":[]}],
 "problems":[{"model":"slow","code":"key_missing","severity":"error","message":"key NVIDIA_API_KEY is not found"}]}
```
Codes: `duplicate_name`, `unknown_provider`, `bad_key_ref`, `key_missing` (error); `ping_failed`, `missing_key_ref`,
`key_ref_stale`, `key_not_in_source`, `keystore_no_answer` (warning); `never_pinged`, `no_price` (info). `ping=1` first
pings every mappable model whose key is present, 4 at a time (as `/ping`; a paid model is skipped while the monthly cap is
reached: its `live_ping` is `{"skipped":"<reason>"}`), so it can take about 40 s per 4 models that do not answer. Also
`kiko-lite doctor --json [--ping]`.

### GET /kiko/v1/keys
Names and presence only:
```json
{"keys":[{"name":"NVIDIA_API_KEY","present":true},{"name":"OPENAI_API_KEY","present":false}]}
```
Names are environment-variable names (`[A-Za-z_][A-Za-z0-9_]*`, max 64). Any other field is ignored by the tray.

### GET /kiko/v1/costs?days=N
`N` = 1..365, default 30.
```json
{"days":30,"today_usd":0.5,"period_usd":12.25,"cap_usd":50.0,
 "per_model":[{"model":"sonnet","usd":12.25,"tokens_in":1000,"tokens_out":500}]}
```
`cap_usd` is `null` when no cap is set.

### GET /kiko/v1/logs?lines=N
`N` = 1..1000, default 200. Newest last.
```json
{"lines":["2026-10-30 10:00:01 started","2026-10-30 10:00:02 request ok"]}
```

### Schema v13: backends, models, accounts (docs/design/2026-11-28-backends-and-routing.md)

Same rules (loopback + management token). Errors: `{"error": {"code", "message"}}`; codes include `bad_name`,
`bad_url`, `bad_kind`, `bad_launcher`, `bad_port`, `bad_profile`, `bad_key_ref`, `key_profile_mismatch`,
`key_source_not_allowed`, `not_confidential`, `config_dir_not_allowed` (400), `exists`, `in_use`,
`backend_disabled`, `not_managed`, `no_supervisor`, `not_running`, `not_started_by_kiko`, `last_of_role` (409), `not_found` (404).

| route | body / reply |
|---|---|
| `GET /kiko/v1/backends` | `{"backends":[{name, kind, provider_type, base_url, quirks, managed, launcher, port, config_dir, autostart, auth, key_ref, key_present, key_legacy, allow_env_keys, confidential_ok, vendor, profile, enabled, status, status_at, status_error, status_ms, pid, models, note, sort}]}` |
| `POST /kiko/v1/backends` | `{name, ...fields}` or `{name, "from_catalogue": true, ...overrides}`; 201 + the backend |
| `POST /kiko/v1/backends/{name}` | partial update; a rename is refused |
| `POST /kiko/v1/backends/{name}/delete` | `{}` (409 `in_use` while models use it) or `{"models": "disable"}` |
| `POST /kiko/v1/backends/{name}/test` | `{name, ok, ms, status, error, upstream_models:[...]}` (one `GET <base>/models`) |
| `POST /kiko/v1/backends/{name}/start` / `stop` | managed backends only: `{name, pid, running, adopted}` |
| `POST /kiko/v1/models` | `{alias, backend, upstream_model, roles, key_ref?, confidential_ok?, context_window?, max_output?}`; added **disabled** (enable pings first) |
| `POST /kiko/v1/models/{name}` | partial: alias (rename), backend / upstream_model (the model is disabled), key_ref, roles, confidential_ok, context_window, max_output, priority |
| `POST /kiko/v1/models/{name}/delete` | `{}` -> `{name, deleted}`; 409 `last_of_role` while it is the last ENABLED model of one of its roles (the message names them), unless `{"force": true}` |
| `GET /kiko/v1/key_status?ref=<key reference>` | `{key_ref, present, legacy}` (normalised reference; never a value or hint); 400 `bad_key_ref` |
| `GET /kiko/v1/accounts` | `{"accounts":[{vendor, active, aliases, backends:[{name, profile, status, enabled}]}]}` |
| `POST /kiko/v1/accounts/{vendor}/active` | `{"backend": "claude-personal", "source": "tray"?}`; 400 wrong vendor, 409 disabled; logged |

`GET /kiko/v1/models` keeps every field above and adds `alias`, `backend`, `upstream_model`, `full_id`,
`profile`, `confidential_ok`, `backend_status`, `key_legacy`, `own_key_ref` (the model's own key reference; null =
the backend's key, which `key_ref` then shows). `POST .../key_ref` accepts `/<profile>/NAME`. A model's own
`confidential_ok` may only lower its backend's value: `true` on a backend with `confidential_ok = 0` is refused (400
`not_confidential`) on create, update and move. The tray's Add / Edit model dialog uses `POST /kiko/v1/models`, the
partial `POST /kiko/v1/models/{name}` (only the changed fields), then `POST .../enabled` (pings first) or `.../ping`.

The tray's **Providers** window (`tray/common/kt_backend_form.c`, `kt_backend_ops.c`; Windows view `tray/win/win_providers.c`)
uses: `GET /kiko/v1/backends` (rows: key present / missing only, `status`, `status_ms`, `models`), `POST /kiko/v1/backends`
(manual fields, or `{"name", "from_catalogue": true}` for nvidia, gemini, groq, openai, openrouter, opencode, claude-comp,
claude-personal), the partial `POST /kiko/v1/backends/{name}` (changed fields only; a cleared box is sent as `null`),
`POST .../delete` (`{}`; on 409 `in_use` the tray asks and repeats with `{"models":"disable"}`; 409 `backend_running` = stop it
first), `POST .../test` (message "ok, N ms, M models listed") and `POST .../start|stop` (409 `not_managed`). Only a key
reference (`NAME`, `/<profile>/NAME`, `env:NAME`, ...) is ever sent; a key value is never typed, sent or shown.

## Tray behaviour that depends on the contract

| Situation | What the user sees |
|---|---|
| nothing listens on the port | red icon; dialogs: "kiko is not running" |
| `/health` ok, `/kiko/v1/*` answers 404/405 | green icon; dialogs: "Management API not available" |
| `401`/`403` | dialogs: "The management API refused the token" + where the token is read from |
| `5xx` with an error body | dialogs show `error.message` |
| reply is not JSON (e.g. a proxy page) | dialogs show "Management API error: HTTP <status>" |

Start/stop/restart are **not** part of the API: Windows runs the configured command, Linux uses
`systemctl --user start|stop|restart kiko-lite` (unit: `kiko-lite.service`, made by `kiko install` or `tools/install-service.sh`; the name can be changed with env `KIKO_UNIT`),
macOS uses `launchctl` for a user LaunchAgent.
