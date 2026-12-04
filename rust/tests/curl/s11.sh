#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
. "$(dirname "$0")/lib.sh"
start_py tests/curl/s11_app.py
# use a golden body
body='{"messages":[{"role":"user","content":"hi"}]}'
# expected from golden: tokens 5
got="$(curl -sS --data-binary "$body" "$APP/count")"
expect_contains "$got" '"tokens":5' "golden body tokens"
echo "s11 ok"
