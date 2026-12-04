#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
. "$(dirname "$0")/lib.sh"
start_py tests/curl/s12_app.py

# valid upgrade -> 101 with correct accept key
resp="$(curl -si --max-time 2 \
  -H 'Connection: Upgrade' \
  -H 'Upgrade: websocket' \
  -H 'Sec-WebSocket-Version: 13' \
  -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' \
  "$APP/" || true)"
expect_contains "$resp" "101" "websocket upgrade 101"
expect_contains "$resp" "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" "sec-websocket-accept"

# wrong version -> 426
resp2="$(curl -si --max-time 2 \
  -H 'Connection: Upgrade' \
  -H 'Upgrade: websocket' \
  -H 'Sec-WebSocket-Version: 12' \
  -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' \
  "$APP/" || true)"
expect_contains "$resp2" "426" "wrong version gives 426"
echo "s12 ok"
