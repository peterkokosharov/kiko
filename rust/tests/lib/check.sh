#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The only way a step gate (tests/gates/gNN.sh) may print "OK: <id>". KIT-OWNED; the implementer never edits it.
# What and why: an implementer once printed "verified" for checks that did not run, and a red-team of the sibling
# rex kit made checks green with commands that test nothing (`pytest --co`, `bash -n`, `git diff --quiet`,
# `cargo test --no-run`, a script that exits 0) or with a pytest hook that forced exit 0. So a check command is one
# of a few fixed SHAPES (whitelist, below), this file runs it with the kit's own options, a Python run is judged from
# a JUnit XML file this file chooses (plus the exit code), a cargo run from its "test result:" lines (plus the exit
# code), and a check that ran no passing test is RED. check_rules.py (rule G1) applies the same whitelist statically.
# Usage in gNN.sh (exact lines, G1 grammar; see lib-kit/RULES-N.md G1):
#   set -euo pipefail
#   cd "$(git rev-parse --show-toplevel)/rust"
#   source tests/lib/check.sh
#   check S01.4 -- python3 -X dev -W error tests/py/test_g01_events.py   # "OK: S01.4 <token>" only if it passed
#   check_done                                          # last line: exits 1 if any check failed
# Allowed shapes (nothing else; no other option, no wrapper, no env, no absolute binary path):
#   python3 -X dev -W error FILE.py [FILE.py ...]   FILE = an existing tests/**/test_*.py (ASCII, no . or .. parts),
#       a stdlib unittest file. Run as: $PY -X dev -W error -I lib-kit/tools/run_unittest.py
#       --junitxml run/junit-<id>.xml FILES (never as a script: its own exit code is not trusted).
#   python3 -X dev -W error -m pytest -q FILE[::NAME] [...]   FILE = an existing tests/**/test_*.py or
#       ../gateway/tests/**/test_*.py. Run as: $PY -X dev -W error -I -m pytest -q -p no:cacheprovider
#       -c <kit>/lib-kit/pytest.ini --rootdir .. --junitxml=run/junit-<id>.xml FILES, with
#       PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 and no PYTEST_ADDOPTS/PYTEST_PLUGINS.
#     Both Python shapes need, in the XML (lib-kit/tools/check_junit.py): >= 1 passed test case, no failure, error
#     or skip; and exit 0.
#   cargo test [ARGS]   ARGS only from: --release --locked --offline -q --quiet --lib --test NAME. Needs >= 1 passed,
#       0 failed, 0 ignored, 0 filtered out in its "test result:" lines, and exit 0 (a test binary prints those lines
#       itself: known limit, lib-kit/HANDOFF.md section 8).
#   bash KITSCRIPT [ARGS]   KITSCRIPT = a reviewer file listed in lib-kit/KIT.sha256 of the kit copy running this
#       file, with that sha256 now (e.g. bash lib-kit/tools/gate.sh S10 --all). Needs exit 0.
# The binary that runs is resolved (readlink -f) and must be a python / cargo (or rustup) / bash binary. $PY is
# $KIKO_PY if set, else python3 from PATH (gate.sh freezes PATH: system dirs first).
# Token: gate.sh hands a random nonce on file descriptor 3; this file reads it once and closes fd 3, so no test
# command can see it. Each OK line carries sha256("<nonce>:<id>")[:16]; gate.sh accepts only OK lines with the
# right token, so a test that appends "OK: S01.2" to the gate output proves nothing. Run by hand (no fd 3) the
# token is "manual" and gate.sh would not accept it.
# A failed check prints "FAIL: <id> (...)" and the command's last 20 output lines, and the gate goes on to the
# next check (so one run shows every failure); check_done then exits 1. The command's own output is indented with
# "  | ", so no line it prints can look like an OK line. Commands run with stdin from /dev/null.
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

# _check_listed FILE: exit 0 if rust/FILE is listed in the running kit's lib-kit/KIT.sha256 with its current sha256.
_check_listed() {
  local f="$1" want have
  want="$(awk -v n="rust/$f" '$2 == n {print $1}' "$_check_kit/lib-kit/KIT.sha256" 2> /dev/null)"
  [ -n "$want" ] && [ -f "$f" ] || return 1
  have="$(tr -d '\r' < "$f" | sha256sum | cut -c1-64)"
  [ "$have" = "$want" ]
}

# _check_test_file WORD KIND: '' if WORD names an allowed test file (KIND unittest|pytest), else the reason.
_check_test_file() {
  local w="$1" f="${1%%::*}" rest
  if [ "$2" = unittest ]; then
    [[ "$w" =~ ^[A-Za-z0-9_./-]+\.py$ ]] || { echo "'$w' is not FILE.py (ASCII; no ::NAME for unittest)"; return; }
  else
    [[ "$w" =~ ^[A-Za-z0-9_./-]+\.py(::[A-Za-z0-9_]+)?$ ]] || { echo "'$w' is not FILE.py[::NAME] (ASCII)"; return; }
  fi
  rest="$f"
  if [ "$2" = pytest ]; then case "$f" in ../gateway/tests/*) rest="${f#../}" ;; esac; fi
  case "/$rest/" in */../*|*/./*) echo "'$w': no . or .. path parts"; return ;; esac
  if [ "$2" = unittest ]; then
    [[ "$f" =~ ^tests/([A-Za-z0-9_.-]+/)*test_[A-Za-z0-9_]+\.py$ ]] \
      || { echo "'$f' is not a tests/**/test_*.py file"; return; }
  else
    [[ "$f" =~ ^(tests|\.\./gateway/tests)/([A-Za-z0-9_.-]+/)*test_[A-Za-z0-9_]+\.py$ ]] \
      || { echo "'$f' is not a tests/**/test_*.py or ../gateway/tests/**/test_*.py file"; return; }
  fi
  [ -f "$f" ] || echo "'$f' does not exist"
}

# _check_bash_script WORD: exit 0 if WORD is a plain relative .sh path (no . or .. parts) listed in the kit.
_check_bash_script() {
  [[ "$1" =~ ^[A-Za-z0-9_][A-Za-z0-9_./-]*\.sh$ ]] || return 1
  case "/$1/" in */../*|*/./*) return 1 ;; esac
  _check_listed "$1"
}

# _check_shape CMD...: print the kind (unittest|pytest|cargo|kit) and return 0, or print the reason and return 1.
_check_shape() {
  local a why prev="" kind
  case "$1" in
    python3)
      [ "${2:-}" = "-X" ] && [ "${3:-}" = "dev" ] && [ "${4:-}" = "-W" ] && [ "${5:-}" = "error" ] \
        || { echo "python3: only 'python3 -X dev -W error FILE.py...' or '... -m pytest -q FILE...'"; return 1; }
      shift 5
      kind=unittest
      if [ "${1:-}" = "-m" ]; then
        [ "${2:-}" = pytest ] && [ "${3:-}" = "-q" ] \
          || { echo "python3 -m: only '-m pytest -q FILE...' (no other module, no other option)"; return 1; }
        shift 3; kind=pytest
      fi
      [ "$#" -ge 1 ] || { echo "python3: no test file"; return 1; }
      for a in "$@"; do why="$(_check_test_file "$a" "$kind")"; [ -z "$why" ] || { echo "$why"; return 1; }; done
      echo "$kind" ;;
    cargo)
      [ "${2:-}" = test ] || { echo "cargo: only 'cargo test [allowed args]'"; return 1; }
      shift 2
      for a in "$@"; do
        if [ "$prev" = --test ]; then
          [[ "$a" =~ ^[a-z0-9_]+$ ]] || { echo "--test NAME: plain name"; return 1; }
          prev=""; continue
        fi
        case "$a" in
          --release|--locked|--offline|-q|--quiet|--lib) ;;
          --test) prev="$a" ;;
          *) echo "cargo test argument '$a' is not allowed (no filter, --no-run, --, --list, features)"; return 1 ;;
        esac
      done
      [ -z "$prev" ] || { echo "$prev needs a value"; return 1; }
      echo cargo ;;
    bash)
      [ "$#" -ge 2 ] && _check_bash_script "$2" \
        || { echo "bash: only a reviewer script listed in lib-kit/KIT.sha256 (unchanged)"; return 1; }
      shift 2
      for a in "$@"; do [[ "$a" =~ ^[A-Za-z0-9_][A-Za-z0-9_.=-]*$|^--[a-z]+$ ]] || { echo "bash arg '$a'"; return 1; }; done
      echo kit ;;
    *) echo "'$1' is not an allowed check command (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest"
       echo "-q FILES, cargo test, bash KITSCRIPT)"
       return 1 ;;
  esac
}

# _check_run KIND ID OUT CMD...: run an allowed command the kit's way; exit 0 only if it passed.
_check_run() {
  local kind="$1" id="$2" out="$3" bin junit rc
  shift 3
  mkdir -p run
  junit="run/junit-$id.xml"; rm -f "$junit"
  case "$kind" in
    unittest|pytest)
      bin="$(_check_py)" || { echo "no python binary (KIKO_PY or python3)" > "$out"; return 1; }
      shift 5
      if [ "$kind" = pytest ]; then
        shift 3
        ( env -u PYTEST_ADDOPTS -u PYTEST_PLUGINS PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$bin" -X dev -W error -I -m pytest \
            -q -p no:cacheprovider -c "$_check_kit/lib-kit/pytest.ini" --rootdir .. --junitxml="$junit" "$@" ) \
          < /dev/null > "$out" 2>&1
      else
        ( "$bin" -X dev -W error -I "$_check_kit/lib-kit/tools/run_unittest.py" --junitxml "$junit" "$@" ) \
          < /dev/null > "$out" 2>&1
      fi
      rc=$?
      python3 -I "$_check_kit/lib-kit/tools/check_junit.py" "$junit" --min-passed 1 >> "$out" 2>&1 \
        || { [ "$rc" != 0 ] || rc=1; } ;;
    cargo)
      bin="$(_check_real cargo)" || { echo "cargo not found" > "$out"; return 1; }
      case "${bin##*/}" in cargo|rustup|cargo.exe|rustup.exe) ;; *) echo "cargo resolves to $bin" > "$out"; return 1 ;; esac
      shift
      ( "$bin" "$@" ) < /dev/null > "$out" 2>&1
      rc=$?
      python3 -I "$_check_kit/lib-kit/tools/check_junit.py" --cargo "$out" >> "$out" 2>&1 || { [ "$rc" != 0 ] || rc=1; } ;;
    kit)
      bin="$(_check_real bash)" || return 1
      case "${bin##*/}" in bash|bash.exe) ;; *) echo "bash resolves to $bin" > "$out"; return 1 ;; esac
      shift
      ( "$bin" "$@" ) < /dev/null > "$out" 2>&1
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
  if ! kind=$(_check_shape "$@"); then echo "FAIL: $id: command not allowed: ${kind//$'\n'/ }"; _check_failed=1; return 0; fi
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
    _check_failed=1
  fi
  rm -f "$out"
  return 0
}

check_done() {
  if [ "$_check_failed" != 0 ]; then echo "CHECKS: FAILED"; exit 1; fi
  echo "CHECKS: DONE $(_check_token DONE)"
}
