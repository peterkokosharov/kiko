#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The gate for one lib step (lib-kit/STEPS.md). KIT-OWNED; the implementer never edits it.
# Usage (from anywhere, on branch rust-lib only):  bash lib-kit/tools/gate.sh S01          one step
#                                                 bash lib-kit/tools/gate.sh S11 --all    plus every earlier gate
#                                                 bash lib-kit/tools/gate.sh S01 --expect-red   a "SNN: tests" commit:
#     exit 0 only if the gate is RED and every RED is a failing step check whose named tests failed on assertions
#     (or a named cargo test target that does not compile yet) or the base gate; any other RED or a GREEN = exit 1
#   CI (trusted copy of the kit at KIT_BASE, checking the pushed tree):
#                                                 bash $KIT/rust/lib-kit/tools/gate.sh S01 --repo $TREE --kit-base $SHA
# KIT = rust/ of the kit copy this file belongs to (its STEPS.md, budgets.toml, KIT.sha256, tools, pytest.ini,
# tests/lib/check.sh, container/convict-gate and baseline are used); TREE = the kiko checkout under test (--repo,
# its root; default: the checkout holding this file). The gate works in TREE/rust; Python tools get KIKO_TREE=TREE.
# Runs: 0 branch is rust-lib; then, BEFORE any executor code runs, it freezes its inputs in memory: the check ids
# and "(kit)" ids of the step(s) from KIT's STEPS.md, the [skips] allow-lists from KIT's budgets.toml, the text of
# each tests/gates/gNN.sh of TREE, and a sha256 digest of every kit file of TREE (and of the gNN.sh files it will run)
# and of every file of KIT. 1 kit unchanged + commit rules (check_kit.py; with --kit-base also reviewer mode against
# that base), 2 the kernel base gate (container/convict-gate S14: fmt, clippy -D warnings, cargo test, release
# build, size, NEEDED libs, exported symbols == header, Python tests judged from JUnit XML, curl checks, stdlib
# only, file size, no ignore/allow) and its pass counts against tests/golden/baseline-counts.json, 3 RULES-N
# (check_rules.py), 4 the step gate: the "(kit)" ids are run here; the frozen gNN.sh text runs from memory
# (bash -c) with its `source tests/lib/check.sh` line pointed at KIT's check.sh and a random nonce on fd 3; every
# other id needs exactly one `check` line and one OK line carrying the right token, and the number of token-signed
# OK lines must equal the number of check lines, 5 no skip/xfail/ignored/zero-test marker in any test output (N18),
# 6 SKIPPED lines only from the step's frozen allow-list (N15). After every run of executor code (base gate, each
# gNN.sh) and at the end the digest is compared with the one taken at the start: a kit file changed during the
# run = RED. A SKIP is never a pass.
# Every checker's verdict is its EXIT CODE (`verdict DESC CMD`: RED if CMD exits non-zero); never
# `cmd | grep -q . && red`, which `set -o pipefail` silently turns off.
# The evidence the reviewer trusts is the CI run of .github/workflows/kernel-gates.yml plus reviewer mode and the
# diff, not run/ logs. Full log: run/gate-SNN.log. Last line: "GATE: GREEN" or "GATE: RED".
# The script is functions plus one last line, all parsed before main runs, so editing this file during a run
# changes nothing in that run. PATH is frozen first thing (freeze_path): system dirs first, the Rust toolchain last,
# so a python3/git/sha256sum dropped into a writable dir that came early in PATH is never run.

red() { echo "RED: $*" | tee -a "$LOG"; rc=1; hard=1; }
# red_test: a RED that a "SNN: tests" commit may have (--expect-red): failing step checks, the base gate (new Rust
# tests may not compile before their code exists). Every other RED (kit, rules, digest, grammar, skips) is hard.
red_test() { echo "RED: $*" | tee -a "$LOG"; rc=1; }
section() { echo "== $*" | tee -a "$LOG"; }

# verdict DESC CMD...: run a kit checker, show and log its output, RED if it exits non-zero. The exit code is the
# verdict (a pipe into grep would lose it under pipefail).
verdict() {
  local desc="$1" out vrc
  shift
  out="$("$@" 2>&1)"
  vrc=$?
  [ -z "$out" ] || printf '%s\n' "$out" | tee -a "$LOG"
  if [ "$vrc" != 0 ]; then red "$desc"; return 1; fi
  return 0
}

# kit_digest: one sha256 over every file below KIT_PATHS (in TREE) and below KIT (frozen lists); coreutils only.
kit_digest() {
  local p
  {
    for p in "${KIT_PATHS[@]}"; do
      [ -e "$p" ] || continue
      find "$p" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0
    done
    [ "$KIT" = "$ROOT" ] || find "$KIT" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' ! -path "$KIT/run/*" \
      ! -path "$KIT/target/*" -print0
  } | sort -zu | xargs -0 -r sha256sum | sha256sum | cut -c1-64
}

# same_digest WHEN: RED (and false) if a kit file or a frozen gate script changed since the start.
same_digest() {
  [ "$(kit_digest)" = "$DIGEST0" ] && return 0
  red "a kit file or gate script was changed while the gate ran ($1): the run proves nothing"
  return 1
}

finish() {
  same_digest "at the end" || true
  if [ -n "$EXPECT_RED" ]; then
    # a "SNN: tests" commit: the gate must be RED, and only because the step's named tests failed on assertions
    # (or a named cargo test target did not compile): 2026-12-05 red-team, a RED from an ImportError proves nothing
    if [ "$rc" = 0 ]; then echo "GATE: GREEN (a tests commit must be RED)" | tee -a "$LOG"; rc=1; return; fi
    if [ "$hard" = 0 ] && [ "$nred" -gt 0 ]; then
      echo "GATE: RED as expected ($nred check(s) failed on assertions/build, nothing else RED)" | tee -a "$LOG"
      rc=0; return
    fi
    echo "GATE: RED, but not only from failing assertions of the named tests (see RED lines): tests commit refused" \
      | tee -a "$LOG"
    rc=1; return
  fi
  if [ "$rc" = 0 ]; then echo "GATE: GREEN" | tee -a "$LOG"; else echo "GATE: RED" | tee -a "$LOG"; fi
}

token() { printf '%s' "$NONCE:$1" | sha256sum | cut -c1-16; }

# freeze_path: system dirs (root-owned) first, the rustup toolchain dir last; nothing from the caller's PATH.
freeze_path() {
  PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:$HOME/.cargo/bin"
  export PATH
  hash -r
}

# kit_check ID: the checks gate.sh runs itself (STEPS.md "(kit)"); exit 0 only when they pass.
kit_check() {
  local id="$1" ok=1
  case "$id" in
    S01.6) python3 -I "$KIT/lib-kit/tools/check_audit.py" --step S01 || ok=0 ;;
    S03.4) python3 -I "$KIT/lib-kit/tools/check_rules.py" --step S03 > /dev/null || ok=0 ;;
    S03.5) python3 -I "$KIT/lib-kit/tools/check_audit.py" --step S03 || ok=0 ;;
    S04.4) { python3 -I "$KIT/lib-kit/tools/check_rules.py" --selftest &&
             python3 -I "$KIT/lib-kit/tools/check_rules.py" --step S04 > /dev/null; } || ok=0 ;;
    S12.4)
      local paths=() p
      # only what this plan writes: tools-lib/ and the proposed CI matrix ci/kernel.yml (the rexlib phase has its
      # own kit in rex/rust/; .github/ is kit, the reviewer installs ci/kernel.yml there at the S12 ACCEPT)
      for p in tools-lib ci/kernel.yml; do
        [ -e "$p" ] && paths+=("$p")
      done
      if [ "${#paths[@]}" -gt 0 ] && grep -rniE 'twine|pypi-publish|PYPI|repository-url' "${paths[@]}"; then ok=0; fi ;;
    S12.5) python3 -I "$KIT/lib-kit/tools/check_ci.py" ci/kernel.yml || ok=0 ;;
    *) echo "gate.sh has no kit check for $id"; ok=0 ;;
  esac
  [ "$ok" = 1 ]
}

# step_gate SNN: kit checks + the frozen gNN.sh text; every id of STEPS.md needs its (token-signed) OK line.
step_gate() {
  local s="$1" g out id kits want text declared ndecl nok=0 nr=0 kitok=" "
  g="tests/gates/g${s#S}.sh"; out="run/g${s#S}.out"; : > "$out"
  text="${GTEXT[$s]}"; want="${WANT[$s]}"; kits=" ${KITS[$s]} "
  [ -n "$text" ] || { red "$g missing"; return 0; }
  [ -n "${want// /}" ] || red "no check ids for $s in STEPS.md"
  for id in ${KITS[$s]}; do
    if kit_check "$id" >> "$out" 2>&1; then kitok="$kitok$id "; echo "KIT-OK: $id" >> "$out"; fi
  done
  # the gate's own `source tests/lib/check.sh` line (G1: exactly that line) uses KIT's check.sh, not TREE's
  bash -c "${text//$'\n'source tests\/lib\/check.sh$'\n'/$'\n'source \"\$KIKO_KIT_DIR/tests/lib/check.sh\"$'\n'}" \
    "$g" 3<<< "$NONCE" >> "$out" 2>&1 || red_test "$g failed (see $out)"
  cat "$out" >> "$LOG"
  same_digest "after $g" || return 1
  if grep -q 'NOT IMPLEMENTED' "$out"; then red "$g is not implemented yet"; fi
  declared=$(printf '%s\n' "$text" | sed -n 's/^check \(S[0-9][0-9]\.[0-9][0-9]*\) -- .*/\1/p')
  ndecl=$(printf '%s' "$declared" | grep -c . || true)
  for id in $want; do
    case "$kits" in
      *" $id "*) case "$kitok" in *" $id "*) ;; *) red "$s: kit check $id failed" ;; esac; continue ;;
    esac
    grep -qx "$id" <<< "$declared" || { red "$g has no line 'check $id -- <command>'"; continue; }
    if grep -qx "OK: $id $(token "$id")" "$out"; then nok=$((nok + 1)); continue; fi
    if grep -qxE "RED-KIND: $id (assert|build) ($(token "KIND:$id:assert")|$(token "KIND:$id:build"))" "$out"; then
      red_test "$s: $id failed (named tests failed on assertions/build)"; nred=$((nred + 1)); nr=$((nr + 1))
    else
      red "$s: no 'OK: $id' from check.sh, and its failure is not an assertion failure of the named tests"
    fi
  done
  for id in $declared; do
    case " $want " in *" $id "*) case "$kits" in *" $id "*) red "$g checks kit id $id itself" ;; esac ;;
                      *) red "$g checks $id, which is not a check id of $s in STEPS.md" ;; esac
  done
  [ "$nok" = "$ndecl" ] || red_test "$g: $ndecl check lines but $nok token-signed OK lines (a check did not run or failed)"
  if ! grep -qx "CHECKS: DONE $(token DONE)" "$out"; then
    if grep -qx "CHECKS: FAILED" "$out" && [ "$((nok + nr))" = "$ndecl" ]; then red_test "$g: checks failed"
    else red "$g: check_done did not run to its end"; fi
  fi
  verdict "skip markers in $out" python3 -I "$KIT/lib-kit/tools/check_rules.py" --out-markers "$out" || true
  check_skips "$s" "$out"
  return 0
}

# check_skips SNN FILE: every "SKIPPED: x" in FILE must be in the frozen [skips] allow-list of SNN.
check_skips() {
  local s="$1" f="$2" line
  while IFS= read -r line; do
    grep -qxF "${line#*SKIPPED: }" <<< "${SKIPS[$s]:-}" || red "not allowed for $s: $line"
  done < <(grep -oE 'SKIPPED: .*' "$f" || true)
}

# parse_args ARGS: STEP, ALL, REPO_ARG, KIT_BASE_ARG (exit 2 on anything else).
parse_args() {
  STEP="${1:-}"; ALL=""; REPO_ARG=""; KIT_BASE_ARG=""; EXPECT_RED=""
  [[ "$STEP" =~ ^S[0-9][0-9]$ ]] || return 2
  shift
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --all) ALL=--all; shift ;;
      --expect-red) EXPECT_RED=1; shift ;;
      --repo) [ "$#" -ge 2 ] || return 2; REPO_ARG="$2"; shift 2 ;;
      --kit-base) [[ "${2:-}" =~ ^[0-9a-f]{40}$ ]] || return 2; KIT_BASE_ARG="$2"; shift 2 ;;
      *) return 2 ;;
    esac
  done
}

# freeze_inputs: everything the gate needs from KIT, plus the gNN.sh texts of TREE, before executor code runs.
freeze_inputs() {
  local s i name
  STEPS="$STEP"
  if [ "$ALL" = "--all" ]; then for i in $(seq 1 $((N - 1))); do STEPS="$STEPS $(printf 'S%02d' "$i")"; done; fi
  declare -gA WANT KITS SKIPS GTEXT
  for s in $STEPS; do
    WANT[$s]=$(sed -n "/^## $s /,/^## S[0-9]/p" "$KIT/lib-kit/STEPS.md" | grep -oE "\[$s\.[0-9]+\]" | tr -d '[]' \
               | sort -u | tr '\n' ' ')
    KITS[$s]=$(sed -n "/^## $s /,/^## S[0-9]/p" "$KIT/lib-kit/STEPS.md" | grep -oE "^- \[$s\.[0-9]+\] \(kit\)" \
               | grep -oE "$s\.[0-9]+" | tr '\n' ' ')
    SKIPS[$s]=$(python3 -I -c "import tomllib,sys;print('\n'.join(tomllib.load(open(sys.argv[2],'rb'))['skips'].get(sys.argv[1],[])))" "$s" "$KIT/lib-kit/budgets.toml")
    GTEXT[$s]=""
    if [ -f "tests/gates/g${s#S}.sh" ]; then GTEXT[$s]="$(cat "tests/gates/g${s#S}.sh"; echo x)"; GTEXT[$s]="${GTEXT[$s]%x}"; fi
  done
  KIT_PATHS=(lib-kit tests/golden tests/lib container service tools docs/PLAN.md docs/PLAN-LIB.md docs/RULES.md
             docs/HOME-RUN.md docs/READING-GUIDE.md include/kiko_kernel.h tests/mock_upstream.py tests/curl/lib.sh
             tests/py/kktest.py tests/py/test_s01_abi.py LICENSE clippy.toml Cargo.toml build.rs .cargo .clippy.toml
             rustfmt.toml .rustfmt.toml rust-toolchain rust-toolchain.toml KIT_START ../.cargo ../.github
             ../gateway/tests/kiko/test_kikolib_stdlib_only.py)
  while read -r _ name; do KIT_PATHS+=("../$name"); done < <(grep -vE '^(#|$)' "$KIT/lib-kit/KIT.sha256")
  for s in $STEPS; do KIT_PATHS+=("tests/gates/g${s#S}.sh"); done
  DIGEST0="$(kit_digest)"
  NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"
}

main() {
  freeze_path
  set -uo pipefail
  local branch i kit_args=()
  parse_args "$@" || { echo "usage: gate.sh SNN [--all] [--expect-red] [--repo PATH] [--kit-base SHA]"; return 2; }
  N=$((10#${STEP#S}))
  KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  if [ -n "$REPO_ARG" ]; then ROOT="$(cd "$REPO_ARG/rust" && pwd)" || return 2; else ROOT="$KIT"; fi
  cd "$ROOT" || return 2
  KIKO_TREE="$(cd .. && pwd)"
  export KIKO_TREE KIKO_KIT_DIR="$KIT"
  mkdir -p run
  LOG="run/gate-$STEP.log"; : > "$LOG"
  rc=0; hard=0; nred=0

  section "0 branch"
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo '?')"
  if [ "$branch" != "rust-lib" ]; then
    red "gate runs only on branch rust-lib (current: $branch)"
    echo "GATE: RED" | tee -a "$LOG"; return 1
  fi

  freeze_inputs

  section "1 kit files unchanged, commit rules"
  [ -z "$KIT_BASE_ARG" ] || kit_args=(--base "$KIT_BASE_ARG")
  verdict "kit changed or commit rules broken" python3 -I "$KIT/lib-kit/tools/check_kit.py" "${kit_args[@]}" || true
  if [ -n "$KIT_BASE_ARG" ]; then
    verdict "reviewer-mode kit check against KIT_BASE ${KIT_BASE_ARG:0:12}" \
      python3 -I "$KIT/lib-kit/tools/check_kit.py" --reviewer "$KIT_BASE_ARG" --repo "$KIKO_TREE" || true
  fi

  section "2 kernel base gate (container/convict-gate S14)"
  bash "$KIT/container/convict-gate" S14 > run/base.out 2>&1 || red_test "base gate: see run/base.out (grep RED:)"
  cat run/base.out >> "$LOG"; grep -E '^RED:' run/base.out | head -n 20 || true
  same_digest "after the base gate" || { finish; return 1; }
  python3 -I "$KIT/lib-kit/tools/check_rules.py" --counts run/base.out 2>&1 | tee -a "$LOG"
  [ "${PIPESTATUS[0]}" = 0 ] || red_test "base gate pass counts below tests/golden/baseline-counts.json"

  section "3 RULES-N"
  verdict "rules (grep '^RED' run/gate-$STEP.log)" python3 -I "$KIT/lib-kit/tools/check_rules.py" --step "$STEP" \
    || true

  section "4 step gate tests/gates/g${STEP#S}.sh"
  step_gate "$STEP" || { finish; return 1; }

  section "5 skip markers in the base gate output (N18)"
  verdict "skip/xfail/ignored/zero-test markers in run/base.out" \
    python3 -I "$KIT/lib-kit/tools/check_rules.py" --out-markers run/base.out || true
  check_skips "$STEP" run/base.out

  if [ "$ALL" = "--all" ]; then
    section "6 replay of earlier step gates"
    for i in $(seq 1 $((N - 1))); do step_gate "$(printf 'S%02d' "$i")" || { finish; return 1; }; done
  fi
  finish
  return "$rc"
}

main "$@"; exit $?
