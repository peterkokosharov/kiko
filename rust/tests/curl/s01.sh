#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
#
# curl check for S01: the mock upstream fixture works. This is the base every later step relies on.
# No kernel server yet; we only confirm the mock is sane.

. "$(dirname "$0")/lib.sh"

start_mock

# /health must be 200 and say ok.
health="$(curl -sS "$MOCK/health")"
expect_contains "$health" '"status":"ok"' "health body"

# /v1/models without key must be 401.
code="$(curl -sS -o /dev/null -w '%{http_code}' "$MOCK/v1/models")"
expect_eq "$code" "401" "models without key"

# /v1/models with key must be 200 and include the test model.
models="$(curl -sS -H "$AUTH" "$MOCK/v1/models")"
expect_contains "$models" '"object":"list"' "models body"
expect_contains "$models" '"id":"mock-small"' "models has test model"

echo "s01 ok"
