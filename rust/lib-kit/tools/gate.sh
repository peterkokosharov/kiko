#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The gate for one lib step (lib-kit/STEPS.md). KIT-OWNED; the implementer never edits it.
# Usage (from anywhere, on branch rust-lib only):  bash lib-kit/tools/gate.sh S01          one step
#                                                 bash lib-kit/tools/gate.sh S11 --all    plus every earlier gate
# Runs: 0 branch is rust-lib; then, BEFORE any executor code runs, it freezes its inputs in memory: the check ids
# and "(kit)" ids of the step(s) from STEPS.md, the [skips] allow-lists from budgets.toml, the text of each
# tests/gates/gNN.sh, and a sha256 digest of every kit file (and of the gNN.sh files it will run).
# 1 kit unchanged + commit rules (check_kit.py), 2 the kernel base gate (container/convict-gate S14: fmt, clippy -D
# warnings, cargo test, release build, size, NEEDED libs, exported symbols == header, Python tests, curl checks,
# stdlib only, file size, no ignore/allow) and its pass counts against tests/golden/baseline-counts.json, 3 RULES-N
# (check_rules.py), 4 the step gate: the "(kit)" ids are run here; the frozen gNN.sh text runs from memory
# (bash -c) with a random nonce on fd 3 (tests/lib/check.sh); every other id needs exactly one `check` line and one
# OK line carrying the right token, and the number of token-signed OK lines must equal the number of check lines,
# 5 no skip/xfail/ignored/zero-test marker in any test output (N18), 6 SKIPPED lines only from the step's frozen
# allow-list (N15). After every run of executor code (base gate, each gNN.sh) and at the end the kit digest is
# compared with the one taken at the start: a kit file changed during the run = RED. A SKIP is never a pass.
# The evidence the reviewer trusts is the CI run of .github/workflows/kernel-gates.yml, not run/ logs.
# Full log: run/gate-SNN.log. Last line: "GATE: GREEN" or "GATE: RED".
# The script is functions plus one last line, all parsed before main runs, so editing this file during a run
# changes nothing in that run. PATH is frozen first thing (freeze_path): system dirs first, the Rust toolchain last,
# so a python3/git/sha256sum dropped into a writable dir that came early in PATH is never run.

red() { echo "RED: $*" | tee -a "$LOG"; rc=1; }
section() { echo "== $*" | tee -a "$LOG"; }

# kit_digest: one sha256 over every file below KIT_PATHS (frozen list); coreutils only, no repo code.
kit_digest() {
  local p
  for p in "${KIT_PATHS[@]}"; do
    [ -e "$p" ] || continue
    find "$p" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0
  done | sort -zu | xargs -0 -r sha256sum | sha256sum | cut -c1-64
}

# same_digest WHEN: RED (and false) if a kit file or a frozen gate script changed since the start.
same_digest() {
  [ "$(kit_digest)" = "$DIGEST0" ] && return 0
  red "a kit file or gate script was changed while the gate ran ($1): the run proves nothing"
  return 1
}

finish() {
  same_digest "at the end" || true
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
    S01.6) python3 -I lib-kit/tools/check_audit.py --step S01 || ok=0 ;;
    S03.4) python3 -I lib-kit/tools/check_rules.py --step S03 > /dev/null || ok=0 ;;
    S03.5) python3 -I lib-kit/tools/check_audit.py --step S03 || ok=0 ;;
    S04.4) { python3 -I lib-kit/tools/check_rules.py --selftest &&
             python3 -I lib-kit/tools/check_rules.py --step S04 > /dev/null; } || ok=0 ;;
    S12.4)
      local paths=() p
      # only what this plan writes: tools-lib/ and the proposed CI matrix ci/kernel.yml (the rexlib phase has its
      # own kit in rex/rust/; .github/ is kit, the reviewer installs ci/kernel.yml there at the S12 ACCEPT)
      for p in tools-lib ci/kernel.yml; do
        [ -e "$p" ] && paths+=("$p")
      done
      if [ "${#paths[@]}" -gt 0 ] && grep -rniE 'twine|pypi-publish|PYPI|repository-url' "${paths[@]}"; then ok=0; fi ;;
    S12.5) python3 -I lib-kit/tools/check_ci.py ci/kernel.yml || ok=0 ;;
    *) echo "gate.sh has no kit check for $id"; ok=0 ;;
  esac
  [ "$ok" = 1 ]
}

# step_gate SNN: kit checks + the frozen gNN.sh text; every id of STEPS.md needs its (token-signed) OK line.
step_gate() {
  local s="$1" g out id kits want text declared ndecl nok=0 kitok=" "
  g="tests/gates/g${s#S}.sh"; out="run/g${s#S}.out"; : > "$out"
  text="${GTEXT[$s]}"; want="${WANT[$s]}"; kits=" ${KITS[$s]} "
  [ -n "$text" ] || { red "$g missing"; return 0; }
  [ -n "${want// /}" ] || red "no check ids for $s in STEPS.md"
  for id in ${KITS[$s]}; do
    if kit_check "$id" >> "$out" 2>&1; then kitok="$kitok$id "; echo "KIT-OK: $id" >> "$out"; fi
  done
  bash -c "$text" "$g" 3<<< "$NONCE" >> "$out" 2>&1 || red "$g failed (see $out)"
  cat "$out" >> "$LOG"
  same_digest "after $g" || return 1
  grep -q 'NOT IMPLEMENTED' "$out" && red "$g is not implemented yet"
  declared=$(printf '%s\n' "$text" | sed -n 's/^check \(S[0-9][0-9]\.[0-9][0-9]*\) -- .*/\1/p')
  ndecl=$(printf '%s' "$declared" | grep -c . || true)
  for id in $want; do
    case "$kits" in
      *" $id "*) case "$kitok" in *" $id "*) ;; *) red "$s: kit check $id failed" ;; esac; continue ;;
    esac
    grep -qx "$id" <<< "$declared" || { red "$g has no line 'check $id -- <command>'"; continue; }
    if grep -qx "OK: $id $(token "$id")" "$out"; then nok=$((nok + 1)); else red "$s: no 'OK: $id' from check.sh"; fi
  done
  for id in $declared; do
    case " $want " in *" $id "*) case "$kits" in *" $id "*) red "$g checks kit id $id itself" ;; esac ;;
                      *) red "$g checks $id, which is not a check id of $s in STEPS.md" ;; esac
  done
  [ "$nok" = "$ndecl" ] || red "$g: $ndecl check lines but $nok token-signed OK lines (a check did not run or failed)"
  grep -qx "CHECKS: DONE $(token DONE)" "$out" || red "$g: check_done did not run to its end"
  python3 -I lib-kit/tools/check_rules.py --out-markers "$out" | tee -a "$LOG" | grep -q . && red "skip markers in $out"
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

main() {
  freeze_path
  set -uo pipefail
  local step="${1:-}" all="${2:-}" n steps s i branch name
  [[ "$step" =~ ^S[0-9][0-9]$ ]] || { echo "usage: gate.sh SNN [--all]"; return 2; }
  n=$((10#${step#S}))
  RUST="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  cd "$RUST" || return 2
  mkdir -p run
  LOG="run/gate-$step.log"; : > "$LOG"
  rc=0

  section "0 branch"
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo '?')"
  if [ "$branch" != "rust-lib" ]; then
    red "gate runs only on branch rust-lib (current: $branch)"
    echo "GATE: RED" | tee -a "$LOG"; return 1
  fi

  # ---- frozen inputs (read before any executor code runs) ----
  steps="$step"
  if [ "$all" = "--all" ]; then for i in $(seq 1 $((n - 1))); do steps="$steps $(printf 'S%02d' "$i")"; done; fi
  declare -gA WANT KITS SKIPS GTEXT
  for s in $steps; do
    WANT[$s]=$(sed -n "/^## $s /,/^## S[0-9]/p" lib-kit/STEPS.md | grep -oE "\[$s\.[0-9]+\]" | tr -d '[]' | sort -u \
               | tr '\n' ' ')
    KITS[$s]=$(sed -n "/^## $s /,/^## S[0-9]/p" lib-kit/STEPS.md | grep -oE "^- \[$s\.[0-9]+\] \(kit\)" \
               | grep -oE "$s\.[0-9]+" | tr '\n' ' ')
    SKIPS[$s]=$(python3 -I -c "import tomllib,sys;print('\n'.join(tomllib.load(open('lib-kit/budgets.toml','rb'))['skips'].get(sys.argv[1],[])))" "$s")
    GTEXT[$s]=""
    if [ -f "tests/gates/g${s#S}.sh" ]; then GTEXT[$s]="$(cat "tests/gates/g${s#S}.sh"; echo x)"; GTEXT[$s]="${GTEXT[$s]%x}"; fi
  done
  KIT_PATHS=(lib-kit tests/golden tests/lib container service tools docs/PLAN.md docs/PLAN-LIB.md docs/RULES.md
             docs/HOME-RUN.md docs/READING-GUIDE.md include/kiko_kernel.h tests/mock_upstream.py tests/curl/lib.sh
             tests/py/kktest.py tests/py/test_s01_abi.py LICENSE clippy.toml Cargo.toml build.rs .cargo .clippy.toml
             rustfmt.toml .rustfmt.toml rust-toolchain rust-toolchain.toml ../.cargo ../.github
             ../gateway/tests/kiko/test_kikolib_stdlib_only.py)
  while read -r _ name; do KIT_PATHS+=("../$name"); done < <(grep -vE '^(#|$)' lib-kit/KIT.sha256)
  for s in $steps; do KIT_PATHS+=("tests/gates/g${s#S}.sh"); done
  DIGEST0="$(kit_digest)"
  NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"

  section "1 kit files unchanged, commit rules"
  python3 -I lib-kit/tools/check_kit.py > run/kit.out 2>&1 || red "kit changed or commit rules broken (run/kit.out)"
  cat run/kit.out >> "$LOG"; grep -E '^RED' run/kit.out | head -n 20; tail -n 1 run/kit.out

  section "2 kernel base gate (container/convict-gate S14)"
  bash container/convict-gate S14 > run/base.out 2>&1 || red "base gate: see run/base.out (grep RED:)"
  cat run/base.out >> "$LOG"; grep -E '^RED:' run/base.out | head -n 20 || true
  same_digest "after the base gate" || { finish; return 1; }
  python3 -I lib-kit/tools/check_rules.py --counts run/base.out | tee -a "$LOG" | grep -q . \
    && red "base gate pass counts below tests/golden/baseline-counts.json"

  section "3 RULES-N"
  python3 -I lib-kit/tools/check_rules.py --step "$step" > run/rules.out 2>&1 || red "rules (grep '^RED' run/rules.out)"
  cat run/rules.out >> "$LOG"; grep -E '^RED' run/rules.out | head -n 20

  section "4 step gate tests/gates/g${step#S}.sh"
  step_gate "$step" || { finish; return 1; }

  section "5 skip markers in the base gate output (N18)"
  python3 -I lib-kit/tools/check_rules.py --out-markers run/base.out | tee -a "$LOG" | grep -q . \
    && red "skip/xfail/ignored/zero-test markers in run/base.out"
  check_skips "$step" run/base.out

  if [ "$all" = "--all" ]; then
    section "6 replay of earlier step gates"
    for i in $(seq 1 $((n - 1))); do step_gate "$(printf 'S%02d' "$i")" || { finish; return 1; }; done
  fi
  finish
  return "$rc"
}

main "$@"; exit $?
