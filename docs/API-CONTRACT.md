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
{"api_version":1,"version":"0.3.0","state":"ok","uptime_s":3601,"pid":4242,
 "db_path":"C:\\Users\\me\\.kiko\\kiko.db","models_enabled":5}
```

### GET /kiko/v1/models
```json
{"models":[{"name":"opus-4","class":"OPUS","roles":["OPUS","EYES","CODER"],"roles_text":"OPUS, EYES, CODER","enabled":true,"status":"ok","context_window":1000000,"max_output":64000},
           {"name":"haiku-3","class":"HAIKU","roles":["HAIKU"],"roles_text":"HAIKU","enabled":false,"status":"unknown","context_window":null,"max_output":null}]}
```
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
