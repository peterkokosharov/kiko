#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The only way a step gate (tests/gates/gNN.sh) may print "OK: <id>". KIT-OWNED; the implementer never edits it.
# What and why: an implementer once printed "verified" for checks that did not run. Here the OK line is printed by
# this function and only when the command really exited 0; check_rules.py (rule G1) makes the literal "OK:" in a
# gNN.sh RED, so a gate cannot echo it by hand.
# Usage in gNN.sh (after "set -euo pipefail"):
#   source "$(dirname "${BASH_SOURCE[0]}")/../lib/check.sh"
#   check S01.3 -- bash tests/support/te_cl.sh          # prints "OK: S01.3" only if the command exits 0
#   check_done                                          # last line: exits 1 if any check failed
# A failed check prints "FAIL: <id> (exit N)" and the command's last 20 output lines, and the gate goes on to the
# next check (so one run shows every failure); check_done then exits 1. The command's own output is indented with
# "  | ", so no line it prints can look like an OK line of another id.
_check_failed=0
_check_seen=" "

check() {
  local id="$1" rc out
  [[ "$id" =~ ^S[0-9][0-9]\.[0-9]+$ ]] || { echo "FAIL: check: bad id '$id'"; _check_failed=1; return 0; }
  [ "${2:-}" = "--" ] || { echo "FAIL: $id: usage: check <ID> -- <command...>"; _check_failed=1; return 0; }
  case "$_check_seen" in *" $id "*) echo "FAIL: $id: checked twice"; _check_failed=1; return 0 ;; esac
  _check_seen="$_check_seen$id "
  shift 2
  [ "$#" -gt 0 ] || { echo "FAIL: $id: no command"; _check_failed=1; return 0; }
  out="$(mktemp)"
  set +e
  ( set -euo pipefail; "$@" ) > "$out" 2>&1
  rc=$?
  set -e
  if [ "$rc" -eq 0 ]; then
    sed 's/^/  | /' "$out"
    printf 'OK: %s\n' "$id"
  else
    tail -n 20 "$out" | sed 's/^/  | /'
    printf 'FAIL: %s (exit %s)\n' "$id" "$rc"
    _check_failed=1
  fi
  rm -f "$out"
  return 0
}

check_done() {
  if [ "$_check_failed" != 0 ]; then echo "CHECKS: FAILED"; exit 1; fi
  echo "CHECKS: DONE"
}
