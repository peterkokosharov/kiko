# kiko-kernel (`kiko/rust`) — audit / bug review

**Reviewer:** Big Pickle  
**Date:** 2026-12-05  
**Repository snapshot:** `/tmp/opencode/kiko` at `ff35fc9`  
**Reviewed tree:** `/tmp/opencode/kiko/rust`  
**Mode:** read-only audit. The only file added by this review is this `bug-pickle.md`.

> **Path note:** the requested path `~/repos/kiko/rust` does not exist on this machine. The only
> Rust tree with a `Cargo.toml` is `/tmp/opencode/kiko/rust`, so that is what was reviewed.

---

## 1. What the project is

`kiko-kernel` is the Rust system core of the kiko gateway. It is built as one shared library
(`cdylib` + `rlib`) with a small C ABI and loaded from Python through `ctypes`.

The split is deliberate:

- **Rust:** HTTP/1.1 server, upstream HTTP client, SSE encode/parse, retry/backoff,
  WebSocket server, token estimate, bounded log-event queue.
- **Python:** configuration, gateway policy, `/health`, `/v1/models`, `/v1/chat/completions`,
  process lifecycle (`systemd` / `rc.d` / `launchd`).

Source layout:

```text
src/lib.rs              module list
src/server/             TCP accept, one thread per connection, HTTP parse/respond, streaming
src/client.rs           upstream client on system libcurl, easy-handle pool, response pump
src/sse.rs              SSE encoder and line parser
src/retry.rs            backoff, Retry-After, budget
src/ws.rs               hand-written RFC 6455 server side
src/tokens.rs           approximate token estimate
src/events.rs           bounded log queue polled by Python
src/ffi/                the only place with unsafe code; C ABI implementation
python/kikokernel/      ctypes wrapper, Python API, gateway app
include/kiko_kernel.h   C ABI contract
tests/                  Rust unit tests, Python ctypes tests, curl checks, mock upstream, golden files
service/                systemd unit, FreeBSD rc.d, launchd plist, sample config
```

### Data flow

```text
client
  -> Rust TCP accept
  -> Rust HTTP parser (httparse)
  -> bounded request queue
  -> Python worker (ctypes)
  -> Rust upstream client (libcurl)
  -> upstream
  -> Rust response/stream
  -> Python
  -> Rust server socket
  -> client
```

Each connection has its own thread. Each upstream request has a transfer thread plus a
"pump" thread that moves chunks into the response queue. This is simple and readable, but it is
thread-per-connection/thread-per-request rather than an event loop.

---

## 2. Verification performed

Environment:

| Item | Value |
|---|---|
| `cargo` / `rustc` | 1.75.0 |
| Python | 3.12.3 |
| OS | Linux (x86_64) |
| HEAD | `ff35fc9` |

Commands and results:

| Check | Result |
|---|---|
| `cargo test --offline` | **15 passed**, 0 failed; 0 doc-tests |
| `python3 -m unittest discover -s tests/py -t tests/py` | **30 passed** in ~5.0 s |
| `cargo clippy --offline --all-targets` | clean, no warnings |
| `cargo fmt --check` | clean |
| `tests/curl/s01.sh` … `s07.sh` | all pass |
| `tests/curl/s09.sh` … `s14.sh` | all pass |
| **`tests/curl/s08.sh`** | **does not exist** |
| `tests/budget.sh` | all budgets OK |
| `tests/curl/s14.sh` | service checks + budgets OK |

Budget numbers observed:

| Metric | Value | Limit |
|---|---:|---:|
| `libkiko_kernel.so` size | 735,464 B | 1,500,000 B |
| Idle RSS | 24,464 KB | 65,536 KB |
| RSS growth after 1,000 `/health` requests | 524 KB | 32,768 KB |
| FDs after soak | 4 | 256 |
| Idle threads | 18 | 128 |
| RSS after 20 concurrent streams | 30,260 KB | 131,072 KB |
| `/health` overhead median | 10.16 ms | 50 ms |

The user's statement that the tests pass is correct.

What was **not** verified:

- no real FreeBSD `rc.d` run;
- no real macOS `launchd` run;
- no real systemd boot of the unit (only `systemd-analyze verify`, and `s14.sh` tolerates a
  missing `systemd-analyze` via `|| true`);
- no fuzzing of the hand-written HTTP/SSE/WebSocket parsers;
- no long-running (>60 s) streaming test;
- no authentication/origin tests for the gateway.

---

## 3. Strengths

These are real, not just "nice docs":

1. **Clear Rust/Python boundary.** The C ABI is a concrete contract in
   `include/kiko_kernel.h`; the only `unsafe` lives in `src/ffi/`.
2. **Panic containment.** `guard()` catches Rust panics and returns `KK_EPANIC`; a panic cannot
   unwind into C/Python.
3. **Defensive FFI style.** Null checks, out-parameters, status codes, thread-local last error,
   `KK_ESMALL` size-probe pattern.
4. **Good process discipline.** `PLAN.md`, `RULES.md`, `WORKLOG.md`, steps S01–S14, budgets,
   mock upstream, golden files, curl checks and Python tests.
5. **Small, auditable core.** ~3,700 lines of Rust for this scope is reasonable.
6. **Sensible security defaults.** No key logging; tests explicitly check that the upstream key
   does not leak; header CRLF injection is checked; service files use `NoNewPrivileges`,
   `ProtectSystem=strict`, `PrivateTmp`, etc.
7. **Good dependency choice.** System `libcurl` brings TLS, proxy environment support, trust
   store and connection reuse without bundling TLS. The `.so` is small.
8. **Measured budgets.** The size/RSS/FD/thread budgets are not aspirational; they are measured
   by `tests/budget.sh` and they pass.
9. **Python API is stdlib-only.** No third-party Python dependency for the gateway.

---

## 4. Findings

Severity is my assessment for a production gateway. Some findings are scope/definition issues,
not necessarily bugs for a local-only prototype; I mark those.

### Critical / high

#### C1 — Undefined behavior in `kk_tokens_estimate_text`

**Where:** `src/ffi/tokens.rs:4-12`

```rust
std::str::from_utf8_unchecked(std::slice::from_raw_parts(text.ptr, text.len))
```

`kk_tokens_estimate_text` accepts arbitrary C bytes. If a caller passes invalid UTF-8, this is
undefined behavior, not an error return. The Python wrapper happens to always pass UTF-8, but the
ABI does not guarantee it.

**Impact:** memory-unsafety / UB from a public C entry point.  
**Fix:** use `String::from_utf8_lossy` (or validate and return an error) and add a test with
invalid UTF-8 bytes.

---

#### C2 — Dropping a `Response` does not cancel the upstream transfer; the pump queue is unbounded

**Where:** `src/client.rs` (`send`, pump thread, `Response`), `src/ffi/client.rs`
(`kk_resp_free`), `python/kikokernel/gateway.py` (streaming path).

The transfer thread writes into a `sync_channel(8)`. The pump thread reads from that channel and
pushes into `State.q`, a `VecDeque` with no size limit. If the Python side stops reading and
frees/drops the `Response`, the `Response` handle is freed, but there is no cancellation signal
to the transfer thread or the pump thread. The transfer keeps reading from upstream and the pump
keeps growing the queue until upstream ends.

The gateway's streaming exception path (`gateway.py:111-130`) calls `stream_end()` but not
`r.free()` explicitly; it relies on Python refcount/`__del__` when `_chat` returns. Even when the
handle is freed, the upstream transfer is still not cancelled.

**Impact:** memory growth and wasted upstream bandwidth when a client disconnects during a long
SSE stream. This is exactly the failure mode a gateway must handle well.
**Fix:** add an explicit cancel flag / `kk_resp_cancel` or `Drop` behaviour that stops libcurl
(via progress callback or abort) and closes the chunk channel; also add a bounded queue or
backpressure between pump and response.

---

#### C3 — The WebSocket implementation is not RFC 6455-complete

**Where:** `src/ws.rs`, `include/kiko_kernel.h` (S12 block).

Observed gaps:

1. `read_frame` reads the `masked` bit (`src/ws.rs:73`) but the server never requires client
   frames to be masked. RFC 6455 requires the server to fail the connection (1002) on an
   unmasked client frame.
2. Control frames are not validated: `recv` handles opcodes `0x8/0x9/0xA` without checking
   `FIN` or that payload length is ≤ 125 bytes.
3. A new data frame (`0x1`/`0x2`) is accepted while a fragmented message is in progress; it
   silently replaces `frag_buf` instead of returning a protocol error.
4. `send_close` writes an arbitrary reason; it is not truncated to 123 bytes, so it can exceed
   the 125-byte control-frame limit.
5. RSV bits are ignored instead of being rejected.
6. The header says `kk_ws_close` "sends Close, waits <= 3 s"; the implementation only sends,
   it does not wait.

**Impact:** interop/security issues with non-trivial WebSocket clients; the "RFC 6455" claim is
too strong.  
**Fix:** reject unmasked client frames, validate control frames and fragmentation state, truncate
close reasons, reject RSV bits, and either implement or document the close-wait semantics.

---

#### C4 — The upstream total timeout caps SSE streams

**Where:** `src/client.rs:234-239` (`easy.timeout(...)`), `python/kikokernel/gateway.py:114`.

`setup_easy` sets `CURLOPT_TIMEOUT` from `req.timeout_ms`. For the gateway's streaming path,
`timeout_ms` comes from `[upstream].timeout_seconds` (default 60 s). `CURLOPT_TIMEOUT` is a
**total transfer time limit**, not an idle/read timeout. Therefore any SSE stream that lasts
longer than 60 seconds is cut off even if data is flowing normally.

**Impact:** long model generations will be truncated in production. Short tests do not catch it.
**Fix:** use a connect timeout plus a low-speed/idle timeout (`CURLOPT_LOW_SPEED_LIMIT` /
`CURLOPT_LOW_SPEED_TIME`) for streaming, and reserve a total timeout for non-streaming requests
or make it explicitly configurable.

---

#### C5 — HTTP request parsing has smuggling/desync edges

**Where:** `src/server/http.rs:100-151`.

1. Invalid `Content-Length` is treated as `0`:
   `content_length = value.trim().parse::<usize>().unwrap_or(0)`.
   Leftover body bytes then become the next request on a keep-alive connection.
2. No duplicate/conflicting `Content-Length` handling.
3. `Transfer-Encoding: chunked` is rejected with 411, which is a deliberate limitation, but there
   is no explicit rejection of `Content-Length` + `Transfer-Encoding` combinations.
4. No `Host` validation for HTTP/1.1.
5. If `read_headers` reads beyond the header terminator (for example a pipelined next request),
   `read_body` keeps only `Content-Length` bytes and the remaining bytes are discarded. Pipelining
   is effectively unsupported and silently loses data.

**Impact:** request smuggling/desync risk if the gateway is ever placed behind another proxy, and
incorrect behaviour for pipelined clients. For a local-only gateway behind a trusted client this
is lower risk, but it is not a robust HTTP implementation.
**Fix:** reject invalid/duplicate `Content-Length`, reject ambiguous TE/CL, validate `Host`, and
either support pipelining explicitly or close the connection when extra buffered bytes remain.

---

#### C6 — `take_easy` sleep adds up to 100 ms to cold/empty-pool requests

**Where:** `src/client.rs:97-116`.

```rust
for _ in 0..20 { ... std::thread::sleep(Duration::from_millis(5)); }
```

When the pool is empty (first request, new host, all idle connections expired), the request waits
up to 20 × 5 ms = **100 ms** before falling back to a fresh easy handle. The default client has
`max_idle=4`, so this affects normal gateway startup and host changes.

**Impact:** unnecessary latency, especially under concurrency.  
**Fix:** replace the sleep loop with a condition variable/notification, or simply take a fresh
handle immediately and only retry once after a short wait if a just-finished transfer is expected.

---

#### C7 — S08 is not exposed to Python and is not tested

**Where:** `python/kikokernel/_client.py:62-64`; `tests/` (no `test_s08`, no `s08.sh`).

`kk_resp_next_line` is bound in `_client.py`, but `Response` has no method that uses it.
`kk_resp_next_event` is not bound at all. The gateway therefore forwards raw SSE bytes instead of
using the Rust SSE parser.

**Impact:** the S08 work is effectively dead code from the Python side; the streaming parser path
is unverified end-to-end. `WORKLOG.md` claims S08 green, but there is no S08 test.
**Fix:** implement `Response.next_line()` / `Response.next_event()` and add `tests/py/test_s08_*`
plus `tests/curl/s08.sh`, or remove the unused ABI until it is wired.

---

#### C8 — Handle leak on failed WebSocket upgrade

**Where:** `python/kikokernel/_server.py:144-149` (and the duplicate in `Server.websocket`,
`_server.py:220-227`).

On `kk_req_ws_accept != KK_OK`:

```python
self._h = None
self._raise(rc)
```

The `KkReqHandle` pointer is dropped before `kk_req_free` can run. A failed upgrade therefore
leaks the request handle.

**Impact:** small leak per failed/upgraded incorrectly WebSocket request.  
**Fix:** call `self.free()` (or `kk_req_free`) before raising; do not clear `_h` until the handle
has been freed.

---

#### C9 — Gateway retries non-idempotent POST requests

**Where:** `python/kikokernel/gateway.py:107,114`; retry policy in `src/ffi/client.rs`.

The gateway passes the retry policy to `POST /chat/completions`. `kk_http_send` retries on
retryable statuses (including 5xx) regardless of HTTP method. A chat completion POST is not
idempotent; a retry can produce duplicate upstream work/billing.

**Impact:** duplicated charges or duplicate responses under upstream 5xx.  
**Fix:** retry POST only with an idempotency key supplied by the client/upstream, or restrict
automatic retries to GET/HEAD and explicit safe cases.

---

#### C10 — Gateway streaming error path does not explicitly release the upstream response

**Where:** `python/kikokernel/gateway.py:111-130`.

The exception path writes an SSE error and calls `stream_end()`, but not `r.free()`. Python's
`__del__` will usually free the handle when `_chat` returns, but that is implicit and does not
cancel the transfer (see C2). The error string is also inserted into a JSON string after only
replacing `"`; embedded newlines are not escaped and can break SSE framing.

**Impact:** lifetime is harder to reason about; error messages can corrupt the SSE stream.  
**Fix:** use `try/finally` and explicit `r.free()`; produce the error payload with
`json.dumps()` and keep it to one data line.

---

### Medium

#### M1 — `kk_events_next` consumes an event before validating the output pointer

**Where:** `src/ffi/mod.rs:172-180`.

`events::next(timeout_ms)` pops an event, then checks `ev.is_null()`. A null out-pointer loses the
event instead of returning `KK_EINVAL` without side effects.

**Fix:** check `ev` before waiting/popping, or push the event back on the null path.

---

#### M2 — `kk_req_respond` marks the request answered before validating headers

**Where:** `src/ffi/server.rs:273-290`.

`take_for_response()` is called before the header values are checked for CRLF. If a header is
invalid, the function returns `KK_EINVAL`, but the stream/`done` sender has already been taken
and dropped. The client gets a closed connection instead of a 500/error response.

**Fix:** validate all headers first, then take the stream and respond.

---

#### M3 — Thread-per-connection/request and `TasksMax=256`

With `max_connections=64`, each active request can hold:

- 1 connection thread,
- 1 libcurl transfer thread,
- 1 pump thread,
- plus 16 Python workers.

That is roughly 64 + 128 + 16 + accept/log threads ≈ 210+ threads, close to the systemd
`TasksMax=256`. The budget test only covers 20 streams; 64 concurrent streams may hit the limit
or fail to spawn.

**Fix:** measure 64 concurrent streams, raise `TasksMax` or reduce threads per request (shared
reactor/worker pool).

---

#### M4 — SSE parser gaps

**Where:** `src/sse.rs`.

- `retry:` field is ignored.
- BOM is not stripped.
- An incomplete event is dispatched by `finish()` at EOF; the EventSource spec does not dispatch
  an incomplete event at EOF.
- Empty `id:` semantics are simplified: it sets `Some("")` rather than explicitly resetting the
  last event ID.

**Impact:** mostly spec/edge-case correctness, not a hot-path bug.  
**Fix:** track `retry`, strip a leading BOM, and decide/document the EOF policy; add golden cases.

---

#### M5 — Retry jitter is weak and defaults are inconsistent

**Where:** `src/retry.rs:112-123`; `src/ffi/client.rs:88`; `src/retry.rs:18-30`.

- Jitter uses `SystemTime::subsec_nanos()`; that is not a good random source and concurrent
  retries can correlate.
- `Policy::default().retry_on` is `[408, 429, 500, 502, 503, 504]`, while
  `parse_retry_policy` defaults to `[408, 409, 425, 429, 500, 502, 503, 504, 529]`.

**Impact:** retry storms are less well spread; two different defaults surprise callers.  
**Fix:** use a small PRNG seeded per process, or accept deterministic jitter if randomness is
not worth a dependency; align the default lists.

---

#### M6 — Response bodies are unbounded (non-stream path)

**Where:** `python/kikokernel/_client.py` (`read_all`), gateway `_proxy_models` / `_chat`
non-stream path.

`read_all()` accumulates the entire upstream response in memory. A malicious or misconfigured
upstream can return a very large body and exhaust the process. The HTTP server has `max_body` for
incoming requests, but the upstream client has no response-size limit.

**Fix:** add a max response body limit in `kk_http_send`/`Response` or in the Python wrapper, and
return a bounded error.

---

#### M7 — Gateway has no client authentication or Origin check

**Where:** `python/kikokernel/gateway.py`.

The gateway exposes `/v1/models` and `/v1/chat/completions` without checking auth, and does not
validate `Origin` before a WebSocket upgrade. It binds to `127.0.0.1` by default, which is good,
but if someone changes the bind address it becomes an open proxy to the configured upstream key.

**Impact:** scope-dependent. For a local-only gateway this is acceptable; for anything reachable
from a network it is a serious hole.
**Fix:** document "localhost only" explicitly, or add a local auth token/allowlist and Origin
checks.

---

#### M8 — `kk_ws_close` contract mismatch

**Where:** `include/kiko_kernel.h` (S12) vs `src/ffi/ws.rs:90-98`.

The header says "sends Close, waits <= 3 s"; the implementation sends the close frame and returns
immediately. The connection remains open until `kk_ws_free`/drop.

**Fix:** implement the wait or correct the header. Given the current design, correcting the
contract is probably safer than adding a blocking wait.

---

#### M9 — Unknown status codes get reason `"OK"`

**Where:** `src/server/http.rs:23-37`.

`reason()` falls back to `"OK"` for every unknown status. A response with e.g. status 418 gets
`HTTP/1.1 418 OK`, which is wrong. It is cosmetic to most clients but can confuse logs/tests.

**Fix:** return a generic `"Unknown"`/empty reason, or add the standard codes.

---

#### M10 — Documentation is stale about the project status

**Where:** `README.md:13`, `docs/PLAN.md:7`, `docs/WORKLOG.md`.

README and PLAN say:

> "Status: plan + ready kit, no code yet."

But the tree contains ~3,700 lines of Rust, all tests pass, and `WORKLOG.md` lists S01–S13. The
WORKLOG has no S14 row even though S14 exists in git history and `docs/SIZE.md`. The README also
still says `tests/` contains "the failing S01 test".

**Impact:** the "docs are the contract" discipline is undermined; a new reader gets the wrong
picture immediately.  
**Fix:** update the status line, add the S14 WORKLOG row, and remove the "failing S01" wording.

---

#### M11 — CI does not build or test Rust

**Where:** `.github/workflows/tests.yml`, `tools/run_tests.py`.

The CI runs Python/GTK tests but has no Rust job. The Rust tests only run when someone remembers
to run them locally. There is no `cargo test`, no `cargo clippy`, no `cargo fmt --check` in CI.

**Impact:** regressions can land without the Rust gate. The project's main artifact is the Rust
library, so this is a significant process gap.  
**Fix:** add a Linux (and ideally macOS) Rust job: `cargo test`, `cargo clippy -- -D warnings`,
`cargo fmt --check`, then the Python tests against the built release library.

---

#### M12 — Service checks are weaker than they look

**Where:** `tests/curl/s13.sh`, `tests/curl/s14.sh`.

- `s13` checks that the gateway process is gone and the key is not in stderr; it does not verify
  the exit status, drain behaviour or a clean `STOPPING=1` flow.
- `s14` runs `systemd-analyze verify ... || true` and only fails if the output contains "Failed";
  a missing `systemd-analyze` binary therefore passes silently.
- FreeBSD `rc.d` and the launchd plist are syntax/plist-checked only; that is documented as
  "NOT TESTED", so it is a known limitation, not a hidden claim.

**Fix:** make the service check fail on a missing `systemd-analyze`, or explicitly skip with a
visible message; add a real boot/stop test where possible.

---

### Low / polish

- **`Response.read(0)` returns EOF.** `_client.py:88-96` creates a zero-length buffer; the Rust
  `read` then sees `out.len() == 0` and returns `Ok(0)`, which maps to `KK_EOF` even when data is
  pending. Callers that pass `n=0` can incorrectly conclude the body ended.
- **`Server.websocket` sets `self._freed = True`** on a `Server` object that has no `_freed`
  attribute. Harmless today, but confusing.
- **`SseParser` has no context manager** (`with SseParser(...)`), unlike the request stream
  helper; low-level API polish.
- **`events::emit` builds `String`s while holding the global queue mutex.** Fine at current
  volume, but it serializes all emitters and allocates under lock. Consider constructing the
  record before locking.
- **`kk_sse_encode` with `buf = NULL` and `cap >= needed` returns `KK_OK` without copying.**
  This is a legitimate "size probe" pattern only if the caller expects it; document it or return
  `KK_EINVAL` for a null destination with non-zero capacity.
- **`reason()` and error bodies are duplicated** between `respond_with_action` and
  `respond_on_raw`; easy to drift.
- **`src/ffi/mod.rs` uses `include!("server.rs")`, `include!("sse.rs")`, etc.** This works, but
  it makes navigation/IDE support and module boundaries worse than normal `mod` declarations.
- **Python test hygiene:** `kktest.Mock` leaves `proc.stdout` open; the unittest run emits
  `ResourceWarning: unclosed file` in Python 3.12. Close the pipe in `__exit__`.
- **`tests/py/__pycache__` exists in the working tree** but is ignored by git; not committed, so
  not a repository bug, just local noise.
- **`README.md` says the folder is meant to move to `kiko-src/rust/`**, while the current repo
  path is `rust/`; harmless, but the relocation story is stale.
- **No fuzzing** for the hand-written HTTP/SSE/WS parsers. `httparse` is fuzzed; the rest is not.
- **`estimate_messages` only handles `messages`/`tools`/`system`.** If the upstream uses a
  different request shape (e.g., Responses API `input`), the estimate silently returns 0. The
  header claims "same result as kikolib.tokens.estimate_messages"; verify that claim against the
  current kikolib.

---

## 5. Test gaps that matter

1. **No S08 test** (`next_line` / `next_event`), and no Python method exposing it.
2. **No long-stream test** that would catch C4 (total timeout).
3. **No unmasked-WebSocket / fragmented-control / protocol-error tests** for C3.
4. **No invalid `Content-Length` / duplicate CL / pipelining test** for C5.
5. **No client-disconnect-during-stream test** that checks upstream cancellation and memory
   growth for C2.
6. **No 64-concurrent-stream test**; budget only covers 20.
7. **No invalid-UTF-8 test** for `kk_tokens_estimate_text` (C1).
8. **No real service-manager test** for systemd/launchd/rc.d.
9. **No Rust test in CI** (M11).
10. **No fuzz/property tests** for SSE/WS/HTTP parsers.

---

## 6. Suggested fix order

If the goal is "production-ready local gateway":

1. **C1** — remove the UB; small and unambiguous.
2. **C2** — cancellation/backpressure for upstream responses; the most important architectural
   fix for long-lived SSE.
3. **C4** — separate total timeout from idle timeout; otherwise long streams break.
4. **C5** — reject invalid/ambiguous `Content-Length` and `Transfer-Encoding`.
5. **C3** — tighten WebSocket protocol handling.
6. **C6** — remove the 100 ms pool sleep.
7. **C8** — fix the WebSocket handle leak.
8. **C9/C10** — make retry idempotency and streaming cleanup explicit.
9. **M11** — put Rust tests in CI.
10. **M10** — fix the stale status docs.
11. **C7** — either wire S08 into Python or delete the unused ABI.
12. Remaining medium/low items.

---

## 7. Verdict

**As an engineering kit and a local gateway: good.** The design is coherent, the Rust/Python
split is clear, the FFI is defensive, the tests exist and pass, and the budgets are measured.
This is well above a typical prototype.

**As a production HTTP/WebSocket proxy: not yet.** The blockers are concrete: one UB path, no
upstream cancellation for dropped streams, a total timeout that kills long SSE, incomplete
WebSocket protocol handling, and HTTP parsing edge cases that matter behind a proxy. The process
also has a gap: Rust is not in CI, and the "no code yet" docs are stale.

The most accurate summary is: **good bones, good discipline, small core, but it needs a hardening
pass before it should be trusted with arbitrary clients, long streams or a public bind address.**

---

## Appendix — commands used

```bash
cd /tmp/opencode/kiko/rust

cargo test --offline
cargo build --release --offline
python3 -m unittest discover -s tests/py -t tests/py

cargo clippy --offline --all-targets
cargo fmt --check

for f in tests/curl/s0*.sh tests/curl/s1[0-2].sh; do bash "$f"; done
bash tests/curl/s13.sh
bash tests/curl/s14.sh

bash tests/budget.sh
```

No source code was modified. This review file is the only addition.
