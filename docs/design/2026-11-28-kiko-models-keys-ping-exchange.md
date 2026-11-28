<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko model lists: key references, ping, exchange, doctor - design

Status: design + implementation, 2026-11-28. Server side only (kiko-lite gateway); the tray panels and the web
page use it in later jobs (section 8).

Purpose: colleagues get model lists at work. kiko must manage such a list well: say for every model where its key
lives and whether it is there, whether the model answered lately, move lists in and out (kiko XML, kiko YAML, a
LiteLLM proxy `config.yaml` a colleague can run as is) and check the whole list in one report.

Rules that do not change: production code is Python stdlib only; a key VALUE is never returned, logged, exported
or written into the database; every `/kiko/v1/*` route is loopback + management token (docs/API-CONTRACT.md).

## 1. Schema v11 (`gateway/kiko_lite/db.py`)

New nullable columns on `models` (kiko-full keeps working, it never reads them):

| column | type | meaning |
|---|---|---|
| `key_ref` | TEXT | where the key lives (section 2); NULL = not set, the key NAME in `api_key_env` is used as before |
| `last_ping_at` | TEXT | UTC ISO time of the last ping through the management API / doctor |
| `last_ping_ok` | INTEGER | 1 / 0 |
| `last_ping_ms` | INTEGER | round trip of the ping in milliseconds |
| `last_ping_error` | TEXT | short reason when not ok (at most 200 characters, redacted), NULL when ok |

Migration: automatic on the first writable open (`Database(path)`), inside the existing `PRAGMA user_version`
scheme, no data loss (columns are only added). Existing rows get `key_ref = api_key_env` when that is a valid key
NAME - exactly today's resolution, written down, no keystore call during the migration (a locked wallet must not
block opening the DB). Rows with a broken name (a legacy value, see `fix-key`) keep NULL and the doctor reports
them. Tested from a real v10 file (built by the v10 code path, then `user_version=10` and the new columns dropped).

## 2. Key reference

Text form: `[SOURCE:]NAME`, NAME a key name as everywhere in kiko (`[A-Za-z_][A-Za-z0-9_]{0,63}`, never
value-shaped: `resolver.key_name_problem`).

| form | where kiko looks | used for |
|---|---|---|
| `NAME` | env, then the OS keystore, then the kiko `.env` (today's order) | default, migrated rows |
| `env:NAME` | process environment and the kiko `.env` | CI, containers, LiteLLM style |
| `keystore:NAME` | the OS keystore only (Windows Credential Manager target `KIKO/KIKO_IDENTITY/NAME`, macOS keychain service `KIKO` account `NAME`, libsecret / kwallet / dcop as in `kikolib.keystore`) | desktops |
| `dotenv:NAME` | the kiko `.env` file only | portable installs |

The gateway keeps resolving the key by NAME in its usual order (no change to the request path). The SOURCE says
where the owner expects the key; `key_present` honours it and the doctor reports `key_not_in_source` when the
key is only found elsewhere. Setting a key_ref also sets `api_key_env` to its NAME (so the gateway uses it).
A key_ref whose NAME differs from `api_key_env` (another writer changed the name) is stale: the effective ref is
then the bare `api_key_env`, the doctor says `key_ref_stale`.

`key_hint`: the last 4 characters of the value, only when the value has at least 16 characters, else null. It
lets a person tell two keys apart; it is computed in memory per request and never stored or logged.

## 3. Management API additions (all loopback + token; contract in docs/API-CONTRACT.md)

* `GET /kiko/v1/models` - each model gains `key_ref`, `key_present`, `key_hint`, `last_ping_at`, `last_ping_ok`,
  `last_ping_ms`, `last_ping_error`. One keystore lookup per distinct ref per request.
* `POST /kiko/v1/models/{name}/ping` - one minimal request through the gateway's own `probe` (the path the
  `enabled` endpoint uses: no routing, works for a disabled model, at most 40 s, billed with route `probe`).
  The result is stored and returned: `{"name","ok","ms","error","at"}`. A paid model is not pinged while the
  monthly cap refuses traffic (`409 cap_reached`, nothing stored). The `enabled` endpoint stores its ping too.
* `POST /kiko/v1/models/{name}/key_ref` `{"key_ref":"keystore:ANTHROPIC_API_KEY"}` - validated (400 on a bad
  form or a value-shaped name); returns the new key_ref and key_present.
* `GET /kiko/v1/export?format=xml|yaml|litellm` - the file (section 4).
* `POST /kiko/v1/import?format=xml|yaml|litellm&dry_run=1|0[&allow_retarget=1][&prune=1]` - body = the file;
  `dry_run` defaults to 1. Reply: `{"dry_run","added","changed","unchanged","removed","losses","errors",
  "applied","backup"}`. With errors nothing is written (`400`, same body).
* `GET /kiko/v1/doctor[?ping=1]` - the report (section 5).

## 4. Exchange (`gateway/kiko_lite/exchange.py`)

One intermediate: the checked `catalog_xml.Entry` (alias, model id, key NAME, key_ref, roles, prices, limits,
priority, thinking, timeout, toolshim, display name, enabled). Every reader produces entries, every writer reads
database rows, so the validation rules are written once (`catalog_xml._parse_model`).

### 4.1 kiko XML
Existing format version 1 (docs/schema/kiko-models.xsd) plus two optional elements:
`<key_ref>` (written only when it differs from the bare `<key>`, so old exports stay byte-identical) and
`<last_ping at="..." ok="true|false" ms="...">error text</last_ping>` (informational, never imported, like
`status`). Old files stay importable (both elements are optional).

### 4.2 kiko YAML
Same content as the XML, for people who prefer YAML. Our own writer (block style, every string that could read as
something else is double-quoted, floats always with a dot so YAML 1.1 readers keep them numbers). The reader is
`kikolib.yaml_lite` (the subset we write and a bit more); anchors, tags, block scalars, several documents and
the like stop with `line N: ...`. Unknown keys stop with their line number too. Shape:

```yaml
kiko_models:
  version: 1
  models:
    - id: nemotron-ultra
      model: nvidia/nvidia/nemotron-3-ultra-550b-a55b
      key: NVIDIA_API_KEY
      key_ref: "keystore:NVIDIA_API_KEY"
      enabled: true
      roles:
        - OPUS
      context: 1000000
      max_output: 65536
      price: free
      priority: 50
```

### 4.3 LiteLLM proxy config (ready to run)
Use case: export the kiko DB, hand a colleague `config.yaml`, the colleague runs `litellm --config config.yaml`.
Checked against the LiteLLM docs on 2026-11-28 (docs.litellm.ai: proxy/configs, proxy/timeout,
proxy/custom_pricing, providers/nvidia_nim, providers/dashscope; the pages carry no date, footer "(c) 2026").

Written:

* a header comment: what it is, when it was made, the environment variables the colleague must set (one per key
  NAME, plus `LITELLM_MASTER_KEY`), the models left out and why. No value ever.
* `model_list`: one entry per ENABLED, mappable kiko model:
  `model_name` = kiko alias; `litellm_params.model` = LiteLLM prefix + upstream id; `api_base` where LiteLLM
  needs it; `api_key: os.environ/NAME`; `timeout` = the model's own timeout when set;
  `model_info`: `max_input_tokens`, `max_output_tokens`, `input_cost_per_token`, `output_cost_per_token`,
  `cache_read_input_token_cost` (USD per token = kiko price per 1M / 1e6), plus `kiko_roles`, `kiko_priority`,
  `kiko_display_name`, `kiko_key_ref` (LiteLLM ignores keys it does not know in model_info; they make the way
  back lossless for these fields).
* one entry per kiko CLASS that has enabled models, `model_name` = the class keyword (`opus`, `sonnet`, ...):
  the params of the best model of that class (kiko's rank: status ok first, then priority) and
  `model_info.kiko_class`; `litellm_settings.fallbacks` lists the other models of the class in rank order. So a
  client that asks LiteLLM for `opus` gets what kiko would give. A keyword that is also an alias is skipped.
* `litellm_settings`: `drop_params: true`, `num_retries: 2`, `request_timeout` = kiko `[proxy] upstream_timeout`.
* `router_settings`: `routing_strategy: simple-shuffle`, `num_retries: 2`, `timeout` = the same, `allowed_fails: 3`.
* `general_settings.master_key: os.environ/LITELLM_MASTER_KEY` (placeholder; the colleague sets it).

Provider mapping (kiko -> LiteLLM):

| kiko | LiteLLM `model` | api_base |
|---|---|---|
| `gemini/X` | `gemini/X` | - |
| `nvidia/X` | `nvidia_nim/X` | `https://integrate.api.nvidia.com/v1` (written, explicit) |
| `openai/X`, bare `gpt-*` | `openai/X` | the row's own api_base when set |
| `groq/X` | `groq/X` | - |
| `dashscope/X` | `dashscope/X` | the kiko base (international) or the row's |
| `mistral/X` | `mistral/X` | - |
| a custom provider / any row with its own api_base | `openai/<id>` (OpenAI compatible) | the row's api_base |

Reverse (LiteLLM -> kiko): `nvidia_nim/` -> `nvidia/`; `openai/` with the NVIDIA, Groq, DashScope or Mistral
host -> that provider; `openai/` with another base -> `openai/X` + api_base; `gemini/`, `groq/`, `dashscope/`,
`mistral/` as they are. Any other prefix (`anthropic/`, `azure/`, `bedrock/`, ...) is skipped and listed as a
loss. `api_key` must be `os.environ/NAME`; a literal value refuses the whole file (the value is never echoed).
Without `kiko_roles` the primary class is found like kiko finds it (first class keyword in the model_name),
else SONNET. Several entries with the same `model_name` (a LiteLLM load-balancing group) become `name`,
`name-2`, ... with a loss note. Entries carrying `model_info.kiko_class` are kiko's own class groups and are
skipped on import.

What is lost:

| kiko -> LiteLLM | LiteLLM -> kiko |
|---|---|
| disabled models (not written; listed in the header) | `rpm`, `tpm`, `max_retries`, `stream_timeout`, `temperature` and every other litellm_param but model, api_base, api_key, timeout |
| `thinking`, `toolshim` | `litellm_settings`, `router_settings`, `general_settings`, `environment_variables` (ignored; values never read out) |
| rows kiko cannot map (unknown provider) | unsupported providers (listed) |
| health status, last ping | duplicate model_name groups are split |
| key SOURCE (LiteLLM reads env only; kept in `kiko_key_ref`) | without kiko's model_info: roles beyond the detected primary, priority, display name |

### 4.4 Import = diff, then apply
`plan` compares the entries with the database by alias: `added`, `changed` (with the changed fields),
`unchanged`, `removed` (in the DB, not in the file). Dry run is the default over HTTP. Apply: one transaction
after a timestamped backup; new models are added DISABLED (enable through `/enabled`, which pings first);
an existing model whose model id, key or api_base would change is refused unless `allow_retarget=1` (then it is
changed and disabled) - the rule of `import-models --xml`; `removed` models are deleted only with `prune=1`.
The CLI `import-models --xml` keeps its own behaviour (ping-gated enable) and gains `key_ref`.

## 5. Doctor (`gateway/kiko_lite/doctor.py`, `GET /kiko/v1/doctor`, `kiko-lite doctor --json [--ping]`)

```json
{"generated_at":"...","schema_version":11,"live_ping":false,
 "summary":{"models":5,"enabled":4,"keys_missing":1,"errors":1,"warnings":2},
 "models":[{"name":"fast","enabled":true,"provider":"gemini/...","key_ref":"GEMINI_API_KEY","key_present":true,
            "key_source":"env","last_ping":{"at":"...","ok":true,"ms":412,"error":null},"live_ping":null,
            "problems":[]}],
 "problems":[{"model":"slow","code":"key_missing","severity":"error","message":"..."}]}
```

Codes: `duplicate_name` (aliases equal ignoring case), `unknown_provider` (cannot be mapped), `missing_key_ref`,
`bad_key_ref`, `key_ref_stale`, `key_missing`, `key_not_in_source`, `keystore_no_answer`, `ping_failed` (last or
live ping), `never_pinged` (info), `no_price` (info). Severity `error` | `warning` | `info`. `ping=1` pings every
mappable model whose key is present, 4 at a time (bounded thread pool), through the same probe; results are
stored; paid models are skipped while the monthly cap refuses traffic. The old text `doctor` stays as it is.

## 6. Safety

* Values are read only in `keys.key_status` (presence + hint) and never leave it except as the 4-character
  hint; responses, logs, exports and error texts are tested for the value.
* Import refuses a file that contains value-shaped text anywhere (existing XML rule, applied to YAML/LiteLLM too).
* Ping errors are redacted (`management._redact`) and cut to 200 characters before they are stored.

## 7. Tests (`gateway/tests/kiko/test_kiko_models_keys_ping_exchange.py`)

Migration v10 -> v11; API auth on every new route; no key value in any response or log line; ping store and
update; key_ref validation; exchange round trips (xml -> yaml -> xml, kiko -> litellm -> kiko with the documented
losses); YAML reader error lines; ready-to-run LiteLLM export (parses with our reader, has the settings, no
secret); doctor report; dry-run import writes nothing.

## 8. What the UI jobs need

* Models panel: columns key (key_ref + a dot for key_present, hint `...WXYZ`), last ping (time, ms, ok/error);
  buttons "Ping" (`POST .../ping`, up to 40 s) and "Key..." (`POST .../key_ref`, a source choice + name; the
  value itself is stored with the existing key tools, never over this API).
* Exchange dialog: export (choose format, save the file), import (choose file + format -> show the dry-run diff
  with losses -> confirm -> `dry_run=0`; options "re-point existing models", "delete models not in the file").
* Wizard / health page: `GET /kiko/v1/doctor`, then `?ping=1` on request; show problems by severity.
