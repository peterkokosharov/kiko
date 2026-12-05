#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S01 - audit close + open review items (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S01 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S01.1: raw-socket WS client sends an unmasked text frame -> server answers close frame code 1002
#   S01.2: raw-socket WS ping with 126-byte payload -> close 1002; fragmented ping (FIN=0) -> close 1002
#   S01.3: `curl` request with both `Transfer-Encoding: chunked` and `Content-Length` -> HTTP 400
#   S01.4: Python: `kk_events_next(NULL)` with one event queued returns `KK_EINVAL`; the event is still there
#   S01.5: `kk_req_respond` with an invalid header name -> error, and a second valid respond still works
#   S01.6: HTTPS request through a local CONNECT proxy (stdlib test helper `tests/lib/connect_proxy.py`) to a local TLS mock: status = final status, no header from the CONNECT block, body complete
#   S01.7: POST retry table `tests/data/retry_rules.json` matches `/mock/stats` request counts for every row (429, 502, 503, 504, 529, 500, 408, connect refused, read timeout, drop after head)
#   S01.8: retryable response with a 50 MB body: the retry happens without reading the body (time < 2 s)
#   S01.9: POST body replay after a closed keep-alive connection: mock sees full `body_len` twice
#   S01.10: chunked response with trailers: header count equals the head's headers only
#   S01.11: gateway SSE error with a real newline -> one event, one `data:` line, valid JSON
#   S01.12: every function in `src/ws.rs` <= 60 lines (count from `fn` to its closing brace)
#   S01.13: `kk_resp_read(cap=0)` -> `KK_EINVAL`; the next normal read still returns the body
#   S01.14: `docs/SIZE.md` limit column equals `budgets.toml` (script compares the numbers)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g01.sh"
exit 1
