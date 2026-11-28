<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko_runtime_lib as the assembly library ("lib-kiko") - design

Status: design, 2026-11-28. Owner decision of the same day: there is **no new `libkiko` package**. What the owner
calls lib-kiko is `gateway/kiko_runtime_lib`, grown from an in-process chat facade into the library a kiko is
assembled from in about ten lines. `kikolib` (the small API: keystore, HTTP, server primitives, SSE, websocket)
stays unchanged and is still vendored unmodified elsewhere. A C port (clean C, OpenWrt) comes later; this design
only keeps the names C-friendly (section 9).

## 1. Goal and target usage

```python
from kiko_runtime_lib import Config, Server

cfg = Config.from_args()          # or Config(data_dir=..., port=..., models=...)
srv = Server(cfg)
srv.serve_forever()               # blocking, signals; or srv.start() ... srv.stop() when embedded
```

Three consumers:

| Consumer | How | Needs |
|---|---|---|
| `python -m kiko_lite serve` | `cmd_serve` = ~10 lines on `Config.from_namespace` + `Server.serve_forever` | **no behaviour change** (flags, help, env, messages, exit codes, logs) |
| a self-assembled kiko (`gateway/examples/assemble_kiko.py`) | `Config.from_args()` + `Server.serve_forever()` | own data dir / port, clean stop from outside, optional Claude CLI gateway |
| ai-rex (later) | `Config(data_dir=<install>/data, port=..., ...)`, `Server.start()` / `stop()` inside its process | no process-wide side effects it did not ask for, its own data dir and port, clean shutdown, in-process chat |

## 2. What lives where

| Piece | Stays in / goes to | Why |
|---|---|---|
| app, routes, fronts, providers, resolver, DB, billing writer, health prober, status page (`ui.py`), management API (`management.py`) | `kiko_lite` (unchanged) | it is the gateway itself; already well tested |
| admin CLI (`import`, `add-model`, `doctor`, ...) | `kiko_lite.cli` (unchanged) | |
| the **serve wiring** (config resolution, master key lookup, `.env` watcher, secret chain, logging set-up, background workers, bind, drain, stop) | **moved** from `kiko_lite.cli.cmd_serve` into `kiko_runtime_lib.Server` | the one piece every assembled kiko repeats |
| `Config` (params from CLI / env / file / defaults) | `kiko_runtime_lib.config` | new |
| command API extra: `POST /kiko/v1/shutdown` | `kiko_runtime_lib.server` (opt-in) | a clean stop where signals are hard kills (Windows `taskkill /F`) |
| Claude CLI gateway as a child process | `kiko_runtime_lib.backend.BackendProcess` (optional) | today only `tools/win/kiko_chain.py` starts it |
| in-process chat facade (`Gateway.from_config`, `chat`) | `kiko_runtime_lib.gateway` (kept, unchanged API) | used by rex; `Server.client()` now returns one over the server's own app |
| `kikolib.*` | unchanged | vendored unmodified |

Dependency direction: `kiko_runtime_lib -> kiko_lite -> kikolib`. `kiko_lite.cli.cmd_serve` imports
`kiko_runtime_lib` inside the function (no import cycle at module load).

## 3. Config

A frozen-ish dataclass (plain fields, no magic). Precedence **CLI > env > file > defaults**, applied by the
constructors, never hidden in the fields:

* `Config(**fields)` - explicit values only, missing fields from the file (`<data_dir>/kiko.toml`) and the
  defaults. **No environment** is read: an embedder (ai-rex) must not pick up `KIKO_DB_PATH` of the user's
  main kiko by accident.
* `Config.from_env(env=None, **overrides)` - env layer, then the overrides (CLI layer).
* `Config.from_args(argv=None, env=None)` - its own `argparse` parser (the kiko-lite `serve` flags plus the
  assembly extras) + env + file + defaults.
* `Config.from_namespace(args, env=None, **fixed)` - for an existing parser (kiko-lite's `serve`); same rules.

| Field | CLI | Env | File (`kiko.toml`) | Default |
|---|---|---|---|---|
| `data_dir` | `--data-dir` | `KIKO_CONFIG_DIR` | - | `~/.kiko` |
| `db_path` | `--db` | `KIKO_DB_PATH` | `[database] path` (relative to data dir) | `<data_dir>/kiko.db` |
| `host` | `--host` | `KIKO_LISTEN_HOST` | `[proxy] host` | `127.0.0.1` |
| `port` | `--port` | `KIKO_LISTEN_PORT` | `[proxy] port`, else `[kiko] base_port` | 4000 |
| `no_auth` | `--no-auth` | `KIKO_AUTH=none` | `[proxy] no_auth` | false (any layer may switch home mode **on**, as today) |
| `master_key` | - (never on a command line) | `MASTER_KEY`, then OS keystore | - | none: refused unless `no_auth` |
| `upstream_timeout` | `--upstream-timeout` | - | `[proxy] upstream_timeout` | 300 s |
| `probe_timeout` | - | - | `[proxy] probe_timeout` | 20 s |
| `rss_limit_mb` | `--rss-limit-mb` | - | - | none |
| `models`, `classes` | - | - | - | none (= DB mode, see below) |
| `log_level`, `setup_logging` | `--log-level` | `KIKO_LOG_LEVEL` | `[logs] file` for the file | INFO; logging set up by `from_args` / kiko-lite, not by `Config()` |
| `stop_endpoint` | `--no-stop-endpoint` | - | - | true (kiko-lite serve passes false) |
| `claude_cli`, `claude_cli_port`, `claude_cli_token_file` | `--claude-cli PATH`, `--claude-cli-port` | `KIKO_CLAUDE_CLI` | - | off; 4100; `<data_dir>/gwtoken` |
| `name`, `banner` | - | - | - | `"kiko"`, banner printed by `from_args` / kiko-lite |

`KIKO_LISTEN_HOST` / `KIKO_LISTEN_PORT` are new names on purpose: `KIKO_PORT` already means "the port the
tray talks to" (and is set in tray environments that also start kiko_chain, where kiko-lite sits behind the
chain gateway). New names that nobody sets today cannot change the behaviour of `kiko-lite serve`.

Validation happens in `Config.resolve()` (called by `Server`): non-loopback host with home mode is refused
(`kikolib.config.check_no_auth`), a bad timeout is refused, a missing master key is refused - all as
`ConfigError` with the exact kiko-lite message; `kiko-lite serve` prints it as `kiko: <message>` and exits 2,
as today. The master key check runs before the DB is created (as today).

**Models / classes table.** With `models` (glob -> `"provider/upstream-id"`) and optional `classes`, the server
routes from the in-memory table (`kiko_lite.app.SimpleResolver`, the same one `Gateway.from_config` uses): no
DB, no billing, no status page, no tray management routes (they read the DB). Without `models` the server is
the normal DB-backed kiko-lite (`resolver.build_db_app`). ai-rex will normally use DB mode with its own data dir
(seeded once, like `kiko_chain.py --init` does).

## 4. Data dir layout

Unchanged from kiko-lite; the data dir is what `KIKO_CONFIG_DIR` names today:

```
<data_dir>/kiko.toml        settings (optional)
<data_dir>/kiko.db          models, aliases, classes, billing, text log
<data_dir>/.env             API key values (names live in the DB)
<data_dir>/api-token        management token (0600; env KIKO_API_TOKEN wins)
<data_dir>/logs/            [logs] file target; claude-cli-gateway.log of the optional backend
<data_dir>/gwtoken          token of the optional Claude CLI gateway (created when missing)
```

**One data dir per process (v1 limit).** Several `kiko_lite` modules read `kiko.toml` / `.env` through
`kikolib.config` without a path argument, i.e. from `KIKO_CONFIG_DIR` of the process. So `Server.start()` with a
data dir different from the process value sets `KIKO_CONFIG_DIR` while it runs (and restores it after the last
server stops); a second server with a *different* data dir in the same process is refused with `ConfigError`.
Several servers with the **same** data dir on different ports (and, if wanted, different `db_path`) are fine.
`kiko-lite serve` never touches the environment (its data dir is the process value). Lifting the limit means
passing the config dir through `keys.py`, `management.py`, `resolver.py` (about eight call sites); not needed
for ai-rex, which runs one embedded kiko per process.

## 5. Server lifecycle

```
Server(cfg)            no side effects (no socket, no file, no thread)
srv.start()            resolve config -> start backend (if any) -> open DB -> build app -> bind -> threads; returns self
srv.serve_forever()    same build, then kikolib.server.serve(): blocks, SIGINT/SIGTERM, sd_notify, RSS limit,
                       drain; returns after a stop (signal, shutdown endpoint, srv.request_stop() from a thread)
srv.stop(timeout=30)   stop accepting, drain in-flight requests, close socket, stop prober / pruner, flush the
                       billing writer (5 s), stop the backend process, release the data dir claim. Idempotent.
srv.wait(timeout)      until stopped (used after a remote shutdown)
srv.health() -> dict   {"status": "starting|running|stopping|stopped", "url", "host", "port", "pid", "uptime_s",
                        "mode": "db|table", "db_path", "backend": {...} | None}
srv.url / host / port  after start
srv.app                the kikolib App (routes can be added before start)
srv.client()           kiko_runtime_lib.Gateway over srv.app: in-process chat, no HTTP
```

`serve_forever` uses `kikolib.server.serve` (looked up at call time, so the existing kiko-lite tests that
replace it keep working) - signals and systemd integration stay exactly as today. `start()` uses
`kikolib.server.Server` in a thread (embedding: no signal handlers, no `sd_notify`, no `SystemExit`).
Both paths share one build function, so the routes and background workers are the same.

Background workers (as `cmd_serve` today): billing writer `kiko-log-writer`, health prober `kiko-health`,
log pruner `kiko-prune`, accept loop `kikolib-server`. After `stop()` none of them is alive (tested).
Idle keep-alive connections of clients are closed by the client or the idle timeout (kikolib behaviour).

## 6. Command API

* Everything kiko-lite serves today: proxy routes, `GET /health`, status page `/ui`, tray management API
  `/kiko/v1/*` (loopback + management token, `docs/API-CONTRACT.md`) - unchanged.
* `POST /kiko/v1/shutdown` (new, only when `stop_endpoint` is on; kiko-lite serve keeps it off): same guard as
  the management API (loopback peer and Host, `Authorization: Bearer <token>` or `x-api-key`). Answers
  `{"stopping": true}` and then stops the server from a separate thread (drain includes nothing but this
  request, which has finished). In table mode the token is the same `api-token` file.
* Start / restart stay outside the API (as the contract says).

## 7. Logging

`Config.setup_logging` true (from_args, kiko-lite serve): `kikolib.logs.setup_logging(level)` - stderr plus the
`[logs] file` of `kiko.toml`, as today. False (default for `Config()`): the library only creates loggers
(`kiko_runtime_lib`, plus kiko_lite's own); the embedder owns the handlers. No log line ever carries a key value.
`Config.log_name` lets kiko-lite keep its logger name `kiko_lite.cli` for the messages that moved.

## 8. Optional Claude CLI gateway backend

The Claude CLI gateway (`claude_cli_gateway.py`, owned by rex, installed into the portable kiko by
`tools/win/install.py`) is started as a child process when `claude_cli` names the script:
`<python> -I <script> --port <claude_cli_port> --token-file <token file>` (the same command `kiko_chain.py`
uses), output to `<data_dir>/logs/claude-cli-gateway.log`. `start()` waits until the port answers (60 s) or the
child exits (error, server not started). `stop()` stops it after the HTTP server: Windows `taskkill /T /F` (the
gateway runs `claude` children), POSIX SIGTERM to its process group, then kill after 10 s. The token value is
served to the gateway's secret lookup under the key name `CGW_TOKEN` (what `kiko_chain.py` puts in the env), so
the DB rows `cgw/<alias>` work without an env variable. Seeding those rows stays the job of an init step
(`kiko_chain.py --init` today). The script is never edited by this library.

## 9. Names and the later C port

Python names map 1:1 to the C names this design reserves, in the style of `embedded/docs/LIBKIKO-REQUIREMENTS.md`
(`kiko_<module>_<name>`, opaque handles, config struct):

| Python | C (later) |
|---|---|
| `Config` / `Config.from_args` / `Config.resolve` | `kiko_config` / `kiko_config_from_args` / `kiko_config_resolve` |
| `Server(cfg)` | `kiko_server_new(const kiko_config *)` |
| `start` / `serve_forever` / `stop` / `wait` | `kiko_server_start` / `kiko_server_run` / `kiko_server_stop` / `kiko_server_wait` |
| `health()` (dict) | `kiko_server_health` (JSON text, caller frees) |
| `client()` -> `Gateway`, `Gateway.chat` | `kiko_gateway`, `kiko_chat` (already in the C requirements) |
| `BackendProcess` | `kiko_backend` |
| `ConfigError` | `kiko_error` kind `config` |

No Python-only shapes in the public surface: plain fields, dict/JSON results, no context-manager-only API
(`with Server(cfg):` is a convenience on top of `start` / `stop`).

## 10. kiko-lite `serve` on the library

```python
def cmd_serve(args):
    from kiko_runtime_lib import Config, ConfigError, Server
    try:
        cfg = Config.from_namespace(args, name="kiko-lite", log_name="kiko_lite.cli",
                                    stop_endpoint=False, setup_logging=True, banner=True)
        Server(cfg).serve_forever()
    except ConfigError as e:
        return _err(str(e))
    return 0
```

The parser of `serve` stays in `kiko_lite.cli` (its help shows the values resolved from `kiko.toml`; tests check
it). Tests that replace `kikolib.server.serve` see the same call `serve(app, host, port, rss_limit_mb=...)`.

## 11. ai-rex embedding (later)

```python
cfg = Config(data_dir=install / "data", port=4300, master_key=token, claude_cli=install / "gateway/claude_cli_gateway.py")
srv = Server(cfg).start()      # rex's own process, own folder, own port
...                            # rex talks HTTP to srv.url, or in-process: srv.client().chat(...)
srv.stop()
```

Left for that step: rex's own seeding of the DB (models, providers) - either a `kiko_runtime_lib` helper that
wraps the `add-provider` / `add-model` logic of `kiko_lite.cli`, or rex ships a prepared `kiko.db`; packaging
`kiko_runtime_lib` + `kiko_lite` + `kikolib` inside rex's install folder (kikolib vendored unmodified); a decision
whether rex wants the status page and management API on its embedded port.

## 12. Packaging

`kiko_runtime_lib` becomes a runtime dependency of `kiko-lite serve`, so every place that ships `kiko_lite` ships
it too: `gateway/tools/kiko_lite_bundle.py` (`PACKAGES`; the Windows portable installer uses this bundle) and
`packaging/build-deb.sh`.

## 13. Tests (written first)

`gateway/tests/kiko/test_kiko_runtime_lib_server.py`: config precedence (defaults < file < env < CLI, `Config()`
ignores env), server start/stop on port 0, `/health` and `Server.health()`, a management call with the token
(401 without), shutdown endpoint, clean shutdown (no worker thread left, port closed), two servers in one
process on different ports, a second data dir refused, table mode chat in-process, the backend process started
and stopped (a fake gateway script, no Claude). Existing: `test_kiko_runtime_lib.py`, the kiko-lite CLI and
config tests stay green unchanged.

## Self-review (once)

* *Does moving the wiring change `serve`?* The same calls in the same order: no-auth check, master key, DB,
  `.env` watcher, logging, cap note, timeouts, app, ui, management, banner, workers, `kikolib.server.serve`,
  cleanup. One deliberate difference: a bad `--upstream-timeout` is now refused before the DB file is created
  (was after) - no visible effect but one empty DB file less.
* *Env leakage into embedders:* `Config()` reads no env; the only process-global left is the secret lookup
  (`MASTER_KEY` / API keys from env, keystore) - that is the secret source by design - and the data dir claim
  (section 4), which is explicit and refused when it would conflict.
* *Is table mode worth it?* It is what `Gateway.from_config` already does and what the owner's `Config(models=...)`
  example asks for; the cost is one branch in the build function.
* *Risk:* the import cycle `kiko_lite.cli -> kiko_runtime_lib -> kiko_lite` is avoided with a function-level
  import; the bundle test guards packaging.
