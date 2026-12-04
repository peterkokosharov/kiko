#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
#
# curl check for S04: limits, 1.0 close, keep-alive reuse.

. "$(dirname "$0")/lib.sh"

start_py tests/curl/s03_app.py

# 413 for body larger than max (default 32MiB)
dd if=/dev/zero of="$_TMP/big.bin" bs=1M count=33 status=none
code="$(curl -sS -o /dev/null -w '%{http_code}' --data-binary @"$_TMP/big.bin" -H 'Content-Type: application/octet-stream' "$APP/echo")"
expect_eq "$code" "413" "33MiB -> 413"

# 411 for chunked transfer encoding
code2="$(curl -sS -o /dev/null -w '%{http_code}' -H 'Transfer-Encoding: chunked' -d 'hello' "$APP/echo")"
expect_eq "$code2" "411" "chunked -> 411"

# HTTP/1.0 gets Connection: close
headers="$(curl -si --http1.0 "$APP/health")"
expect_contains "$headers" "Connection: close" "http1.0 connection close"

# keep-alive reuse: two URLs in one curl = second request makes no new connection
conns="$(curl -sS -o /dev/null -o /dev/null -w '%{num_connects}\n' "$APP/health" "$APP/health" | tail -n1)"
expect_eq "$conns" "0" "keep-alive reused connection"

echo "s04 ok"
