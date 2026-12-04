#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
. "$(dirname "$0")/lib.sh"
start_mock
# custom app start because it needs args
app_out="$_TMP/app.out"
python3 tests/curl/s07_app.py "$MOCK" "$KEY" > "$app_out" 2> "$_TMP/app.err" &
_PIDS+=("$!")
for _ in $(seq 1 200); do
  if grep -q 'listening on ' "$app_out" 2>/dev/null; then break; fi
  sleep 0.1
done
addr="$(grep -oE 'listening on [^ ]+' "$app_out" | tail -n1 | awk '{print $3}')"
[ -n "$addr" ] || fail "app did not start"
APP="http://$addr"

expected="$(curl -sS -H "$AUTH" "$MOCK/v1/models")"
got="$(curl -sS "$APP/models")"
expect_eq "$got" "$expected" "forwarded /models equals mock"
echo "s07 ok"
