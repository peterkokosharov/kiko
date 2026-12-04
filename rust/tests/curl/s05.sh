#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
#
# curl check for S05: streaming response.

. "$(dirname "$0")/lib.sh"

start_py tests/curl/s05_app.py

out="$(curl -sN "$APP/stream")"
expect_contains "$out" "event: ping" "ping frame"
expect_contains "$out" 'data: {"type":"ping"}' "ping data"
expect_contains "$out" "data: 1" "data 1"
expect_contains "$out" "data: 2" "data 2"
expect_contains "$out" "data: 3" "data 3"

# order: ping before data 1
python3 - <<'PY2' "$out"
import sys
s = sys.argv[1]
assert s.find("event: ping") < s.find("data: 1")
PY2

echo "s05 ok"
