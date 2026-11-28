<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko_runtime_lib as the assembly library ("lib-kiko") - design

Status: design, 2026-11-28 (home rule added the same day). Owner decision of the same day: there is **no new `libkiko` package**. What the owner
calls lib-kiko is `gateway/kiko_runtime_lib`, grown from an in-process chat facade into the library a kiko is
assembled from in about ten lines. `kikolib` (the small API: keystore, HTTP, server primitives, SSE, websocket)
stays unchanged and is still vendored unmodified elsewhere. A C port (clean C, OpenWrt) comes later; this design
only keeps the names C-friendly (section 9).

## 1. Goal and target usage

```python
from kiko_runtime_lib import Config, Server

cfg = Config.from_args()          # or Config(home=..., port=..., models=...)
srv = Server(cfg)
srv.serve_forever()               # blocking, signals; or srv.start() ... srv.stop() when embedded
```

Three consumers:

| Consumer | How | Needs |
|---|---|---|
| `python -m kiko_lite serve` | `cmd_serve` = ~10 lines on `Config.from_namespace` + `Server.serve_forever` | **no behaviour change** (flags, help, env, messages, exit codes, logs) |
| a self-assembled kiko (`gateway/examples/assemble_kiko.py`) | `Config.from_args()` + `Server.serve_forever()` | own home / port, clean stop from outside, optional Claude CLI gateway |
| ai-rex (later) | `Config(home=<install>/kiko, port=..., ...)`, `Server.start()` / `stop()` inside its process | no process-wide side effects it did not ask for, its own home and port, clean shutdown, in-process chat |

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

* `Config(**fields)` - explicit values only, missing fields from the file (`<home>/kiko.toml`) and the
  defaults. **No environment** is read: an embedder (ai-rex) must not pick up variables of the user's main kiko.
* `Config.from_env(env=None, **overrides)` - env layer, then the overrides (CLI layer).
* `Config.from_args(argv=None, env=None)` - its own `argparse` parser (the kiko-lite `serve` flags plus the
  assembly extras) + env + file + defaults.
* `Config.from_namespace(args, env=None, **fixed)` - for an existing parser (kiko-lite's `serve`); same rules.

| Field | CLI | Env | File (`kiko.toml`) | Default |
|---|---|---|---|---|
| `home` | `--home` | `KIKO_HOME` | - | `<app_dir>/data` (section 4) |
| `db_path` | `--db` | - | `[database] path` (relative to the home) | `<home>/kiko.db` |
| `host` | `--host` | `KIKO_LISTEN_HOST` | `[proxy] host` | `127.0.0.1` |
| `port` | `--port` | `KIKO_LISTEN_PORT` | `[proxy] port`, else `[kiko] base_port` | 4000 |
| `no_auth` | `--no-auth` | `KIKO_AUTH=none` | `[proxy] no_auth` | false (any layer may switch home mode **on**, as today) |
| `master_key` | - (never on a command line) | `MASTER_KEY` | `<home>/masterkey` (first line) | none: refused unless `no_auth` |
| `api_token` | - | `KIKO_API_TOKEN` | `<home>/api-token` | created (0600) |
| `upstream_timeout` | `--upstream-timeout` | - | `[proxy] upstream_timeout` | 300 s |
| `probe_timeout` | - | - | `[proxy] probe_timeout` | 20 s |
| `rss_limit_mb` | `--rss-limit-mb` | - | - | none |
| `models`, `classes`, `providers` | - | - | - | none (= DB mode, see below) |
| `log_level`, `setup_logging` | `--log-level` | `KIKO_LOG_LEVEL` | `[logs] file` for the file | INFO; handlers set up by `from_args` / kiko-lite, not by `Config()` |
| `stop_endpoint` | `--no-stop-endpoint` | - | - | true (kiko-lite serve passes false) |
| `claude_cli`, `claude_cli_port`, `claude_cli_token_file` | `--claude-cli PATH`, `--claude-cli-port` | `KIKO_CLAUDE_CLI` | - | off; 4100; `<home>/gwtoken` |
| `name`, `banner` | - | - | - | `"kiko"`, banner printed by `from_args` / kiko-lite |
| `legacy` | - | - | - | false; true = the kiko-lite rules (section 4) |

`KIKO_LISTEN_HOST` / `KIKO_LISTEN_PORT` are new names on purpose: `KIKO_PORT` already means "the port the
tray talks to" (and is set in tray environments that also start kiko_chain, where kiko-lite sits behind the
chain gateway). New names that nobody sets today cannot change the behaviour of `kiko-lite serve`.

Validation happens in `Config.resolve()` (called by `Server`): non-loopback host with home mode is refused
(`kikolib.config.check_no_auth`), a bad timeout or port is refused, a missing master key is refused - all as
`ConfigError`; in legacy mode with the exact kiko-lite message, which `kiko-lite serve` prints as
`kiko: <message>` with exit code 2, as today. The master key check runs before the DB is created (as today).

**Models / classes table.** With `models` (glob -> `"provider/upstream-id"`) and optional `classes`, the server
routes from the in-memory table (`kiko_lite.app.SimpleResolver`, the same one `Gateway.from_config` uses): no
DB, no billing, no status page, no tray management routes (they read the DB). Without `models` the server is
the normal DB-backed kiko-lite (`resolver.build_db_app`). ai-rex will normally use DB mode with its own home
(seeded once, like `kiko_chain.py --init` does).

## 4. The home rule: where config and DB come from

Owner rule (2026-11-28): one folder, the **home**, holds everything of one kiko, and it is always explicit
where it is:

    explicit argument (Config(home=...), --home)  >  env KIKO_HOME  >  <hosting app folder>/data

The hosting app folder is `Config(app_dir=...)`, else the folder of the running main script (the portable
layout; the live install keeps `apps\kiko\data` the same way). No main script and nothing given: `ConfigError`.

```
<home>/kiko.toml        settings (optional)
<home>/kiko.db          models, aliases, classes, billing, text log (unless db_path / [database] path)
<home>/.env             API key values (names live in the DB)
<home>/api-token        management token (0600)
<home>/masterkey        client key (optional; same name kiko_chain.py uses)
<home>/logs/            [logs] file target; claude-cli-gateway.log of the optional backend
<home>/gwtoken          token of the optional Claude CLI gateway (created when missing)
```

* The library **never** reads or writes `~/.kiko`, `%APPDATA%` or any other home location by itself. The
  OS keystore is not used for the master key; it stays one of the **secret** sources for API keys (env ->
  OS keystore -> `<home>/.env`), replaceable with `Config(secret=...)`.
* Legacy support is an explicit opt-in only: `Config(legacy=True)` applies the kiko-lite rules
  (`KIKO_CONFIG_DIR`, else `~/.kiko`; `KIKO_DB_PATH`; `MASTER_KEY` from env or the OS keystore;
  `KIKO_API_TOKEN`; the process-wide kiko.toml). `python -m kiko_lite serve` passes it, so it behaves as before.
  `Config(home="~/.kiko")` is the other explicit way to use the old folder.
* At start the server writes one line to stderr: `kiko home: <home> (config <home>/kiko.toml, db <db>, logs
  <logs>)` - paths only.
* **Two homes in one process share no files and no settings** (the precise list of what stays process-global
  is in the self-review below). kiko_lite read `kiko.toml` / `.env` through `kikolib.config`
  without a path (= the process `KIKO_CONFIG_DIR`); it now takes an optional `config_env`
  (`{"KIKO_CONFIG_DIR": <home>}`) in `resolver.Catalog` / `build_db_app` (settings overlay, text log switch),
  `management.install` (monthly cap, `[logs] file`) and `keys.WatchedEnv(env_path=...)`. `None` (the default)
  is exactly the old behaviour, so kiko-lite and the web keep working unchanged. `kikolib` is not touched (its
  functions already take `cfg` / `env` arguments).
* ai-rex: `home = <ai-rex install folder>/kiko`, so the whole ai-rex with its kiko (config, DB, logs, tokens, cgw
  state) is one folder, runs from there and is uninstalled by deleting it.

## 5. Server lifecycle

```
Server(cfg)            no side effects (no socket, no file, no thread)
srv.start()            resolve config -> start backend (if any) -> open DB -> build app -> bind -> threads; returns self
srv.serve_forever()    same build, then kikolib.server.serve(): blocks, SIGINT/SIGTERM, sd_notify, RSS limit,
                       drain; returns after a stop (signal, shutdown endpoint, srv.request_stop() from a thread)
srv.stop(timeout=30)   stop accepting, drain in-flight requests, close socket, stop prober / pruner, flush the
                       billing writer (5 s), stop the backend process. Idempotent.
srv.wait(timeout)      until stopped (used after a remote shutdown)
srv.health() -> dict   {"status": "starting|running|stopping|stopped", "url", "host", "port", "pid", "uptime_s",
                        "mode": "db|table", "home", "db_path", "backend": {...} | None}
srv.url / host / port  after start
srv.app                the kikolib App (routes can be added before start)
srv.client()           kiko_runtime_lib.Gateway over srv.app: in-process chat, no HTTP
```

`serve_forever` uses `kikolib.server.serve` (looked up at call time, so the existing kiko-lite tests that
replace it keep working) - signals and systemd integration stay exactly as today. `start()` uses
`kikolib.server.Server` in a thread (embedding: no signal handlers, no `sd_notify`, no `SystemExit`).
Both paths share one build function, so the routes and background workers are the same.

States and stop while starting (audit fix 2026-11-28): only `start` / `serve_forever` move "starting" to
"running", and only from "starting". A `stop()` (or the shutdown endpoint) that comes earlier - during the build,
or after the bind but before "running" - sets "stopping"; the starting thread sees it, tears down (listener,
workers, backend) and `start()` raises `ServerStopped` / `serve_forever()` returns; `stop()` waits for that.
`serve_forever` installs its own SIGINT/SIGTERM(/SIGBREAK) handler before the build (the backend start can take
up to 60 s and `kikolib.server.serve` installs its handlers only after it), hands over to serve's handlers after
the bind and restores the previous handlers when it returns. `health()` says "running" only for a server that
really serves.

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

`Config.setup_logging` true (from_args, kiko-lite serve): stderr (only when the root logger has no handler, as
`logging.basicConfig`) plus the `[logs] file` of `kiko.toml`, as today. The handlers go to the root logger
(kiko_lite logs through its module loggers, which only the root sees); they are counted per target (the file
compared by `normcase(realpath())`, so 8.3 names and case do not duplicate it) and the last Server using one
removes and closes it in `_teardown` - no duplicated lines across instances, no open log file in a home after
`stop()`. False (default for `Config()`): the library only creates loggers
(`kiko_runtime_lib`, plus kiko_lite's own); the embedder owns the handlers. No log line ever carries a key value.
`Config.log_name` lets kiko-lite keep its logger name `kiko_lite.cli` for the messages that moved.

## 8. Optional Claude CLI gateway backend

The Claude CLI gateway (`claude_cli_gateway.py`, owned by rex, installed into the portable kiko by
`tools/win/install.py`) is started as a child process when `claude_cli` names the script:
`<python> -I <script> --port <claude_cli_port> --token-file <token file>` (the same command `kiko_chain.py`
uses), output to `<home>/logs/claude-cli-gateway.log`. `start()` waits until the port answers (60 s) or the
child exits (error, server not started). `stop()` stops it after the HTTP server: Windows `taskkill /T /F` (the
gateway runs `claude` children), POSIX SIGTERM to its process group, then kill after 10 s - always, also when the
gateway itself already died (POSIX: the group outlives its leader; Windows: the children of a dead parent are
not reachable by `taskkill /T`, a known limit). Paths in the command are absolute (the child runs with
cwd = home). The child's env is the parent env minus kiko's secrets (`MASTER_KEY`, `*_API_KEY`, `KIKO_*` tokens,
`CGW_TOKEN`); `CLAUDE_*`, PATH and the profile folders stay. The backend is not tied to the kiko process (no job
object; none is used in the repo): a hard kill of kiko leaves it running - stop kiko cleanly. The token value is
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
        cfg = Config.from_namespace(args, name="kiko-lite", legacy=True, log_name="kiko_lite.cli",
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
cfg = Config(home=install / "kiko", port=4300, master_key=token, claude_cli=install / "gateway/claude_cli_gateway.py")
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
process on different ports, **two homes in one process share nothing** (own token, own kiko.toml cap, own .env
keys, own DB), the home rule (argument > `KIKO_HOME` > `<app>/data`; legacy variables ignored), the stderr line,
**embedding writes nothing outside its home** (every test points HOME / USERPROFILE / APPDATA / XDG and
`KIKO_CONFIG_DIR` to empty tmp folders and the cwd to another, and asserts all three are still empty), table mode
chat in-process, the backend process started and stopped (a fake gateway script, no Claude), the example run as
a subprocess and stopped over the shutdown endpoint. Existing: `test_kiko_runtime_lib.py`, the kiko-lite CLI and
config tests stay green unchanged.

## Self-review (once)

* *Does moving the wiring change `serve`?* The same calls in the same order: no-auth check, master key, DB,
  `.env` watcher, logging, cap note, timeouts, app, ui, management, banner, workers, `kikolib.server.serve`,
  cleanup. One deliberate difference: a bad `--upstream-timeout` is now refused before the DB file is created
  (was after) - no visible effect but one empty DB file less.
* *Env leakage into embedders:* `Config()` reads no env; the env layer of `Config(env=...)` / `from_env` is used
  for every env read of a server - also the DB resolver (`ANTHROPIC_DEFAULT_*_MODEL`) and `KIKO_ALLOWED_HOSTS`
  (both `start` and `serve_forever`). Still process-global (precise list, audit 2026-11-28): the **OS
  keystore** and the **process env** as secret sources for API keys unless `Config(secret=...)` replaces the
  chain (the backend's `CGW_TOKEN` is still answered first); the root-logger handlers of `setup_logging=True`
  (counted, removed by the last user); the module-level "warned once" sets (`kiko_lite.keys._warned`,
  `kikolib.config._warned_log`); the signal handlers while `serve_forever` runs. The master key never comes from
  the OS keystore outside legacy mode.
* *Legacy stays legacy:* `Config(legacy=True)` reads only the variables the old `serve` read (`KIKO_CONFIG_DIR`,
  `KIKO_DB_PATH`, `MASTER_KEY`, `KIKO_AUTH`, `KIKO_API_TOKEN`, `KIKO_ALLOWED_HOSTS`); without `env=` it reads the
  process env, so its config dir is the one the rest of kiko_lite uses.
* *Paths and ports:* home, db, Claude CLI script and token file are absolute after `resolve()`; a port outside
  0-65535 is a `ConfigError` from every source; with port 0 the real port goes to the status page, the
  management status and the banner (printed after the bind). The default home `<main script dir>/data` is refused
  inside a Python installation (site-packages, stdlib, Scripts/bin).
* *Two homes, one process:* the optional `config_env` of four kiko_lite places removes the last process-wide
  file reads; `None` keeps the old calls literally (tests that patch `kconfig.log_file()` keep working).
* *Is table mode worth it?* It is what `Gateway.from_config` already does and what the owner's `Config(models=...)`
  example asks for; the cost is one branch in the build function.
* *Risk:* the import cycle `kiko_lite.cli -> kiko_runtime_lib -> kiko_lite` is avoided with a function-level
  import; the bundle test guards packaging.
