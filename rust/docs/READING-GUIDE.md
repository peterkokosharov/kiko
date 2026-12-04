<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# READING GUIDE - the order to read kiko-kernel in

For a reader who knows C, Python and many other languages, but not Rust. Each file starts with "what and why";
Rust idioms are explained in a one-line comment the first time a file uses them. Files appear as the steps land.

1. `docs/PLAN.md` sections 1-4 - what the kernel is, what stays in Python, the picture of threads and handles.
2. `include/kiko_kernel.h` - the contract in plain C. Read it like any C API: handles, status codes, ownership.
3. `src/lib.rs` - the module list: the table of contents of the Rust side.
4. `src/ffi/mod.rs` - the door between C and Rust: the panic guard, the last-error slot, pointer checks. This
   is the only place with `unsafe`; each block says in `// SAFETY:` why it is sound. Learn here: raw pointers,
   `Box` (owned heap value) turned into a handle and back, `catch_unwind`.
5. `python/kikokernel/_ffi.py` then `python/kikokernel/__init__.py` - the same contract seen from ctypes, then the
   Python API on top. Compare one function in all three (header, ffi, wrapper) - e.g. `kk_selftest`.
6. `src/events.rs` - a small bounded queue with `Mutex` + `Condvar`: Rust's way of sharing data between threads
   (`Arc` = shared ownership, `Mutex` = the lock that owns the data it protects).
7. `src/server/` - the HTTP server: listener, one thread per connection, parsing with `httparse`, the request
   queue, streaming. Learn here: `Result` and the `?` operator (early return on error), `match`, borrowing (`&`).
8. `src/sse.rs` - a pure encoder and parser: the easiest file to compare with Python's `kikolib/sse.py`.
9. `src/client/` - the upstream client on libcurl: a transfer thread, a bounded channel between it and the reader,
   the pool of idle handles. Learn here: moving values into threads (`move` closures), channels.
10. `src/retry.rs` - the retry loop; compare with `kikolib/retry.py` line by line.
11. `src/tokens.rs` - a JSON walk with `serde_json::Value`; compare with `kikolib/tokens.py`.
12. `src/ws.rs` - WebSocket frames: bit masks and byte slices.
13. `python/kikokernel/gateway.py` - the app that ties it together; then `service/` - how it runs as a service.
14. Tests last: `tests/py/` shows how Python uses each function; `tests/curl/` shows the outside view.

Tip: `cargo doc --open` (on the home box) renders every `///` comment as browsable pages.
