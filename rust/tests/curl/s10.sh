#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
. "$(dirname "$0")/lib.sh"
start_mock
start_py tests/curl/s10_app.py "$MOCK" "$KEY"

out="$(curl -sS "$APP/flaky")"
expect_contains "$out" '"ok":true' "flaky retried to success"
echo "s10 ok"
