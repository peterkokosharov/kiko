<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/src/server

The kernel's HTTP/1.1 server (safe Rust).

| File | What |
|---|---|
| `mod.rs` | accepts TCP connections, parses requests, hands them to Python through the C ABI (unanswered = 500); limits |
| `conn.rs` | per-connection handling (keep-alive, close) |
| `http.rs` | tiny HTTP/1.1 request parsing and response helpers |

Test: Python tests `../../tests/py/test_s03_server.py`, `test_s04_limits.py`, `test_s05_stream.py`,
`test_s16_server_fixes.py` and curl scripts `../../tests/curl/s03.sh`-`s05.sh` (need a built library; not verified).
Red = start with the first failing test's step file. State: [STATUS.md](STATUS.md).
