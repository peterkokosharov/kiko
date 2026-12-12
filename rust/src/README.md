<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/src

The Rust crate `kiko-kernel` (`../Cargo.toml`: cdylib + rlib; deps httparse, curl without default features,
serde_json). Safe Rust except `ffi/`.

| Path | What |
|---|---|
| `lib.rs` | module list and crate docs |
| `server/` | HTTP/1.1 server (`conn.rs`, `http.rs`, `mod.rs`) |
| `client.rs`, `transfer.rs` | upstream client and pool over system libcurl; request/response transfer |
| `sse.rs`, `retry.rs`, `tokens.rs`, `ws.rs`, `events.rs` | SSE parse/encode, retry rules, token estimate, WebSocket, event queue |
| `ffi/` | the only `unsafe` code: the C ABI of `../include/kiko_kernel.h` |

Build and test (not verified: no Rust toolchain on this machine): `cargo build --release`, `cargo clippy`,
`cargo test` (unit tests in `events.rs`, `retry.rs`, `ffi/mod.rs`), then the Python tests in `../tests/py`.
Green = no error, no new clippy warning, tests pass. Red = read the first compiler error; if `ffi/` changed, compare
with the header. Reading order: `../docs/READING-GUIDE.md`. State: [STATUS.md](STATUS.md).
