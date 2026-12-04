#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
#
# curl check for S02: mock echo confirms auth is present but the canary key is never reflected.

. "$(dirname "$0")/lib.sh"

start_mock

resp="$(curl -sS -H "$AUTH" -H 'Content-Type: application/json' --data '{"ping":1}' "$MOCK/mock/echo")"
expect_contains "$resp" '"authorization":"present"' "echo shows auth present"
expect_contains "$resp" '"/mock/echo"' "echo path"

# The canary key must never appear in the echo response.
if printf '%s' "$resp" | grep -Fq "$KEY"; then
  fail "canary key leaked in /mock/echo response"
fi

echo "s02 ok"
