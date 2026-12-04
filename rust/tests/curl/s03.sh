#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
#
# curl check for S03: basic HTTP server via kernel + Python app.

. "$(dirname "$0")/lib.sh"

start_py tests/curl/s03_app.py

# /health
health="$(curl -sS "$APP/health")"
expect_eq "$health" '{"status":"ok"}' "health body"

# header checks
headers="$(curl -si "$APP/health")"
expect_contains "$headers" "HTTP/1.1 200" "http version"
expect_contains "$headers" "Content-Length:" "content-length"

# 100KB binary round-trip
dd if=/dev/urandom of="$_TMP/body.bin" bs=1024 count=100 status=none
curl -sS --data-binary @"$_TMP/body.bin" -H 'Content-Type: application/octet-stream' "$APP/echo" -o "$_TMP/out.bin"
cmp "$_TMP/body.bin" "$_TMP/out.bin" || fail "100KB body round-trip mismatch"

echo "s03 ok"
