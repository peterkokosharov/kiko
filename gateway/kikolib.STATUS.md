# STATUS - gateway/kikolib (sidecar; the folder is hash-checked, so no file may go inside it)

Purpose: the shared standard-library-only Python base (HTTP client + server, config, keystore, SSE, WebSocket,
TOML/YAML helpers) used by kiko-lite and the other Python parts. Single source; also published as the PyPI wheel.

State: done (with doc debt)
Evidence:
- `git log -1 -- gateway/kikolib`: 1e9f5de 2026-11-29 "kikolib 0.3.2: yaml_utils audit fixes"; tag kikolib-v0.3.2 contains it.
- `__init__.py:35` __version__ 0.3.2; 15 modules, 4777 lines; no other copy of these modules in the tree.

What works:
- Manifest: `python -I gateway/tools/kikolib_manifest.py check gateway/kikolib` -> OK (run 2026-12-06).
- Tests: `pytest tests/kiko/test_kikolib_*.py` from gateway/ -> 473 passed, 71 skipped, 76 s (run 2026-12-06).
  Skips not itemised (likely platform backends absent on this host).
- User guide sync: `python -I tools/kikolib_guide.py check` -> rc 0.

Missing / known gaps:
- No Python consumer imports `yaml_utils` (only `demos/kikolib/demo_yaml_config.py`); kiko-lite still uses its own
  `kiko_lite/yaml_lite.py` (371 lines), "for now" per CHANGES.md. Two YAML readers.
- `config.py` knows application names (`spy_port`, `web_port`, `proxy_port`, `password_file("web")`, ~lines 390-410):
  the "shared base" is not neutral; a port or another app inherits kiko's port table.
- Non-streaming bodies and SSE data lines are not size-capped (README "Size limits"); no TLS abort test.
- Windows install takes `kikolib>=0.3.1,<0.4` from PyPI (`tools/win/kiko_target.py:23`) while the .deb copies this
  source (0.3.2): the two systems can run different builds. Whether 0.3.2 is on PyPI: not verified (no network).
- requires-python >=3.11 (`pyproject.toml:20`); the .deb now needs python3 >= 3.12 (kiko-lite), so it is not a conflict.

Docs accuracy: partly stale
- README "Modules" table lists 14 modules and omits `websocket`, which `__init__.py` `__all__` exports and the
  user guide documents (USER-GUIDE.md:48).
- README rule 2 says no asyncio, then says the guard test still tolerates it in http/server; the last README line
  "No config file long term: settings live in SQLite" sits next to the TOML-based `config.py` unexplained.
- `__init__.py:6-8` docstring still reads like an early status ("server.py ... are done").
- Header line is `# LLM:` (`__init__.py:3`), while the repo-wide rule is `AI models:`; frozen by the hash manifest.
- CHANGES.md 0.3.2 matches the code (yaml_utils present, yaml_lite absent).

Duplicates / overlaps: `kiko_lite/yaml_lite.py` (YAML); `embedded/libkiko/` (C) and `rust/src/` (Rust) re-implement
the same contract; only Rust has golden cross-checks.

Next steps:
1. Decide yaml_utils vs yaml_lite (migrate kiko-lite or drop one) in the next release.
2. Add `websocket` to the README table (needs `kikolib_manifest.py write` and a new tag).
3. Align the Windows PyPI pin and the .deb on one kikolib version.

## Native-port notes (notes only, no design)

Public interface (names without leading underscore; while 0.x a minor release may break it):
- `factory`: register(kind, name, probe=, load=, priority=), choose(kind, override=), available, report, reset, clear.
  Kinds: "http" (winhttp prio 5, stdlib 10), "keystore". Env override `KIKO_<KIND>_IMPL`.
- `http`: client() -> HttpBackend (Protocol), Response (iter_lines, abort), Headers, Proxy/proxy_for, ca_context,
  HttpError/ConnectError/TLSVerifyError/ConnectionLost/HttpTimeout. `retry`: RetryPolicy, send_with_retry,
  parse_retry_after. `sse`: encode, ping, Event, Parser, iter_events. `winhttp`: Windows-only backend.
- `server`: App (route/before/after/match, browser_guard), Request, Headers, JsonResponse, StreamResponse, HTTPError,
  Takeover, Server (start/stop/drain/on_poll/url), serve(). `websocket`: WebSocket, Upgrade, upgrade(), route().
  Widest surface: callers use App decorators, Request and generator-based StreamResponse.
- `config`: Setting table, load_config, get/effective/value/overlay_settings, path helpers, host/port helpers.
  `tomlwrite`: update_text/update_file/set_value/remove_key. `yaml_utils`: load, dump, YAMLError.
  `dotenv`: parse, WatchedFile. `logs`: add_file_handler, setup_logging, Pruner. `tokens`: estimate_text/messages.
  `keystore`: get_secret, set_secret, timeout_count, per-backend store classes. `posix`: install_signal_handlers,
  rss_bytes, sd_notify, watchdog_interval, make_private, write_private.

Platform calls:
- Subprocess (list args, no shell, 15 s timeout, `KIKO_KEYSTORE_TIMEOUT`): `security` (keystore.py:177-183, CA export
  http.py:85), `secret-tool` (:194-203), `kwallet-query` (:210-216), TDE `dcop` (DcopStore, :219+). Secrets are on argv
  for macOS `security -w` and `dcop` (documented limit).
- ctypes, Windows only: advapi32 CredReadW/CredWriteW/CredDelete (keystore.py:85-143), kernel32/psapi
  GetProcessMemoryInfo (posix.py:68-92), the whole `winhttp.py` backend (WinHTTP proxy/PAC/SChannel).
- OS branches: posix.py (signals, SIGHUP not on win32; RSS via /proc on linux :56; sd_notify socket; watchdog),
  http.py:185 (win32 plain-socket abort), server.py:300 (SO_REUSEADDR only on posix), tomlwrite.py:220 (chmod).
- Threads, no asyncio, blocking sockets with timeouts. A native core must stay behind the same Python names via
  ctypes (pattern: `rust/python/kikokernel/_ffi.py`); `test_kikolib_stdlib_only.py` forbids non-stdlib imports.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
