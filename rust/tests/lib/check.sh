#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The only way a step gate (tests/gates/gNN.sh) may print "OK: <id>". KIT-OWNED; the implementer never edits it.
# What and why: an implementer once printed "verified" for checks that did not run, and a red-team of the sibling
# rex kit made checks green with commands that test nothing (`pytest --co`, `bash -n`, `git diff --quiet`,
# `cargo test --no-run`, a script that exits 0) or with a pytest hook that forced exit 0. A red-team of THIS kit
# (2026-12-05) then made checks green with `bash tests/lib/check.sh` (a kit script that runs no test), with a test
# that wrote its own JUnit file and left with os._exit(0), and with a test that patched the in-process runner.
# So a check command is one of a few fixed SHAPES (whitelist), BOUND to the check's own step, validated by the kit's
# check_rules.py (`--check-cmd`, the same code as the static rule G1); this file runs it with the kit's own options;
# a Python run is judged from a JUnit XML file with a fresh random name this file chooses (plus the exit code), a
# cargo run from its "test result:" lines (plus the exit code), and a check that ran no passing test is RED.
# Usage in gNN.sh (exact lines, G1 grammar; see lib-kit/RULES-N.md G1):
#   set -euo pipefail
#   cd "$(git rev-parse --show-toplevel)/rust"
#   source tests/lib/check.sh
#   check S01.4 -- python3 -X dev -W error tests/py/test_g01_events.py   # "OK: S01.4 <token>" only if it passed
#   check_done                                          # last line: exits 1 if any check failed
# Allowed shapes for a check id SNN.k (nothing else; no other option, no wrapper, no env, no absolute binary path;
# every file belongs to step SNN, lib-kit/HANDOFF.md section 2.3):
#   python3 -X dev -W error FILE.py [...]   FILE = an existing tests/py/test_gNN_*.py, a stdlib unittest file. Run as
#       $PY -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml run/junit-<id>-<rand>.xml FILES (a parent that
#       runs the tests in a child process and writes the XML itself; never as a script). check_junit.py gets the
#       sha256 the parent printed on its last line and the named files: every test case must come from them.
#   python3 -X dev -W error -m pytest -q FILE[::NAME] [...]   FILE = an existing tests/py/test_gNN_*.py or
#       ../gateway/tests/kiko/test_gNN_*.py. Run through the same runner: run_unittest.py --pytest FILES; the child
#       calls pytest.main() (-c <kit>/lib-kit/pytest.ini, --rootdir .., --import-mode=append, no cacheprovider, no
#       plugin autoload, no PYTEST_ADDOPTS/PYTEST_PLUGINS) with a kit plugin that sends the plan and every test
#       report as signed records; pytest's own XML is never written or read (round 3: atexit + os._exit(0)).
#     Both runs are killed after [runs] check_timeout_s of lib-kit/budgets.toml (cargo too, via `timeout`, where the
#     system has it; a nested gate is limited by its own checks); a test that leaves a process holding the
#     runner's pipes is RED.
#     Round 4 (mutation gate): a Python check that passed is run again by lib-kit/tools/check_mutants.py against
#     kit-made null mutants (None / zero value / raise) of every product function it covers; any survivor = RED.
#     Both Python shapes need, in the XML (lib-kit/tools/check_junit.py): written by this run (not older than a stamp
#     made before it), real test names, >= 1 passed test case, no failure, error or skip; and exit 0.
#   cargo test [ARGS] --test gNN_NAME [...]   ARGS only from: --release --locked --offline -q --quiet; at least one
#       --test gNN_NAME with an existing tests/gNN_NAME.rs. Needs >= 1 passed, 0 failed, 0 ignored, 0 filtered out
#       in its "test result:" lines, and exit 0 (a test binary prints those lines itself: known limit,
#       lib-kit/HANDOFF.md section 8).
#   bash tests/gates/gNN.sh   no arguments; only once the reviewer froze it (listed in lib-kit/KIT.sha256 with that
#       sha256 now). Kit library scripts (tests/lib/*.sh, tests/curl/lib.sh, lib-kit/**) are never check commands.
# The binary that runs is resolved (readlink -f) and must be a python / cargo (or rustup) / bash binary. $PY is
# $KIKO_PY if set, else python3 from PATH (gate.sh freezes PATH: system dirs first).
# Token: gate.sh hands a random nonce on file descriptor 3; this file reads it once and closes fd 3, so no test
# command can see it. Each OK line carries sha256("<nonce>:<id>")[:16]; gate.sh accepts only OK lines with the
# right token, so a test that appends "OK: S01.2" to the gate output proves nothing. Run by hand (no fd 3) the
# token is "manual" and gate.sh would not accept it.
# A failed check prints "FAIL: <id> (...)", the command's last 20 output lines, and "RED-KIND: <id> <kind> <token>"
# (kind: assert = the named tests ran and failed on assertions; build = a named cargo test target did not compile;
# other = anything else); `gate.sh --expect-red` (a "SNN: tests" commit) accepts only assert/build. The gate goes on
# to the next check (so one run shows every failure); check_done then exits 1. The command's own output is
# indented with "  | ", so no line it prints can look like an OK or RED-KIND line. Commands run with stdin from
# /dev/null.
_check_failed=0
_check_seen=" "
_check_nonce=""
_check_kit="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"     # rust/ of the kit copy holding this file
if { true <&3; } 2> /dev/null; then
  IFS= read -r _check_nonce <&3 || true
  exec 3<&-
fi

_check_token() {
  local h
  if [ -z "$_check_nonce" ]; then echo manual; return; fi
  if command -v sha256sum > /dev/null 2>&1; then h=$(printf '%s' "$_check_nonce:$1" | sha256sum)
  else h=$(printf '%s' "$_check_nonce:$1" | shasum -a 256); fi
  echo "${h:0:16}"
}

# _check_real BIN: the resolved path of an executable (symlinks followed), or nothing.
_check_real() {
  local p
  p="$(command -v "$1" 2> /dev/null)" || return 1
  readlink -f "$p" 2> /dev/null || printf '%s\n' "$p"
}

# _check_py: the python that runs the tests ($KIKO_PY, else python3 from PATH), resolved; fails if not a python.
_check_py() {
  local p="${KIKO_PY:-}"
  if [ -n "$p" ]; then
    [ -x "$p" ] || return 1
    p="$(readlink -f "$p" 2> /dev/null || printf '%s' "$p")"
  else
    p="$(_check_real python3)" || return 1
  fi
  case "${p##*/}" in
    python|python3|python3.[0-9]*|python.exe|python3.exe) printf '%s\n' "$p" ;;
    *) return 1 ;;
  esac
}

# _check_limit CMD...: run CMD under `timeout` ([runs] check_timeout_s of lib-kit/budgets.toml) when the system has
# it (a hung cargo test must not hang the gate batch); Python checks time out inside run_unittest.py.
_check_limit() {
  local s
  s="$(sed -n 's/^check_timeout_s *= *\([0-9][0-9]*\).*/\1/p' "$_check_kit/lib-kit/budgets.toml" | head -n 1)"
  if [ -n "$s" ] && command -v timeout > /dev/null 2>&1; then timeout -k 10 "$s" "$@"; else "$@"; fi
}

_check_rand() { od -An -N8 -tx1 /dev/urandom | tr -d ' \n'; }

# _check_shape ID CMD...: print the kind (unittest|pytest|cargo|gate) and return 0, or print the reason and return 1.
# One implementation for run time and the static rule G1: the kit's check_rules.py (whitelist + step binding).
_check_shape() {
  local id="$1"
  shift
  python3 -I "$_check_kit/lib-kit/tools/check_rules.py" --check-cmd "$id" -- "$@"
}

# _check_judge OUT CMD...: run a kit judge, append its output to OUT, keep its RED-KIND in _check_kind; exit = verdict.
_check_judge() {
  local out="$1" res jrc
  shift
  res="$("$@" 2>&1)"
  jrc=$?
  printf '%s\n' "$res" >> "$out"
  _check_kind="$(printf '%s\n' "$res" | sed -n 's/^RED-KIND: \([a-z]*\)$/\1/p' | tail -n 1)"
  return "$jrc"
}

# _check_run KIND ID OUT CMD...: run an allowed command the kit's way; exit 0 only if it passed. Sets _check_kind.
_check_run() {
  local kind="$1" id="$2" out="$3" bin junit stamp rc sha f t0
  local files=()
  shift 3
  mkdir -p run
  rm -f "run/junit-$id-"*.xml "run/junit-$id.xml"
  junit="run/junit-$id-$(_check_rand).xml"; stamp="run/stamp-$id"; : > "$stamp"
  _check_kind=other
  case "$kind" in
    unittest|pytest)
      bin="$(_check_py)" || { echo "no python binary (KIKO_PY or python3)" > "$out"; return 1; }
      shift 5
      local mode=()
      if [ "$kind" = pytest ]; then
        shift 3
        mode=(--pytest)
      fi
      for f in "$@"; do files+=(--file "${f%%::*}"); done
      t0=$SECONDS
      ( "$bin" -X dev -W error -I "$_check_kit/lib-kit/tools/run_unittest.py" --junitxml "$junit" \
          ${mode[@]+"${mode[@]}"} "$@" ) < /dev/null > "$out" 2>&1
      rc=$?
      # the parent's last line; the child's lines are relayed with "> " in front, so they cannot match
      sha="$(tail -n 1 "$out" | sed -n 's/^RUN_UNITTEST: .* sha256=\([0-9a-f]\{64\}\)$/\1/p')"
      [ -n "$sha" ] || { echo "RED: no RUN_UNITTEST line with the sha256 of the XML as the runner's last line" \
        >> "$out"; sha=none; [ "$rc" != 0 ] || rc=1; }
      _check_judge "$out" python3 -I "$_check_kit/lib-kit/tools/check_junit.py" "$junit" --min-passed 1 \
        --kind unittest "${files[@]}" --sha256 "$sha" --fresh "$stamp" || { [ "$rc" != 0 ] || rc=1; }
      [ "$sha" != none ] || _check_kind=other
      # GREEN on the real product: every kit-made null mutant of what the check covers must now turn it RED
      if [ "$rc" = 0 ]; then
        _check_judge "$out" python3 -I "$_check_kit/lib-kit/tools/check_mutants.py" --py "$bin" --id "$id" \
          --real-s "$((SECONDS - t0))" ${mode[@]+"${mode[@]}"} "$@" || { rc=1; _check_kind=other; }
      fi ;;
    cargo)
      bin="$(_check_real cargo)" || { echo "cargo not found" > "$out"; return 1; }
      case "${bin##*/}" in cargo|rustup|cargo.exe|rustup.exe) ;; *) echo "cargo resolves to $bin" > "$out"; return 1 ;; esac
      shift
      ( _check_limit "$bin" "$@" ) < /dev/null > "$out" 2>&1
      rc=$?
      [ "$rc" != 124 ] || echo "RED: timed out after [runs] check_timeout_s of lib-kit/budgets.toml" >> "$out"
      _check_judge "$out" python3 -I "$_check_kit/lib-kit/tools/check_junit.py" --cargo "$out" \
        || { [ "$rc" != 0 ] || rc=1; } ;;
    gate)
      bin="$(_check_real bash)" || return 1
      case "${bin##*/}" in bash|bash.exe) ;; *) echo "bash resolves to $bin" > "$out"; return 1 ;; esac
      shift
      ( "$bin" "$@" ) < /dev/null > "$out" 2>&1      # each of its own checks has the timeout
      rc=$? ;;
  esac
  return "$rc"
}

check() {
  local id="$1" rc out kind
  [[ "$id" =~ ^S[0-9][0-9]\.[0-9]+$ ]] || { echo "FAIL: check: bad id '$id'"; _check_failed=1; return 0; }
  [ "${2:-}" = "--" ] || { echo "FAIL: $id: usage: check <ID> -- <command...>"; _check_failed=1; return 0; }
  case "$_check_seen" in *" $id "*) echo "FAIL: $id: checked twice"; _check_failed=1; return 0 ;; esac
  _check_seen="$_check_seen$id "
  shift 2
  [ "$#" -gt 0 ] || { echo "FAIL: $id: no command"; _check_failed=1; return 0; }
  if ! kind=$(_check_shape "$id" "$@"); then
    echo "FAIL: $id: command not allowed: ${kind//$'\n'/ }"
    printf 'RED-KIND: %s other %s\n' "$id" "$(_check_token "KIND:$id:other")"
    _check_failed=1; return 0
  fi
  out="$(mktemp)"
  set +e
  _check_run "$kind" "$id" "$out" "$@"
  rc=$?
  set -e
  if [ "$rc" -eq 0 ]; then
    sed 's/^/  | /' "$out"
    printf 'OK: %s %s\n' "$id" "$(_check_token "$id")"
  else
    tail -n 20 "$out" | sed 's/^/  | /'
    printf 'FAIL: %s (exit %s)\n' "$id" "$rc"
    printf 'RED-KIND: %s %s %s\n' "$id" "${_check_kind:-other}" "$(_check_token "KIND:$id:${_check_kind:-other}")"
    _check_failed=1
  fi
  rm -f "$out"
  return 0
}

check_done() {
  if [ "$_check_failed" != 0 ]; then echo "CHECKS: FAILED"; exit 1; fi
  echo "CHECKS: DONE $(_check_token DONE)"
}
