<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5 -->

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

Shortest form (blocks until Ctrl+C; `ConfigError` becomes a one-line exit message):

```python
from kiko_runtime_lib import run
run(home="./kiko-home", port=4000, no_auth=True)
```

Published on PyPI as `kiko-lite` (`pip install kiko-lite`, version = `kiko_runtime_lib.__version__`): see
`gateway/kiko-lite-dist/README-PYPI.md` and `docs/PUBLISHING-KIKO-LITE.md`. Only the names in `__all__` are public;
`kiko_lite` is internal.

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
writes one line to stderr: `kiko home: <home> (config ..., db ..., logs ...)`. All paths (home, db, Claude CLI
script, token file) are made absolute when resolved. The default `<app>/data` is refused (`ConfigError`) when the
main script lives inside a Python installation (site-packages, stdlib, Scripts/bin - e.g. `python -m pytest`):
pass `home=` / `--home` or set `KIKO_HOME` then.

Two servers with different homes in one process share no files and no settings: each reads its own
`kiko.toml`, `.env` and DB, has its own management token and its own env layer (`Config(env=...)` /
`from_env`, also for the DB resolver's `ANTHROPIC_DEFAULT_*_MODEL` and for `KIKO_ALLOWED_HOSTS`). Still
process-global:

* the **OS keystore** and the **process environment** as secret sources for API keys (env -> OS keystore ->
  `<home>/.env`), unless you pass `Config(secret=...)`;
* with `setup_logging=True` the **root logger** handlers (stderr, `[logs] file`): counted per file and removed by
  the last Server that uses them;
* module-level "warned once" sets in `kiko_lite` (a warning shown for one server is not repeated for another);
* the **signal handlers** while `serve_forever` runs (restored when it returns).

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
| (extra Host names) | - | `KIKO_ALLOWED_HOSTS` | - | none (non-loopback bind only) |

`Config(...)` reads **no** environment; `Config.from_env(env=None, **overrides)`, `Config.from_args(argv=None,
env=None)` and `Config.from_namespace(args)` add the env layer. `Config.resolve()` returns a `Resolved` (all paths
absolute and values concrete; `where()` is the stderr line) or raises `ConfigError` (also for a port outside
0-65535 from any source). `--db ""` means "not given".

`Config(legacy=True)` (kiko-lite `serve`) reads only what the old `serve` read: `KIKO_CONFIG_DIR`, `KIKO_DB_PATH`,
`MASTER_KEY` (env, then the OS keystore), `KIKO_AUTH`, `KIKO_API_TOKEN`, `KIKO_ALLOWED_HOSTS`. `KIKO_HOME`,
`KIKO_LISTEN_HOST` / `PORT`, `KIKO_LOG_LEVEL` and `KIKO_CLAUDE_CLI` are ignored there. Without `env=` a legacy
Config reads the process environment (so its config dir is the one the rest of kiko_lite uses).

## Server

* `Server(cfg)` - nothing happens yet. `start()` -> self (background thread), `serve_forever()` (this thread,
  signals, systemd notify), `stop(timeout=30)` (idempotent), `request_stop()` (from a handler / any thread),
  `wait(timeout)`, `with Server(cfg) as srv:`. A Server runs once; make a new one to restart.
* A `stop()` (or the shutdown endpoint, or SIGINT/SIGTERM in `serve_forever`) that comes while the server is still
  starting is not lost: the starting thread tears everything down; `start()` then raises `ServerStopped`,
  `serve_forever()` returns. `stop()` waits for that (at most `timeout`). A second signal during the build
  aborts it at once (still with the teardown).
* `stop()` also removes the log handlers this Server added and leaves no file open in the home (it can be
  deleted right after `stop()` returns, also on Windows).
* `health()` -> `{"status": "new|starting|running|stopping|stopped", "url", "host", "port", "pid", "uptime_s",
  "mode": "db|table", "home", "db_path", "backend"}` - never a key or token.
* `port`, `host`, `url`, `token` (management token), `app` (the `kikolib` App), `client()` (a `Gateway` over it).
* HTTP: the kiko-lite routes (`/v1/messages`, `/v1/chat/completions`, `/v1/responses`, Gemini, `/v1/models`,
  `/health`), DB mode also `/ui` and the tray API `/kiko/v1/*` (`docs/API-CONTRACT.md`), and
  `POST /kiko/v1/shutdown` (loopback, management token; JSON body `{}`) when `stop_endpoint` is on.
* `claude_cli=<claude_cli_gateway.py>`: started as a child process before the server
  (`-I <script> --port <claude_cli_port> --token-file <home>/gwtoken`, absolute paths, cwd = the home), stopped
  with its process tree after it - also when the gateway itself already crashed (POSIX: its process group).
  Its env is this process's env minus kiko's secrets (`MASTER_KEY`, every `*_API_KEY` incl. `ANTHROPIC_API_KEY`,
  `KIKO_*` tokens / keys, `CGW_TOKEN`); PATH, HOME / USERPROFILE, APPDATA, TEMP and `CLAUDE_*` stay. Its token is
  served to the key lookup as `CGW_TOKEN`, ahead of `Config(secret=...)` too. `BackendError` when it cannot start
  (also when the interpreter cannot be run or the token file cannot be written).
* Limits: on Windows the children of a gateway that already died cannot be found by `taskkill /T` (Windows keeps
  no tree of a dead parent); the backend is not tied to the kiko process (no job object), so a kiko killed with
  `taskkill /F` / SIGKILL leaves it running - stop kiko with the shutdown endpoint or SIGTERM/Ctrl+C.
* Token files (`api-token`, `gwtoken`) are created with O_EXCL and 0600 (an existing one is made 0600 on POSIX);
  when the home is read-only the management token lives in memory for that run (with a warning).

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
table mode, backend, the example), `test_kiko_runtime_lib_audit.py` (the 2026-11-28 audit findings: stop while
starting, log handlers, relative paths, env isolation, signals, ports, legacy env, token files, child env) and
`test_kiko_runtime_lib.py` (chat facade); run with
`python tools/run_tests.py`. Every server test checks that the user home, `~/.kiko` and the current folder stay
empty.
