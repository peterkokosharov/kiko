<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-4-8, claude-opus-5-5 -->

# kiko_runtime_lib

The library a kiko is assembled from ("lib-kiko"), plus the in-process chat facade it started as. Standard
library only. It sits on `kiko_lite` (the gateway: routes, fronts, providers, DB, management API), which sits on
`kikolib` (small primitives, unchanged). Design: `docs/design/2026-11-28-kiko-runtime-lib.md`.

## Assemble a kiko

```python
from kiko_runtime_lib import Config, Server

cfg = Config.from_args()          # CLI > env > kiko.toml > defaults
srv = Server(cfg)
srv.serve_forever()               # blocks; SIGINT/SIGTERM or POST /kiko/v1/shutdown stops it cleanly
```

The whole program is `gateway/examples/assemble_kiko.py`. Embedded in another program (ai-rex):

```python
srv = Server(Config(home=install_dir / "kiko", port=4300, master_key=token)).start()
...                               # HTTP on srv.url, or in-process: srv.client().chat({...})
srv.stop()                        # drains, stops the workers and the backend; nothing left running
```

`python -m kiko_lite serve` is itself ten lines on this library (`Config.from_namespace(..., legacy=True)`).

## The home rule: where config and DB come from

One folder, the **home**, holds everything of one kiko:

```
<home>/kiko.toml   settings (optional)          <home>/api-token   management token (created, 0600)
<home>/kiko.db     models, billing, text log    <home>/masterkey   client key (optional, first line)
<home>/.env        API key values               <home>/gwtoken     Claude CLI gateway token (when used)
<home>/logs/       [logs] file, claude-cli-gateway.log
```

It is resolved as **explicit argument** (`Config(home=...)`, `--home`) **> env `KIKO_HOME` > `<hosting app
folder>/data`** (the app folder is `Config(app_dir=...)`, else the folder of the running main script - the
portable layout, as the live install keeps `apps\kiko\data`). The library **never** reads or writes `~/.kiko`,
`%APPDATA%` or another home location by itself: the old `KIKO_CONFIG_DIR` / `~/.kiko` / `KIKO_DB_PATH` rules apply
only with the explicit opt-in `Config(legacy=True)` (kiko-lite `serve` uses it, so its behaviour is unchanged), or
when a caller passes `home="~/.kiko"` on purpose. Delete the home and that kiko is gone. At start the server
writes one line to stderr: `kiko home: <home> (config ..., db ..., logs ...)`.

Two servers with different homes in one process share no files and no settings (each reads its own
`kiko.toml` and `.env`). Shared by design: the process environment and the OS keystore as **secret** sources
for API keys (pass `Config(secret=...)` to replace the lookup).

## Config

| Field | CLI | Env (from_env / from_args only) | File `kiko.toml` | Default |
|---|---|---|---|---|
| `home` | `--home` | `KIKO_HOME` | - | `<app_dir>/data` |
| `db_path` | `--db` | - | `[database] path` | `<home>/kiko.db` |
| `host` / `port` | `--host` / `--port` (0 = free port) | `KIKO_LISTEN_HOST` / `KIKO_LISTEN_PORT` | `[proxy] host` / `port`, `[kiko] base_port` | `127.0.0.1` / 4000 |
| `no_auth` | `--no-auth` | `KIKO_AUTH=none` | `[proxy] no_auth` | off (loopback only) |
| `master_key` | - | `MASTER_KEY` | `<home>/masterkey` | none: start refused unless `no_auth` |
| `api_token` | - | `KIKO_API_TOKEN` | `<home>/api-token` | created |
| `upstream_timeout` / `probe_timeout` | `--upstream-timeout` | - | `[proxy] ...` | 300 s / 20 s |
| `models`, `classes`, `providers` | - | - | - | none = DB mode; a table = routing from memory, no DB |
| `log_level`, `setup_logging` | `--log-level` | `KIKO_LOG_LEVEL` | `[logs] file` | INFO; handlers only for apps |
| `stop_endpoint` | `--no-stop-endpoint` | - | - | on |
| `claude_cli`, `claude_cli_port` | `--claude-cli`, `--claude-cli-port` | `KIKO_CLAUDE_CLI` | - | off, 4100 |
| `rss_limit_mb` | `--rss-limit-mb` | - | - | none (serve_forever: exit 75 over it) |

`Config(...)` reads **no** environment; `Config.from_env(env=None, **overrides)`, `Config.from_args(argv=None,
env=None)` and `Config.from_namespace(args)` add the env layer. `Config.resolve()` returns a `Resolved` (all paths
and values concrete; `where()` is the stderr line) or raises `ConfigError`.

## Server

* `Server(cfg)` - nothing happens yet. `start()` -> self (background thread), `serve_forever()` (this thread,
  signals, systemd notify), `stop(timeout=30)` (idempotent), `request_stop()` (from a handler / any thread),
  `wait(timeout)`, `with Server(cfg) as srv:`. A Server runs once; make a new one to restart.
* `health()` -> `{"status": "new|starting|running|stopping|stopped", "url", "host", "port", "pid", "uptime_s",
  "mode": "db|table", "home", "db_path", "backend"}` - never a key or token.
* `port`, `host`, `url`, `token` (management token), `app` (the `kikolib` App), `client()` (a `Gateway` over it).
* HTTP: the kiko-lite routes (`/v1/messages`, `/v1/chat/completions`, `/v1/responses`, Gemini, `/v1/models`,
  `/health`), DB mode also `/ui` and the tray API `/kiko/v1/*` (`docs/API-CONTRACT.md`), and
  `POST /kiko/v1/shutdown` (loopback, management token; JSON body `{}`) when `stop_endpoint` is on.
* `claude_cli=<claude_cli_gateway.py>`: started as a child process before the server
  (`-I <script> --port <claude_cli_port> --token-file <home>/gwtoken`), stopped with its process tree after it;
  its token is served to the key lookup as `CGW_TOKEN`. `BackendError` when it cannot start.

## In-process chat (no server)

* `Gateway.from_config(models=None, classes=None, *, providers=None, secret=None, env=None, master_key=None,
  auth=False, **build_kwargs) -> Gateway` - `models` maps a client model name (glob allowed) to
  `"provider/upstream-id"`; `classes` maps a class keyword the same way.
* `Gateway.chat(body, *, stream=None, headers=None)` - OpenAI `chat.completion` dict, or an iterator of
  `chat.completion.chunk` dicts; `GatewayError(status, body)` on an error status.
* `Gateway.app`, `Gateway.gateway`, `provider_table(overrides=None)`.

```python
from kiko_runtime_lib import Gateway
gw = Gateway.from_config(models={"gpt-4.1": "openai/gpt-4.1"})
print(gw.chat({"model": "gpt-4.1", "messages": [{"role": "user", "content": "hi"}]})["choices"][0]["message"])
```

## Tests

`gateway/tests/kiko/test_kiko_runtime_lib_server.py` (home rule, precedence, lifecycle, two homes, shutdown,
table mode, backend, the example) and `test_kiko_runtime_lib.py` (chat facade); run with
`python tools/run_tests.py`. Every server test checks that the user home, `~/.kiko` and the current folder stay
empty.
