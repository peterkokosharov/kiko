#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S02 - upstream client: proxy, retry, replay, trailers (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S02: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S02 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S02.1: HTTPS request through a local CONNECT proxy (`tests/support/connect_proxy.py`, stdlib) to a local TLS
#       mock serving `tests/golden/tls/server.pem` (client CA = `tests/golden/tls/test-ca.pem`): status = final
#       status, no header from the CONNECT block, body complete
#   S02.2: every row of `tests/golden/retry_rules.json` `rows`: `kk_http_send` with its `params` returns
#       `send_returns`, `*attempts == attempts_out`, mock `/mock/stats` requests == `mock_requests`
#   S02.3: retryable 503 whose body is (a) 50 MB trickled slowly (1 KiB per 50 ms) and (b) an endless chunked
#       stream: the retry happens without reading the body: `/mock/stats` reports bytes sent on the first
#       connection < 1 MiB, that connection closed < 1 s after its head was sent, the whole call < 2 s
#   S02.4: POST body replay: the mock closes the first keep-alive connection after the request; the second try
#       sends the full body (mock `/mock/echo` sees the full `body_len` twice)
#   S02.5: chunked response with trailers: header count equals the head's headers only
#   S02.6: `kk_resp_read(cap=0)` and `buf=NULL` -> `KK_EINVAL`; the next normal read still returns the whole body
#   S02.7: every row of `tests/golden/retry_rules.json` `retry_after` (1e300, -1, NaN, inf, year 9999, ...):
#       attempts and mock counts as listed, each call returns within its `max_call_ms`
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g02.sh"
exit 1
