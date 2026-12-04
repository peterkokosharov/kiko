// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: claude-opus-5-5

//! kiko-kernel: the system core of the kiko gateway, built as a shared library that Python loads with ctypes.
//!
//! What and why: the hot path of the gateway (HTTP server, upstream client, SSE, retry, WebSocket, token
//! estimate) moves from Python (kikolib) into Rust for speed and steady memory; configuration and the app stay
//! in Python. The only door between the two is the C ABI in `include/kiko_kernel.h`, implemented in `src/ffi/`.
//!
//! Empty on purpose: step S01 (docs/PLAN.md section 10) adds the first modules.

/// The crate version; also returned by `kk_version()` and sent upstream as `User-Agent: kiko-kernel/<VERSION>`.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
