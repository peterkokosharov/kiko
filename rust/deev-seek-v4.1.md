# kiko-kernel Rust core — read-only audit

**Subject:** `kiko/rust` (`kiko-kernel` 0.1.0), commit `7a3c623` (branch `main`).
**Date:** 2026-12-05
**Mode:** static review only. Per instruction I did **not** build, run tests, or modify anything. Findings are from reading `src/`, `include/kiko_kernel.h`, `python/kikokernel/`, and `docs/`.
**Companion docs read:** `RULES.md`, `PLAN.md`, `SIZE.md`, `WORKLOG.md`, `clippy.toml`, `Cargo.toml`.

---

## 1. Verdict

This is a disciplined, unusually honest Rust core. The architecture matches the stated philosophy: a thin C ABI, `unsafe` confined to `src/ffi/`, a single panic guard, system libcurl, no bundled TLS, small binary (719 K), low idle RSS (~24 MB). Files are small, names are clear, and the comments explain *why* rather than *what*. The choice to keep orchestration in Python and move only the hot path into Rust is correct for this project.

The problems are not architectural. They cluster in four places:

1. **One real UB in the ABI** (`kk_tokens_estimate_text`) that is trivial to remove.
2. **Backpressure is defeated** by an unbounded queue between the libcurl pump thread and the `Response` consumer; freeing a response does not cancel the transfer.
3. **WebSocket framing is not a resumable state machine**, so a mid-frame timeout corrupts the session and surfaces as a fatal `KK_ELOST`.
4. **HTTP/WS edge validation is permissive** (Content-Length, control frames, masking, close frames), which is acceptable for a localhost gateway but is exactly the kind of thing that becomes a bug report later.

None of these require redesign. They are 1–2 line fixes plus one small refactor of the response path.

**Severity summary**

| # | Severity | Area | One line |
|---|---|---|---|
| F1 | High | FFI / tokens | `from_utf8_unchecked` on caller bytes = UB |
| F2 | High | client / streaming | unbounded pump queue; no cancellation on free |
| F3 | Medium-High | WS | mid-frame timeout loses state and kills the session |
| F4 | Medium | FFI / WS | all `ws_accept` failures collapse to `KK_EINVAL` |
| F5 | Medium | HTTP parser | malformed/duplicate `Content-Length`, wrong 411 for chunked |
| F6 | Medium | WS | control-frame / masking / close-frame validation gaps |
| F7 | Medium | WS / ABI | `kk_ws_close` does not wait as the header promises |
| F8 | Medium | retry | `Retry-After` overflow can hang a retry loop |
| F9 | Low | retry | jitter from `subsec_nanos` is correlated and non-uniform |
| F10 | Low | retry | only IMF-fixdate accepted for `Retry-After` dates |
| F11 | Low | FFI | four exports bypass `guard()` (RULES §8) |
| F12 | Low | client | 100 ms spin per pool miss |
| F13 | Nit | HTTP | JSON built by string interpolation (latent injection) |
| F14 | Nit | ABI | output `kk_str` lifetimes are fragile for C callers |

---

## 2. What is genuinely good

- **FFI discipline.** `unsafe` only in `src/ffi/`; `unsafe_code = "deny"` everywhere else; `#![allow(unsafe_code)]` only in `ffi/mod.rs`. Every non-trivial export goes through `guard()` with `catch_unwind` → `KK_EPANIC`. Thread-local `LAST_ERROR` is the right choice: no cross-thread locking, no leaking one request's error into another.
- **Secrets discipline.** Error messages use host only, never URL path/query, headers, or bodies (`map_err` in `client.rs`). The header states this as a contract and the code mostly honors it.
- **Bounded where it matters.** `events` queue is capped at 1024 and drops oldest; the server request queue is capped by `queue_len`; bodies/headers/frames have size limits; sockets have timeouts. The one exception is F2.
- **Dependency minimalism.** `httparse`, `curl` (system, `default-features = false`), `serde_json`. No async runtime, no TLS stack, no `tokio`. This is the correct shape for a 700 K gateway core.
- **Test matrix is real.** Rust unit tests, Python ctypes acceptance tests, curl end-to-end scripts, golden files, and a budget script. I did not run them, but the *shape* is better than most projects this size.
- **Readable-for-learning code.** The "explain the idiom once per file" rule is followed in the files I read, which is rare and valuable for a solo owner learning Rust.

---

## 3. Findings

### F1 — High — UB in `kk_tokens_estimate_text`

**Where:** `src/ffi/tokens.rs:3-11`

```rust
pub unsafe extern "C" fn kk_tokens_estimate_text(text: KkStr) -> u64 {
    let s = if text.ptr.is_null() || text.len == 0 {
        ""
    } else {
        unsafe { std::str::from_utf8_unchecked(std::slice::from_raw_parts(text.ptr, text.len)) }
    };
    crate::tokens::estimate_text(s)
}
```

**Why it matters.** `kk_str` is defined as "UTF-8 bytes + length" (`include/kiko_kernel.h:17`), and the general ABI rule says bad UTF-8 is `KK_EINVAL` (`include/kiko_kernel.h:43`). But this function has no status return, so a C caller cannot be told "bad input", and `from_utf8_unchecked` turns a contract violation into undefined behavior instead of a clean rejection. The Python wrapper always passes valid UTF-8, so this is not reachable from Python today — but the whole point of the C ABI is that it is the contract, and the contract should not be able to invoke UB.

The irony is that the callee does not need a `&str` at all: `estimate_text` only uses `text.as_bytes().len()`. The unsafe conversion buys nothing.

**Fix.** Change `estimate_text` to take `&[u8]` (or add a byte-length entry point), and delete the `from_utf8_unchecked`. If you want to keep the `&str` API, use `std::str::from_utf8(...).map_err(|_| KK_EINVAL)` and give the function a status code — but that is an ABI change, so the byte-slice fix is cheaper and keeps the header stable.

---

### F2 — High — Unbounded pump queue defeats backpressure; `kk_resp_free` does not cancel

**Where:** `src/client.rs:46` (`struct Response`), `src/client.rs:167-205` (`send`), `src/ffi/client.rs:243` (`kk_resp_free`).

`send()` creates:

```rust
let state = Arc::new((Mutex::new(State { q: VecDeque::new(), closed: false }), Condvar::new()));
```

The transfer thread sends chunks into a **bounded** `sync_channel(8)`, but a separate pump thread drains that channel into `q`, which has **no cap**. So the bounded channel never applies backpressure to libcurl: the pump can always accept, and `q` grows for as long as the consumer is slower than the upstream. `Response::read` / `next_line` / `next_event` pull from `q` at the consumer's pace.

Two consequences:

1. **A slow or paused Python reader grows RSS without bound.** This directly contradicts `PLAN.md` S08 ("streaming upstream … backpressure") and `RULES.md` §9 ("every queue and channel is bounded").
2. **Freeing a `Response` mid-stream does not stop the transfer.** `kk_resp_free` drops the `Response` (and its `state` Arc), but the transfer thread still owns the `Easy` handle and the pump thread still owns the receiver. The pump keeps draining into a queue nobody reads, so the transfer runs to completion (or forever, for an endless SSE stream). The libcurl connection is not returned to the pool until the upstream ends. There is no cancellation flag and no `Drop` for `Response`.

**Fix.** Two small changes:

- Cap `State.q` (e.g. 8–16 chunks) and make `push` block or mark `closed` when full. That restores real backpressure.
- Add an `abort: Arc<AtomicBool>` set by `Response::drop`/`kk_resp_free`; check it in the write callback and return an error from the callback to abort the transfer. libcurl's `progress_function` (or `easy.unpause`/`signal`) is the portable way to interrupt. At minimum, have `Drop` set `closed` and stop the pump from growing the queue.

Note: the 100 ms `wait_timeout` polling in `wait_for_head`/`read_byte_chunk` is fine once the queue is bounded; the condvar already wakes readers.

---

### F3 — Medium-High — WebSocket mid-frame timeout loses state and kills the session

**Where:** `src/ws.rs:58-107` (`read_frame`), `src/ws.rs:155-190` (`recv`), `src/ffi/ws.rs` (`kk_ws_recv` error mapping).

`read_exact_or_timeout` treats a timeout as `Ok(false)` **only for the first byte** of the 2-byte frame header. Every subsequent read (second header byte, extended length, mask, payload) uses `read_exact`, which returns `WouldBlock`/`TimedOut` as an `Err`. `recv` maps any non-EOF error to `Err(e)`, and the FFI layer maps that to `KK_ELOST` (`-6`).

So a client that sends one byte of a frame and then pauses longer than the read timeout:

- loses the partially consumed frame (no buffer, no state),
- returns a fatal-looking error to Python,
- leaves the stream in an undefined position.

The same happens if the timeout fires between the header and the payload of a large frame. For a gateway that will hold long-lived streaming sockets, this is the wrong failure mode: a slow client should yield `KK_TIMEOUT` and be retried, not `KK_ELOST` and be torn down.

**Fix.** Make the reader a small state machine with a persistent buffer: append whatever arrives, return `Timeout` if no complete frame is available yet, and only error on real EOF/IO. Alternatively, set the read timeout once for the whole frame and treat `WouldBlock`/`TimedOut` at *any* point in `read_frame` as `Recv::Timeout`, keeping the already-read prefix. The former is cleaner; the latter is a 3-line change but still loses the prefix unless you buffer it.

---

### F4 — Medium — `kk_req_ws_accept` collapses every failure into `KK_EINVAL`

**Where:** `src/ffi/ws.rs:35-39`; `src/server/mod.rs:178-237`.

`ws_accept()` returns `Err(InvalidInput)` for a bad upgrade (after writing 400/426) **and** propagates `?` IO errors from the 101 `write_all`/`flush`. The FFI maps both to `KK_EINVAL`. That means:

- "the client sent junk" (expected, already answered) and
- "the socket died during the handshake" (operational failure)

are indistinguishable to the caller. `KK_EINVAL` also does not tell Python whether a response was already sent.

Worse, on the `write_all`/`flush` failure path (`server/mod.rs:227-228`), `answered` is still `false` and the stream is still owned by the request, so a later `kk_req_free` can try to send a 500 on a half-upgraded socket.

**Fix.** Set `answered = true` and take the stream before the 101 write (or on its error path), and return a distinct code (`KK_ECLOSED` or `KK_EIO`) for IO failures. Keep `KK_EINVAL` only for the "bad upgrade, 400/426 already sent" case.

---

### F5 — Medium — HTTP request framing is permissive

**Where:** `src/server/http.rs:118-142`, `src/server/http.rs:76-98`.

Three issues in one place:

1. `content_length = value.trim().parse::<usize>().unwrap_or(0)` (`:124`). A malformed `Content-Length: abc` silently becomes 0. The request is then treated as bodyless; the real body bytes are read into `buf` by `read_headers` and dropped by `read_body` (`already[..0]`), desynchronizing keep-alive. This is not request smuggling (the leftover is discarded, not parsed as the next request), but it produces a confusing 400 on the *next* request and wastes work.
2. Duplicate `Content-Length` headers are not rejected; the last one wins. Conflicting values should be a 400.
3. `Transfer-Encoding: chunked` is rejected with **411 Length Required** (`:133-137`). 411 means "you must send a length"; the correct code for "I don't implement this transfer coding" is **501 Not Implemented** (or 400). A proxy or client will misread 411.

Also, bytes read past the header/body boundary are simply discarded, so pipelined requests are not supported. That is acceptable, but it should be explicit: either close the connection when `buf.len() > hend + content_length`, or implement a small leftover buffer.

**Fix.** Parse with `str::parse` and return 400 on error; reject a second `Content-Length` or a mismatch; return 501 for chunked; and either buffer leftover bytes or force `Connection: close` when they exist.

---

### F6 — Medium — WebSocket protocol validation gaps

**Where:** `src/ws.rs:58-107` (`read_frame`), `src/ws.rs:108-152` (`handle_data`), `src/ws.rs:215-225` (`parse_close`).

- **Control frames are not limited to 125 bytes.** `read_frame` enforces `max_frame` (default 1 MiB) for every opcode, including ping/pong/close. RFC 6455 §5.5 requires control payloads ≤ 125 bytes and FIN=1.
- **Fragmented control frames are accepted.** `fin` is parsed but not checked for opcodes 0x8–0xA.
- **Unmasked client frames are accepted.** `masked` is optional (`if masked { ... }`). A server must reject client→server frames with MASK=0 (protocol error 1002).
- **`parse_close` accepts a 1-byte payload as code 1000.** RFC 6455 §5.5.1 says a 1-byte close payload is invalid; it should be 1002. Close codes are also not range-checked, and the reason is decoded with `from_utf8_lossy` instead of being validated (1007 on invalid UTF-8).
- **A new data frame during fragmentation overwrites the buffer.** In `handle_data`, opcode 0x1/0x2 with `fin == false` sets `self.frag_kind`/`self.frag_buf` unconditionally. If a peer starts a second fragmented message before finishing the first, the first is silently lost. RFC 6455 requires 1002.

These are compliance/robustness issues, not remote-memory-safety issues. For a localhost gateway with trusted clients they are low practical risk; for a public-facing one they matter.

**Fix.** Enforce `opcode >= 0x8 ⇒ fin && len <= 125`; require `masked` for client frames; validate close length/code/UTF-8; reject a new data frame while `frag_kind.is_some()`.

---

### F7 — Medium — `kk_ws_close` does not honor the documented "wait ≤ 3 s"

**Where:** `include/kiko_kernel.h:233`; `src/ffi/ws.rs` (`kk_ws_close`); `src/ws.rs:197-203` (`send_close`).

The header promises: "sends Close, waits <= 3 s". The implementation calls `send_close`, which does `let _ = self.send_frame(...)` and always returns `Ok(())`; `kk_ws_close` then returns `KK_OK` unconditionally. It does not wait for the peer's close, and it cannot report a write failure.

**Fix.** Either implement the wait (read until close/EOF with a 3 s deadline) or change the header to match the implementation. Given the header is "the contract", implementing the wait is the honest choice; at minimum, propagate `send_frame`'s error and return `KK_ECLOSED` when the peer is gone.

---

### F8 — Medium — `Retry-After` overflow can hang a retry loop

**Where:** `src/ffi/client.rs:112-121` (`resp_retry_delay_ms`), `:156-167` (budget check), `:97-110` (`sleep_with_pings`).

`parse_retry_after` accepts any finite `f64`, and the caller does `(secs * 1000.0) as u64`. For a huge value (e.g. `Retry-After: 1e300`) this saturates to `u64::MAX`. The budget check is:

```rust
if elapsed >= pol.budget_ms as u64 || elapsed + delay_ms > pol.budget_ms as u64 { ... }
```

`elapsed + delay_ms` **overflows** in release (wrapping, since `overflow-checks` is off by default), so the sum can wrap to a small number and pass the budget test. Then `sleep_with_pings(u64::MAX, ...)` sleeps in `ping_interval_ms` slices essentially forever. A broken or hostile upstream can therefore turn one request into a permanent thread.

**Fix.** Clamp `delay_ms` to the remaining budget with `saturating_sub` before comparing/sleeping, and use `checked_add`/`saturating_add` for the budget arithmetic. Also cap the accepted `Retry-After` (e.g. 1 hour) and reject non-finite/negative values early.

---

### F9 — Low — Jitter is not random enough

**Where:** `src/retry.rs` (full-jitter block, ~`:110-125`).

```rust
let nanos = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().subsec_nanos();
nanos % (delay + 1)
```

`subsec_nanos` is correlated across threads and across closely spaced calls, so "full jitter" is not uniform and can synchronize retries instead of spreading them. This is a thundering-herd concern, not a correctness bug.

**Fix.** Seed a tiny xorshift/PCG once per process (or per thread) and advance it; or hash the thread id + a counter. No new dependency needed.

---

### F10 — Low — Only IMF-fixdate is accepted for `Retry-After`

**Where:** `src/retry.rs:45-75` (`parse_http_date`).

RFC 7231 §7.1.1.1 requires recipients to accept IMF-fixdate, RFC 850, and asctime. This parser accepts only `"Wed, 21 Oct 2015 07:28:00 GMT"`. A server sending an obsolete format is rare, but the fix is small and the spec is explicit.

**Fix.** Add the two legacy formats, or document the limitation in the header.

---

### F11 — Low — Four exports bypass `guard()`

**Where:** `src/ffi/mod.rs` (`kk_abi_version`), `src/ffi/server.rs` (`kk_server_port`), `src/ffi/client.rs` (`kk_resp_status`), `src/ffi/tokens.rs` (`kk_tokens_estimate_text`).

`RULES.md` §8 says "Every exported `extern "C"` function runs its body through the one guard function." Four do not. Three are trivial and cannot panic; the fourth is F1. The invariant is still *true in practice* for the trivial ones, but the rule is stated absolutely, and an auditor will flag it.

**Fix.** Either wrap the three trivial ones (cheap, makes the rule literally true) or amend the rule/header to say "every export that can panic or touch caller data". Do not leave the gap silent.

---

### F12 — Low — 100 ms spin per connection-pool miss

**Where:** `src/client.rs:97-116` (`take_easy`).

On a pool miss, `take_easy` loops 20 times with a 5 ms sleep (100 ms total) hoping a finished request returns an `Easy`. Under load this adds up to 100 ms of latency to every request that arrives when the pool is empty, and it burns a thread doing nothing. The pool is an optimization; creating a fresh `Easy` is cheap.

**Fix.** Try once, then create a new `Easy`. If you want to wait, use a `Condvar` signaled when an `Easy` is returned, with a much shorter timeout.

---

### F13 — Nit — JSON built by string interpolation

**Where:** `src/server/http.rs:39-52` (`error_response`), `:243-249` (`respond_simple`).

```rust
let body = format!("{{\"type\":\"error\",\"error\":{{\"type\":\"api_error\",\"message\":\"{}\"}}}}", msg);
```

Today every caller passes a fixed literal (`"bad request"`, `"server busy"`), so this is not exploitable. But it is a latent injection the moment someone passes an upstream message or a path. The crate already depends on `serde_json`; use it, or add a 5-line `json_escape`.

**Fix.** `serde_json::json!({"type":"error","error":{"type":"api_error","message": msg}}).to_string()`.

---

### F14 — Nit — Output `kk_str` lifetimes are fragile for C callers

**Where:** `src/ffi/server.rs:205-254` (`kk_req_info_get`, `kk_req_header`); contract at `include/kiko_kernel.h:18-19`.

The returned pointers point into the `Request`'s `String`/`Vec` fields. The header says they are valid "until the next call on that handle or its free", which is conservative and safe, but it is an unusual ABI: a C caller that stores `info.path` and then calls `kk_req_header` is technically outside the contract, even though the data is still alive. The Python wrapper copies immediately, so this is fine today.

**Fix.** Either document per-field lifetimes more precisely ("valid until `kk_req_free`") or copy into caller-provided buffers. Not urgent; note it for any future C consumer.

---

## 4. Smaller observations (not findings)

- **Hand-rolled SHA-1/base64** (`src/ws.rs`) is correct for `Sec-WebSocket-Accept` and avoids a dependency. It is not used for security. Acceptable, but keep it tested against the RFC vector (it is: `rfc6455_accept_key`).
- **`Response` has no `Drop`.** Combined with F2 this is the root of the leak; adding `Drop` is the natural place to set the abort flag.
- **`kk_ws_recv` hardcodes `-6`** instead of `KK_ELOST`; a named constant would be clearer and less error-prone.
- **`events` queue** is correctly bounded at 1024 and reports `dropped`; good.
- **`sse::Parser`** follows the spec closely (comment lines, `data` joining, `id` persistence, `event` reset). No issues found.
- **`server::Queue`** uses a `Condvar` correctly and is bounded; good.
- **`map_err`** maps unknown libcurl errors to `-6`; acceptable, but the message is generic. Fine.

---

## 5. Suggested order of work

If the owner wants the smallest set of changes with the highest value:

1. **F1** — delete `from_utf8_unchecked`; make `estimate_text` take `&[u8]`. (minutes)
2. **F2** — cap the pump queue; add an abort flag + `Drop`. (an afternoon; restores the S08 promise)
3. **F3** — buffer partial WS frames; return `Timeout` instead of `ELOST`. (an afternoon; makes streaming robust)
4. **F4 + F7** — fix `ws_accept` error codes and either implement or document the close wait. (small)
5. **F5 + F6** — tighten HTTP/WS validation. (a day; mostly mechanical)
6. **F8** — clamp `Retry-After` and use saturating arithmetic. (small, prevents a nasty hang)
7. **F9–F14** — polish.

---

## 6. What I did not verify

- I did not build or run `cargo test`, the Python suite, the curl scripts, or the budget script. All claims about behavior are from reading the source.
- I did not audit the Python gateway logic (`gateway.py`, `_ffi.py`) beyond the ctypes lifetime/error paths relevant to the ABI.
- I did not review the container/gate scripts or the service files; they are outside the "Rust core" scope.
- Line numbers refer to commit `7a3c623` and may drift.

---

## 7. Bottom line

The core is sound and the philosophy is right: keep Python for orchestration, put the hot path in a small, auditable Rust library, and wrap it in a narrow C ABI. The audit found no architectural mistake and no remotely exploitable memory-safety bug reachable from the Python wrapper. It did find one genuine UB in the ABI, one real backpressure/cancellation hole, and a set of RFC/contract mismatches that are cheap to fix. Fix F1 and F2 first; the rest can be scheduled.
