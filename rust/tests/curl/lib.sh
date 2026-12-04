#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Helpers for the curl checks tests/curl/sNN.sh. PART OF THE KIT: coders source it, never change it.
# A check script does:   . "$(dirname "$0")/lib.sh"; start_mock; start_py tests/curl/sNN_app.py; expect_eq ...
# Every started process is killed on exit. Run from the repo folder (the gate does). No internet: loopback only.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
KEY="test-key-canary-0001"
AUTH="Authorization: Bearer $KEY"
export KIKO_KERNEL_LIB="${KIKO_KERNEL_LIB:-$ROOT/target/release/libkiko_kernel.so}"
export PYTHONPATH="$ROOT/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
_PIDS=()
_TMP="$(mktemp -d)"
trap 'for p in "${_PIDS[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null; done; rm -rf "$_TMP"' EXIT

fail() { echo "CURL CHECK FAIL ($(basename "$0")): $*" >&2; exit 1; }

# _start NAME CMD... : run CMD in the background; wait (10 s) for a stdout line "... listening on HOST:PORT";
# print http://HOST:PORT.
_start() {
  local name="$1" out i addr; shift
  out="$_TMP/$name.out"
  "$@" > "$out" 2> "$_TMP/$name.err" &
  _PIDS+=("$!")
  for i in $(seq 1 100); do
    addr="$(grep -m1 -oE 'listening on [0-9.]+:[0-9]+' "$out" 2>/dev/null | awk '{print $3}' || true)"
    if [ -n "$addr" ]; then echo "http://$addr"; return 0; fi
    sleep 0.1
  done
  fail "$name did not print 'listening on HOST:PORT' within 10 s; stderr: $(tail -n 5 "$_TMP/$name.err")"
}

start_mock() { MOCK="$(_start mock python3 -u tests/mock_upstream.py)"; export MOCK; }
# start_py SCRIPT [ARGS...]: a Python program using the kernel; it must print "... listening on HOST:PORT".
start_py()   { APP="$(_start app python3 -u "$@")"; export APP; }
# Text the started app wrote to stderr (e.g. to prove a secret is NOT in its logs).
app_stderr() { cat "$_TMP/app.err"; }

expect_eq()       { [ "$1" = "$2" ] || fail "${3:-value}: expected [$2], got [$1]"; }
expect_contains() { case "$1" in *"$2"*) ;; *) fail "${3:-text}: [$2] not in [$(printf '%.300s' "$1")]";; esac; }
expect_absent()   { case "$1" in *"$2"*) fail "${3:-text}: [$2] must not appear";; esac; }
