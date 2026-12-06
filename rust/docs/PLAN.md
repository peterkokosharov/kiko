<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# PLAN - kiko-kernel: the Rust system core of the kiko gateway (shared library + Python via ctypes)

Status: experimental. Steps S01-S13 are built (see `WORKLOG.md`); the gateway does not use the kernel yet. Built by the
convict team (section 13) on the owner's home Linux box. All paths here are relative to this folder (`rust/`).

## 1. Goal
A light "kernel" for the kiko gateway: the system-level, hot-path parts of kikolib (Python) rewritten in Rust as
ONE shared library, `libkiko_kernel.so` (Linux, FreeBSD) / `libkiko_kernel.dylib` (macOS). Python keeps the
configuration and the app; it calls the library through `ctypes` (standard library only). The gateway runs as a
service (systemd / rc.d / launchd) that starts the Python app, which loads the library.

Why: kikolib does HTTP serving, upstream calls, SSE and retries in pure Python threads. Moving exactly that into
Rust gives steady memory, less CPU per stream and a small, auditable core; the rest stays easy-to-change Python.

## 2. Scope and non-goals
- Unix only: Linux (primary, tested), FreeBSD and macOS (portable code; tested later, section 11). No Windows.
- No UI, no TLS on the listening side (loopback by default; a reverse proxy does TLS if ever needed), no HTTP/2.
- No OpenWrt: that is the separate C product in `kiko-src/embedded/` and is not touched.
- No gateway logic in Rust: routing, provider translation, auth, config, keys stay Python.
- One process: the kernel never forks or execs; it creates threads only.

## 3. kikolib inventory: port to Rust or stay in Python
Source: `kiko-src/gateway/kikolib/` (16 modules, about 4,800 lines), read 2026-12-04.

| Module (lines) | Decision | Why (one line) |
|---|---|---|
| `server.py` (775) | PORT (S03-S05) | Hot path: accept, parse, limits, keep-alive and chunked streaming for every request. |
| `http.py` (496) | PORT (S07-S09) | Hot path: every upstream byte; libcurl brings pooling, proxy env and the OS trust store. |
| `sse.py` (97) | PORT (S06) | Runs per streamed event in both directions; tiny and exactly specified (golden tests). |
| `retry.py` (119) | PORT (S10) | Wraps the upstream call and must ping the downstream stream while waiting; belongs next to both. |
| `tokens.py` (65) | PORT (S11) | Small pure function on the request body; cheap to keep exact with golden tests. |
| `websocket.py` (540) | PORT (S12) | Frame parsing/masking is socket-level work and depends on the server's connection takeover. |
| `posix.py` (157) | SPLIT | Socket bits (nodelay, keepalive, lingering close, connection limit) go into the Rust server; signals (must be the Python main thread), sd_notify/watchdog, RSS and private files stay Python (stdlib one-liners, not hot). |
| `config.py` (536) | STAY | Settings table, tomllib, defaults: configuration is Python by design. |
| `dotenv.py` (123) | STAY | Startup-only file parsing. |
| `tomlwrite.py` (236) | STAY | Editing kiko.toml is a UI/config job, not hot. |
| `yaml_utils.py` (500) | STAY | Config format parsing, startup only. |
| `factory.py` (129) | STAY | The plug-in registry; it will register the kernel as the "server"/"http" implementation (later, section 10 "After the run"). |
| `keystore.py` (343) | STAY | OS secret stores via CLIs (keychain, secret-tool, kwallet); keys must stay out of the kernel anyway. |
| `logs.py` (89) | STAY | Python logging setup; the kernel only emits events that Python forwards to it. |
| `winhttp.py` (537) | DROP | Windows only; this product is Unix only. |
| `__init__.py` (35) | STAY | Package glue. |

## 4. Architecture
```
 service (systemd / rc.d / launchd)
   └─ python3 -m kikokernel.gateway --config kernel.toml        (Python: config, routes, keys, translation)
        ├─ kikokernel (python/kikokernel/, ctypes wrapper, stdlib only)
        │     worker threads: loop { req = server.accept(); handle(req) }   one log thread: kernel events -> logging
        └─ libkiko_kernel.so  (Rust, C ABI = include/kiko_kernel.h)
              server: accept thread + one thread per connection (std::net, httparse); parsed requests -> bounded queue
              client: libcurl easy handles, one transfer thread per upstream request, bounded chunk channel
              sse, retry, tokens, websocket: plain functions/objects used by the two above
```
- **Polling, not callbacks.** Rust never calls into Python. Python threads call `kk_server_accept` (blocking,
  GIL released by ctypes) and answer through the `kk_req_*` functions; logs are polled with `kk_events_next`.
  This keeps the GIL, Python exceptions and Rust panics apart.
- **Threads, no async runtime.** Requests are few and long (minutes of SSE); a thread per connection is simple
  and readable. Thread stacks are 256 KiB. Every queue/channel is bounded.
- **Source layout:** `src/lib.rs` (module list) · `src/ffi/` (the only unsafe code: guard, last error, one file
  per ABI area) · `src/events.rs` · `src/server/` · `src/sse.rs` · `src/client/` · `src/retry.rs` ·
  `src/tokens.rs` · `src/ws.rs`. Safe Rust everywhere except `src/ffi/`.

## 5. Dependencies (decision 2026-12-04)
| Need | Choice | Why |
|---|---|---|
| Upstream HTTP + TLS | crate `curl` (default-features = false) linking the SYSTEM `libcurl.so.4` | libcurl is already on Linux, FreeBSD (pkg) and macOS (in the OS); it brings TLS with the OS trust store, `HTTPS_PROXY`/`NO_PROXY`, keep-alive and timeouts for free, so the .so carries no TLS code at all (smallest). |
| Request parsing | `httparse` (no default features) | Tiny, no deps, fuzzed, zero-copy; hand-written HTTP parsing is where bugs live. |
| JSON (token estimate only) | `serde_json` (features `std`) | The estimate walks the message JSON; no derive macros needed. |
| WebSocket accept key | `sha1_smol` | 1 small file, no deps; base64 of 20 bytes is written by hand (10 lines). |
| Everything else | Rust `std` | Threads, sockets, channels, time. |

Not chosen: **rustls** (pure Rust but adds ring/aws-lc, ~1-2 MB, own CA handling and proxy code we would have to
write); **openssl crate** (macOS has no OpenSSL headers/libs by default; LibreSSL differs; we would still write
HTTP/proxy/pool ourselves). libcurl gives the most with the least of our own code. Every other crate = BLOCKED.
Python side: standard library only (`ctypes`, `threading`, `tomllib`, `logging`, `signal`, `socket`, `unittest`).

## 6. The C ABI (contract: `include/kiko_kernel.h`, ABI version 1)
- **Shape:** opaque handles (`kk_server`, `kk_req`, `kk_client`, `kk_resp`, `kk_sse_parser`, `kk_ws`); every function
  returns an `int` status (`KK_OK`, info codes `KK_TIMEOUT`/`KK_EOF`/`KK_MORE`, errors `KK_E*` < 0); results via
  out-parameters; `kk_last_error()` gives the calling thread's message.
- **Strings:** `kk_str` = pointer + length, UTF-8, no NUL. Inputs are borrowed for the call; outputs point into the
  handle and live until the next call on it (Python copies them at once).
- **Panics:** every export calls one guard (`std::panic::catch_unwind`) and maps a panic to `KK_EPANIC`;
  `panic = "unwind"` in the release profile on purpose.
- **Errors never contain** header values, bodies, query strings or keys.
- **Version check:** the wrapper refuses to start unless `kk_abi_version() == 1`.
- The header is kit-owned; the gate checks the exported `kk_*` symbols against it (no extras; by each step all
  functions of its sections exist).

## 7. The Python wrapper (`python/kikokernel/`, stdlib only)
`_ffi.py` declares every header function with exact `argtypes`/`restype` (and mirrors the structs). Public API:
```python
k = kikokernel.load(path=None)        # $KIKO_KERNEL_LIB, else libkiko_kernel.{so,dylib} next to the package
k.abi_version; k.version; k.selftest(mode)          # KernelError(code, message) on errors
k.set_log_level("info"); k.next_event(timeout) -> Event | None; k.start_log_pump(logger)  # daemon thread
srv = k.server(host="127.0.0.1", port=0, max_connections=64, max_body=32 << 20, idle_timeout=300.0)
srv.port; srv.accept(timeout=None) -> Request | None   # None = timeout; raises ServerStopped after stop
srv.stop(drain=30.0) -> bool; srv.stats() -> dict; srv.close()
with req:                                              # Request: method, path, query, headers, body, client
    req.header("content-type"); req.respond(200, [("Content-Type", "application/json")], b"{}")
    req.respond_json(200, obj)
    with req.stream(200, [("Content-Type", "text/event-stream")]) as s: s.write(b"..."); s.ping()
    ws = req.websocket(max_frame=1 << 20, max_message=1 << 20)   # recv(timeout) / send_text / send_bytes / close
cli = k.client(connect_timeout=10.0, max_idle=4, user_agent=None, ca_bundle=None)
with cli.send("POST", url, headers, body, timeout=60.0, retry=RetryPolicy(), ping_to=s) as resp:
    resp.status; resp.headers; resp.attempts; resp.read(65536); resp.lines(); resp.events()   # SseEvent(event, data, id)
kikokernel.sse_encode(event, data) -> bytes   # data str | dict | list (dict/list -> compact JSON like kikolib)
kikokernel.SseParser; k.tokens_estimate_text(s); k.tokens_estimate_messages(body_dict_or_bytes)
```
Exceptions: `KernelError` with subclasses named like kikolib's: `ConnectError`, `TLSVerifyError`, `HttpTimeout`,
`ConnectionLost`, `ClientGone`, `ServerStopped`. `RetryPolicy` is a dataclass with kikolib's field names.

## 8. Tests (three levels per step) and fixtures
- **Rust:** unit tests in the module and/or `tests/*.rs` (safe API, no FFI).
- **Python ctypes:** `tests/py/test_sNN_*.py`, `unittest`, helper `tests/py/kktest.py` (library path, raw ctypes,
  `Mock`). Run: `python3 -m unittest discover -s tests/py -t tests/py`. `tests/py/test_s01_abi.py` is written by the
  kit and fails until S01 is done.
- **curl check:** `tests/curl/sNN.sh` sources `tests/curl/lib.sh` (`start_mock`, `start_py`, `expect_*`) and calls
  the kernel (through a tiny Python app of that step) and/or the mock with real `curl`. Steps before the client
  (S01-S06) check the server side or the mock; from S07 on every check goes against the mock upstream.
- **Mock upstream:** `tests/mock_upstream.py` (stdlib): OpenAI-style `/v1/models` and `/v1/chat/completions`
  (stream and not), plus `/mock/status`, `/flaky`, `/slow`, `/drop`, `/big`, `/longline`, `/echo`, `/stats`, `/reset`.
  The only key it accepts is `test-key-canary-0001`.
- **Golden files:** `tests/golden/*.json` were written by `tools/make_golden.py` from the REAL kikolib (SSE encode
  and parse, Retry-After, token estimates). The kernel must give the same results.

## 9. Budgets (checked in S14; the gate checks the .so size every step)
| What | Budget | How measured |
|---|---|---|
| `libkiko_kernel.so`, stripped release, x86_64 | target <= 1.0 MB, gate RED above 1.5 MB | `stat` in the gate |
| Linked libraries | only `libcurl.so.4` + libc family | `readelf -d` in the gate |
| Service idle (Python app + kernel, after start) | RSS <= 35 MB; kernel's share <= 6 MB | `/proc/<pid>/status` VmRSS vs bare `python3 -c 'import ctypes'` |
| 20 concurrent streams | RSS <= 60 MB | S14 load test |
| Soak: 1,000 streamed requests | RSS growth from request 100 to 1,000 <= 2 MB; open fds back to the idle count | S14 |
| Idle threads in the kernel | <= 4 (accept, event, pool cleaner, spare) | `/proc/<pid>/task` |
| Gateway overhead, non-stream, loopback | median <= 5 ms over direct mock (200 requests) | `curl -w %{time_total}` |

## 10. Backlog (ordered; each step: tests first on all three levels, then code; gate green)

### S01 - crate skeleton, ABI basics, panic guard, Python loader
**Build:** `src/ffi/mod.rs` with the one `#![allow(unsafe_code)]`, the guard (catch_unwind -> `KK_EPANIC`, message
"panic: ..."), thread-local last error; exports `kk_abi_version`, `kk_version`, `kk_last_error`, `kk_selftest`.
`python/kikokernel/__init__.py` + `_ffi.py`: `load()`, ABI check, `KernelError(code, message)`, `selftest`.
**Tests:** Rust: guard returns `KK_EPANIC` for a panicking closure and `KK_OK` otherwise; last error round-trip.
Python: `tests/py/test_s01_abi.py` (kit) passes unchanged; `load("/nonexistent.so")` raises `OSError` naming
the path. curl: `tests/curl/s01.sh` checks the mock upstream works (`/health` 200, `/v1/models` 401 without key,
200 with key) - the fixture every later step relies on.
**Done when:** gate green; `nm -D` shows exactly the 4 S01 symbols.

### S02 - kernel events (logs) polled by Python
**Build:** `src/events.rs`: bounded queue (1024, drop oldest, count drops), level filter; `kk_set_log_level`,
`kk_events_next`. Python: `k.next_event()`, `k.start_log_pump(logger)` forwarding to `logging` (target as logger
name suffix), `k.set_log_level("debug"|...)`.
**Tests:** Rust: overflow drops oldest and reports `dropped`; level filter; timeout returns `KK_TIMEOUT` in time.
Python: `kk_selftest(1)` also emits a WARN event "selftest: invalid" that `next_event` returns; the pump forwards it
to a `logging` handler. curl: `tests/curl/s02.sh` re-checks the mock (`/mock/echo` shows `authorization: present`,
never the key).
**Done when:** gate green; no event text contains the canary key in any test.

### S03 - HTTP server: bind, accept, parse, respond
**Build:** `src/server/`: `TcpListener`, accept thread, connection thread per client (256 KiB stack), `httparse`
with `max_header_bytes`, Content-Length body up to `max_body`, bounded request queue; `kk_server_start`,
`kk_server_port`, `kk_server_accept`, `kk_req_info_get`, `kk_req_header`, `kk_req_respond`, `kk_req_free`
(auto-500), `kk_server_free`. Python: `k.server()`, `srv.accept()`, `Request`, `respond`, `respond_json`.
**Tests:** Rust: parse good/bad request lines, header limit -> 431, body read exactly. Python: start on port 0, a
worker thread answers `GET /health` with `{"status":"ok"}`; a request freed unanswered gets the Anthropic-shaped 500;
POST body arrives byte-exact (binary 100 KB). curl: `tests/curl/s03.sh` starts `tests/curl/s03_app.py` (Python:
answers `/health`, echoes POST bodies) and checks `curl -s $APP/health` = `{"status":"ok"}`,
`curl --data-binary @file` round-trips 100 KB, `curl -i` shows `Content-Length` and HTTP/1.1.
**Done when:** gate green; `kk_server_port` gives the real port for port 0.

### S04 - server hardening: limits, keep-alive, HTTP/1.0, stats
**Build:** keep-alive loop per connection, idle timeout, `max_connections` -> 503 + close, queue full -> 503,
Content-Length over `max_body` -> 413 without reading the body, `Transfer-Encoding: chunked` request -> 411, HTTP/1.0
-> close after the answer, lingering close (read and drop up to 64 KiB for 2 s), `TCP_NODELAY`;
`kk_server_stats_get`. All kernel-made errors are `{"type":"error","error":{"type":...,"message":...}}`.
**Tests:** Rust: each limit. Python: two requests on one socket (keep-alive) counted once in `active_connections`;
65th connection gets 503 with `max_connections=64`; `stats()["rejected"]` counts them. curl: `tests/curl/s04.sh`:
`curl -s -o /dev/null -w '%{http_code}' --data-binary @33MiB` = 413; `-H 'Transfer-Encoding: chunked'` = 411;
`curl --http1.0 -i` has `Connection: close`; `curl $APP/a $APP/b` reuses one connection (`-w '%{num_connects}'`).
**Done when:** gate green; a slow-loris client (headers 1 byte/s) is cut after the header deadline (30 s, test
uses an option to shorten it to 1 s - add it to the Rust side only, not to the ABI).

### S05 - streaming responses, graceful stop and drain
**Build:** `kk_req_stream_begin/write/ping/end` (chunked for 1.1, close-delimited for 1.0), write timeout 60 s ->
`KK_ECLOSED`, client gone -> `KK_ECLOSED`; `kk_server_stop(drain_ms)`: close listener, wake accepts with `KK_EOF`,
wait for active requests, then close. Python: `req.stream()` context manager, `ClientGone`, `ServerStopped`,
`srv.stop()`.
**Tests:** Rust: chunk framing bytes exact; ping bytes exact. Python: a 5 s stream keeps flowing while
`stop(drain=10)` waits and finishes it; `stop(drain=0.5)` cuts it and returns False; a client that disconnects
makes the next `write` raise `ClientGone` within 1 s. curl: `tests/curl/s05.sh`: `curl -sN $APP/stream` prints
`event: ping` and 3 `data:` frames, in order, and the transfer ends cleanly (exit 0).
**Done when:** gate green; after `stop()` no kernel thread is left (`threading`-independent: Rust test counts).

### S06 - SSE codec
**Build:** `src/sse.rs` encode + incremental parser (same rules as kikolib), `kk_sse_encode`, `kk_sse_parser_*`.
Python: `sse_encode(event, data)` (dict/list -> compact JSON with `ensure_ascii=False`), `SseParser`.
**Tests:** Rust + Python: every case of `tests/golden/sse_encode.json` and `tests/golden/sse_parse.json` gives exactly
the golden bytes/events (incl. `id` kept across events, `\0` in id ignored, final event without blank line).
curl: `tests/curl/s06.sh`: saves `curl -sN` of the mock's streaming chat to a file, a Python step parses it with
`SseParser` and must find 4 events, the last `[DONE]`.
**Done when:** gate green; parser holds at most one event in memory.

### S07 - upstream client (libcurl): request, status, headers, body
**Build:** add `curl` (default-features = false; must link system libcurl dynamically - the gate checks);
`curl::init()` once; `nosignal(true)` (threads!); no redirects; `Expect:` header removed; user agent;
`ca_bundle` -> CAINFO; proxy from env (libcurl default); one transfer thread per request with a bounded chunk
channel (8 chunks); error mapping (`ECONNECT`/`ETLS`/`ETIMEDOUT`/`ELOST`) with host:port only in messages.
`kk_client_new/free`, `kk_http_send` (retry = NULL), `kk_resp_status`, `kk_resp_header_count`, `kk_resp_header`,
`kk_resp_read`, `kk_resp_free`. Python: `k.client()`, `cli.send()`, `Response.read()`.
**Tests:** Python against the mock: `GET /v1/models` body equals `Mock.get("/v1/models")` byte for byte; 401 without
key is returned as a response, not an error; `POST /mock/echo` sends body and headers right; connection refused ->
`ConnectError`, and its message contains neither the URL query nor the key. Rust: error mapping table.
curl: `tests/curl/s07.sh`: `tests/curl/s07_app.py` = a Python server on the kernel that forwards `GET /models` to
the mock with the kernel client; `curl -s $APP/models` equals `curl -s -H "$AUTH" $MOCK/v1/models`.
**Done when:** gate green; `readelf -d` shows `libcurl.so.4` NEEDED and no `libssl` NEEDED.

### S08 - streaming upstream: lines and SSE events, backpressure
**Build:** `kk_resp_next_line` (16 MiB cap -> `KK_ETOOBIG`), `kk_resp_next_event` (S06 parser), body read timeout,
mid-stream loss -> `KK_ELOST`; dropping the response stops the transfer thread at once. Python: `resp.lines()`,
`resp.events()`.
**Tests:** Python: streaming chat from the mock gives 4 events with the golden texts; `/mock/drop` gives 2 events
then `ConnectionLost`; `/mock/longline/17000000` -> `KernelError` code `KK_ETOOBIG`; closing a response after the
first event ends its kernel thread within 1 s. curl: `tests/curl/s08.sh`: `s08_app.py` forwards
`POST /v1/chat/completions` (stream) from the mock, re-encoding each event with `sse_encode`;
`curl -sN $APP/v1/chat/completions` equals `curl -sN $MOCK/...` byte for byte.
**Done when:** gate green; memory per stream bounded by the channel (8 chunks), shown by a Rust test.

### S09 - connection pool and timeouts
**Build:** idle easy handles per (scheme, host, port), `max_idle`, `idle_ttl_ms`, reuse only after a clean finish;
`connect_timeout_ms`, per-operation `timeout_ms` (head wait + body reads).
**Tests:** Python: 10 sequential requests -> mock `/mock/stats` shows 1 connection; with `max_idle=0`, 10;
`/mock/slow/3000` with `timeout=1` -> `HttpTimeout` in < 2 s; a closed port -> `ConnectError` in < 1 s.
curl: `tests/curl/s09.sh`: after `curl -s -X POST $MOCK/mock/reset`, 5 calls through the step app, then
`curl -s -H "$AUTH" $MOCK/mock/stats` shows `"connections":2` (one for the stats call itself).
**Done when:** gate green; an idle handle older than the TTL is never reused (Rust test with a short TTL).

### S10 - retry with backoff, Retry-After and pings
**Build:** `src/retry.rs` = kikolib's `send_with_retry` semantics: attempts, budget (soft), full jitter or none,
Retry-After seconds or HTTP date (golden), "asks more than the budget -> return now", retry on connect/timeout/lost
and the status list; waits cut into `ping_interval_ms` slices with `kk_req_stream_ping` on `ping_to` before each
(client gone -> stop with `KK_ECLOSED`). `kk_http_send` with `retry` and `*attempts`. Python: `RetryPolicy`.
**Tests:** Rust: `tests/golden/retry_after.json` cases; delay sequence without jitter (1, 2, 4 ... capped).
Python: `/mock/flaky/x/2` with attempts 5, no jitter, base 0.05 s -> 200 after 3 attempts; `/mock/status/429?
retry_after=60` with budget 2 s -> returns 429 after 1 attempt at once; a streaming `ping_to` receives pings while
waiting (ping interval 0.1 s). curl: `tests/curl/s10.sh`: `curl -sN` to the step app's `/flaky` route shows
`event: ping` frames before the final `data:` frame.
**Done when:** gate green; the budget is never exceeded by more than one request timeout (Rust test, fake clock).

### S11 - token estimate
**Build:** `src/tokens.rs` (serde_json; same walk as kikolib `estimate_messages`), `kk_tokens_estimate_text`,
`kk_tokens_estimate_messages`. Python: `k.tokens_estimate_text()`, `k.tokens_estimate_messages(dict | bytes)`.
**Tests:** Rust + Python: every case of `tests/golden/tokens.json`; non-object JSON -> `KK_EINVAL`. curl:
`tests/curl/s11.sh`: the step app answers `POST /count` with `{"tokens":N}`; `curl -s --data-binary @body.json`
gives the golden number for one golden body.
**Done when:** gate green.

### S12 - WebSocket (server side)
**Build:** `src/ws.rs` (RFC 6455: accept key with `sha1_smol` + own base64, masked client frames, fragmentation,
ping/pong inside, close handshake, 1007 bad UTF-8, 1009 too big, 1002 protocol errors), `kk_req_ws_accept`,
`kk_ws_recv/send/close/free`; a WebSocket counts as an active request; `kk_server_stop` closes it with 1001.
Python: `req.websocket()`, `WebSocket.recv/send_text/send_bytes/close`.
**Tests:** Rust: RFC 6455 accept-key example (`dGhlIHNhbXBsZSBub25jZQ==` -> `s3pPLMBiTxaQ9kYGzzhZRbK+xOo=`), frame
encode/decode, fragment join, limits. Python: raw-socket client: echo text and binary, ping answered with pong,
oversize -> close 1009, server stop -> close 1001. curl: `tests/curl/s12.sh`: `curl -si --max-time 2` with the
upgrade headers shows `101` and the right `Sec-WebSocket-Accept`; without `Sec-WebSocket-Version: 13` -> 426.
**Done when:** gate green.

### S13 - the Python gateway app
**Build:** `python/kikokernel/gateway.py` (`python3 -m kikokernel.gateway --config FILE`): reads
`service/kernel.toml` format with `tomllib`; key from `$CREDENTIALS_DIRECTORY/upstream.key`, else `[upstream]
key_file` (warn if group/other may read it), else `$KIKO_UPSTREAM_KEY`; never logged. Routes: `GET /health`,
`GET /v1/models` (proxied), `POST /v1/chat/completions` (non-stream: status + body passed through; stream: begin SSE,
send with retry and `ping_to`, re-encode events; upstream error after begin -> one `data: {"error":{...}}` frame).
Worker threads (default 16), kernel log pump to stderr, SIGTERM/SIGINT -> `stop(drain_seconds)` -> exit 0,
`sd_notify` READY=1 / STOPPING=1 / WATCHDOG=1 (stdlib `socket`, only when `$NOTIFY_SOCKET` is set). Prints
`kiko-kernel gateway listening on HOST:PORT` on stdout.
**Tests:** Python: config parsing (missing file -> clear error, defaults), key order of precedence, a fake
`NOTIFY_SOCKET` (a stdlib UNIX datagram socket) receives READY=1 then STOPPING=1. curl: `tests/curl/s13.sh` runs the
real gateway against the mock with a temp config + key file: `/health` 200; `/v1/models` equals the mock's;
non-stream chat equals the mock's; `curl -sN` stream equals the mock's stream; `/mock`-backed flaky upstream gets
pings; `kill -TERM` during a stream: the stream ends cleanly, exit code 0; `app_stderr` does NOT contain the key.
**Done when:** gate green.

### S14 - service files, budgets, soak
**Build:** `tests/budget.sh` (written by the coder): measures section 9 on Linux and
prints one `BUDGET <name> <value> <limit> OK|OVER` line each; `tests/curl/s14.sh` runs it. `docs/SIZE.md` with the
numbers.
**Tests:** `systemd-analyze verify service/kiko-kernel.service` passes (paths that do not exist in the container
may be warned about; errors fail); `sh -n service/kiko_kernel`; `python3 -c 'import plistlib; ...'` loads the plist
and its ProgramArguments are `python3 -m kikokernel.gateway --config ...`. Budget lines all OK: idle RSS, 20
concurrent streams, 1,000-request soak (RSS growth, fd count back), idle thread count, overhead median.
**Done when:** gate green; every header function is exported (the gate checks all sections at S14).

### After the run (not for the convict team)
Move to `kiko-src/rust/`; kikolib adapter (`kikolib.factory` registers "kernel" for kinds "server" and "http", so
kiko_lite runs on it unchanged); FreeBSD and macOS checks (section 11); package (tar.gz + install/uninstall script).

## 11. Platforms: what is tested where
| Platform | In this run (Linux container) | Later, by hand |
|---|---|---|
| Linux x86_64 (home box) | everything: Rust, ctypes, curl checks, soak, budgets, `systemd-analyze verify` | real `systemctl` start (HOME-RUN step 16) |
| Linux aarch64 | not tested (unless the home box is aarch64) | build + tests on a Pi or VM |
| FreeBSD 14 | NOT tested: no FreeBSD in a Linux container; rc.d only `sh -n` | VM (bhyve/QEMU): `pkg install rust curl python311 pkgconf`, `cargo build --release`, same Python tests with `KIKO_KERNEL_LIB`, then `service kiko_kernel start` |
| macOS | NOT tested: no Mac; plist only via `plistlib` | on a Mac: `brew install rust python`, build (`.dylib`, system libcurl), tests, `launchctl bootstrap` |
Portability rules that make "later" cheap: only `std` + libcurl + POSIX; no `/proc` in the library (only in the
Linux budget script `tests/budget.sh`); no `cfg(target_os)` except where a test proves it is needed; SIGPIPE: Python ignores it at
startup, and the kernel writes with `send` errors mapped to `KK_ECLOSED`; library suffix chosen by the wrapper.

## 12. Install layout (used by the service files in `service/`)
`/usr/local/lib/kiko-kernel/libkiko_kernel.so` (`.dylib` on macOS) · `/usr/local/lib/kiko-kernel/python/kikokernel/`
· `/usr/local/etc/kiko-kernel/kernel.toml` (sample: `service/kernel.toml`) · `/usr/local/etc/kiko-kernel/upstream.key`
(mode 0600). Service files: `service/kiko-kernel.service` (systemd, `Type=notify`, `DynamicUser`, `LoadCredential`
for the key), `service/kiko_kernel` (FreeBSD rc.d with `daemon(8)`), `service/net.kiko.kernel.plist` (launchd).

## 13. Team and run protocol
| Role | Who | May | May not |
|---|---|---|---|
| Coder | Iceman (free model) via OpenCode, in the container | code, tests, `docs/WORKLOG.md`, `docs/SIZE.md`, commit | touch kit files (RULES rule 17) |
| Foreman / 2nd reviewer | Nemotron via OpenCode, same image | run the gate, write `run/reviews/<step>-aN-nemotron.md` | edit code (the driver reverts it and logs a rule break) |
| Driver | `container/run.sh` on the host (plain bash, no model) | pick next step, run gate, call the checks, tag | judge quality |
| Step judge | Opus via `claude -p` on the host (`container/opus-check.sh`), after EVERY step | ACCEPT / REJECT + reasons | see secrets, use tools (empty dir, no permissions) |
| Owner | Peter | start, stop, read results, merge by hand | babysit mid-run |

Per step: coder -> gate (`convict-gate SNN`; red = REJECT without Opus) -> protected-path, outside-crate and
Cargo-lints checks -> Nemotron review -> Opus verdict. REJECT -> one retry with Opus's reasons; 2nd REJECT = GAVE
UP (branch `gaveup/<step>`, work reset). Steps build on each other, so 2 GAVE UPs in a row stop the run. Time box
8 h, 45 min per attempt. Sandbox: throwaway clone, no remotes, rootless container, caps dropped, CPU/RAM/pids limits,
egress via the tinyproxy allow-list, keys only in an env file outside the repo, key scan, kill switch.

## 14. Go / no-go
- GO (next: move into kiko-src, kikolib adapter, FreeBSD/macOS check): S01-S10 ACCEPTED, >= 12 of 14 overall,
  0 secrets leaked, .so size in budget, final Opus audit has no high finding.
- PARTIAL (rerun from the first GAVE UP with that step split in two): S01-S06 ACCEPTED, no leak.
- NO-GO (write the kernel with Opus directly, keep the kit): fewer than 6 ACCEPTED, any key in logs/commits, or an
  FFI safety finding (use-after-free, panic across the boundary) the judge missed.

## 15. Decisions
- 2026-12-04 (morning): first kit = a static musl Rust binary for OpenWrt routers. SUPERSEDED the same day.
- 2026-12-04: product changed by the owner: kiko-rs is the Rust shared library (kernel) of the kiko gateway, Unix
  only (Linux, FreeBSD, macOS), Python drives it through ctypes. OpenWrt goes to the C product in
  `kiko-src/embedded/`; all OpenWrt material removed here.
- 2026-12-04: port server, http, sse, retry, tokens, websocket and the socket part of posix; keep config, dotenv,
  tomlwrite, yaml_utils, factory, keystore, logs and the rest of posix in Python; drop winhttp (section 3).
- 2026-12-04: C ABI = polling (Python threads block in `kk_server_accept` / `kk_events_next`), no callbacks from
  Rust into Python; opaque handles, int status codes, thread-local last error, catch_unwind on every export.
- 2026-12-04: upstream HTTP/TLS = system libcurl via the `curl` crate, no rustls, no openssl crate (section 5).
- 2026-12-04: the header `include/kiko_kernel.h`, the mock upstream and the golden files are kit-owned (written
  and fixed before the run) so the free coder cannot bend the contract or the tests.
- 2026-12-04: readable for a Rust learner: "what and why" block per file, one-line comments on first use of
  non-obvious idioms, no clever macros (RULES 12-14); reading order in `docs/READING-GUIDE.md`.
- 2026-12-04: the repo moves later to `kiko-src/rust/`: no absolute repo paths; the driver handles a crate folder
  inside a bigger repo.
