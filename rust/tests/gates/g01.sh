#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S01 - server, WebSocket, HTTP + audit table (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S01: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S01 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S01.1: raw-socket WS client sends an unmasked text frame -> server answers close frame code 1002
#   S01.2: raw-socket WS ping with 126-byte payload -> close 1002; fragmented ping (FIN=0) -> close 1002
#   S01.3: `curl` request with both `Transfer-Encoding: chunked` and `Content-Length` -> HTTP 400
#   S01.4: Python: `kk_events_next(NULL)` with one event queued returns `KK_EINVAL`; the event is still there
#   S01.5: `kk_req_respond` with an invalid header name -> error, and a second valid respond still works
#   S01.6: (kit) `check_audit.py --step S01`: every finding has exactly one row; fixed rows name a commit that is
#       an ancestor of HEAD and a test that exists
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g01.sh"
exit 1
