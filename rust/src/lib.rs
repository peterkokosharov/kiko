// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! kiko-kernel: the system core of the kiko gateway, built as a shared library that Python loads with ctypes.
//!
//! What and why: the hot path of the gateway (HTTP server, upstream client, SSE, retry, WebSocket, token
//! estimate) moves from Python (kikolib) into Rust for speed and steady memory; configuration and the app stay
//! in Python. The only door between the two is the C ABI in `include/kiko_kernel.h`, implemented in `src/ffi/`.

// The ffi module contains the C ABI exports. It is the only module allowed to use unsafe code.
/// Upstream HTTP client.
pub mod client;
/// Event/log queue used by the kernel and polled by Python.
pub mod events;
pub mod ffi;
/// Retry policy.
pub mod retry;
/// HTTP server used by the gateway.
pub mod server;
/// SSE encode/parser.
pub mod sse;
/// Token estimate fallback.
pub mod tokens;
/// One curl transfer (thread body, callbacks).
pub mod transfer;
/// WebSocket.
pub mod ws;

/// The crate version; also returned by `kk_version()` and sent upstream as `User-Agent: kiko-kernel/<VERSION>`.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
