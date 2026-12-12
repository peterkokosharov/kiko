<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/src/ffi

The C ABI layer of the kernel: the only folder with `unsafe` (one `#![allow(unsafe_code)]` in `mod.rs`; the lints in
`../../Cargo.toml` deny it elsewhere). Implements exactly `../../include/kiko_kernel.h`.

| File | What |
|---|---|
| `mod.rs` | identity/ABI version, last-error, panic guard, shared helpers (has unit tests) |
| `server.rs`, `client.rs` | server and upstream-client functions |
| `sse.rs`, `tokens.rs`, `ws.rs` | SSE, token estimate and WebSocket functions |

Build/test: as in `../README.md` (not verified here). Green = library builds and `../../tests/py/test_s01_abi.py`
passes. Red = a function differs from the header: the header wins. State: [STATUS.md](STATUS.md).
