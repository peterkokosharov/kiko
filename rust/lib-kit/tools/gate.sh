#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The gate for one lib step (lib-kit/STEPS.md). KIT-OWNED; the implementer never edits it.
# Usage (from anywhere, on branch rust-lib only):  bash lib-kit/tools/gate.sh S01          one step
#                                                 bash lib-kit/tools/gate.sh S11 --all    plus every earlier gate
# Runs: 0 branch is rust-lib, 1 kit unchanged + commit rules (check_kit.py), 2 the kernel base gate
# (container/convict-gate S14: fmt, clippy -D warnings, cargo test, release build, size, NEEDED libs, exported
# symbols == header, Python tests, curl checks, stdlib only, file size, no ignore/allow), 3 RULES-N
# (check_rules.py), 4 the step gate: the "(kit)" ids of the step are run here, every other id [SNN.k] of STEPS.md
# needs a line "check SNN.k -- ..." in tests/gates/gNN.sh and the line "OK: SNN.k" that tests/lib/check.sh prints,
# 5 no skip/xfail/ignored marker in any test output (N18), 6 SKIPPED lines only from the step's allow-list in
# budgets.toml [skips] (N15). A SKIP is never a pass.
# The evidence the reviewer trusts is the CI run of .github/workflows/kernel-gates.yml, not run/ logs.
# Full log: run/gate-SNN.log. Last line: "GATE: GREEN" or "GATE: RED".
set -uo pipefail
step="${1:?usage: gate.sh SNN [--all]}"; all="${2:-}"
[[ "$step" =~ ^S[0-9][0-9]$ ]] || { echo "usage: gate.sh SNN [--all]"; exit 2; }
n=$((10#${step#S}))
RUST="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$RUST"
mkdir -p run
LOG="run/gate-$step.log"; : > "$LOG"
rc=0
red() { echo "RED: $*" | tee -a "$LOG"; rc=1; }
section() { echo "== $*" | tee -a "$LOG"; }

section "0 branch"
branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo '?')"
if [ "$branch" != "rust-lib" ]; then
  red "gate runs only on branch rust-lib (current: $branch)"
  echo "GATE: RED" | tee -a "$LOG"; exit 1
fi

section "1 kit files unchanged, commit rules"
python3 -I lib-kit/tools/check_kit.py > run/kit.out 2>&1 || red "kit changed or commit rules broken (run/kit.out)"
cat run/kit.out >> "$LOG"; grep -E '^RED' run/kit.out | head -n 20; tail -n 1 run/kit.out

section "2 kernel base gate (container/convict-gate S14)"
bash container/convict-gate S14 > run/base.out 2>&1 || red "base gate: see run/base.out (grep RED:)"
cat run/base.out >> "$LOG"; grep -E '^RED:' run/base.out | head -n 20 || true

section "3 RULES-N"
python3 -I lib-kit/tools/check_rules.py --step "$step" > run/rules.out 2>&1 || red "rules (grep '^RED' run/rules.out)"
cat run/rules.out >> "$LOG"; grep -E '^RED' run/rules.out | head -n 20

# kit_ids SNN: the check ids of SNN that STEPS.md marks "(kit)".
kit_ids() { sed -n "/^## $1 /,/^## S[0-9]/p" lib-kit/STEPS.md | grep -oE "^- \[$1\.[0-9]+\] \(kit\)" | grep -oE "$1\.[0-9]+"; }

# kit_check ID: the checks gate.sh runs itself (STEPS.md "(kit)"); prints "OK: ID" only when they pass.
kit_check() {
  local id="$1" ok=1 wf
  case "$id" in
    S01.6) python3 -I lib-kit/tools/check_audit.py --step S01 || ok=0 ;;
    S03.4) python3 -I lib-kit/tools/check_rules.py --step S03 > /dev/null || ok=0 ;;
    S03.5) python3 -I lib-kit/tools/check_audit.py --step S03 || ok=0 ;;
    S04.4) { python3 -I lib-kit/tools/check_rules.py --selftest &&
             python3 -I lib-kit/tools/check_rules.py --step S04 > /dev/null; } || ok=0 ;;
    S12.4|S21.4)
      local paths=() p
      # only what this plan writes: tools-lib/, kiko kernel*.yml, rex *kernel* workflows (rex's own publish
      # workflows for rexlib/lib-rex exist since before this plan and are the owner's)
      for p in tools-lib ../.github/workflows/kernel*.yml "${REX:-../../rex}"/.github/workflows/*kernel*; do
        [ -e "$p" ] && paths+=("$p")
      done
      if [ "${#paths[@]}" -gt 0 ] && grep -rniE 'twine|pypi-publish|PYPI|repository-url' "${paths[@]}"; then ok=0; fi
      if [ "$id" = S21.4 ]; then python3 -I lib-kit/tools/check_ci.py ../.github/workflows/kernel.yml || ok=0; fi ;;
    S12.5) python3 -I lib-kit/tools/check_ci.py ../.github/workflows/kernel.yml || ok=0 ;;
    *) echo "gate.sh has no kit check for $id"; ok=0 ;;
  esac
  [ "$ok" = 1 ] && echo "OK: $id"
  return 0
}

# step_gate SNN: kit checks + tests/gates/gNN.sh; every id of STEPS.md needs its OK line.
step_gate() {
  local s="$1" g out want kits id
  g="tests/gates/g${s#S}.sh"; out="run/g${s#S}.out"
  [ -f "$g" ] || { red "$g missing"; return; }
  kits=$(kit_ids "$s" | tr '\n' ' ')
  { for id in $kits; do kit_check "$id"; done; } > "$out" 2>&1
  bash "$g" >> "$out" 2>&1 || red "$g failed (see $out)"
  cat "$out" >> "$LOG"
  grep -q 'NOT IMPLEMENTED' "$out" && red "$g is not implemented yet"
  want=$(sed -n "/^## $s /,/^## S[0-9]/p" lib-kit/STEPS.md | grep -oE "\[$s\.[0-9]+\]" | tr -d '[]' | sort -u)
  [ -n "$want" ] || red "no check ids for $s in STEPS.md"
  for id in $want; do
    grep -qx "OK: $id" "$out" || red "$s: no 'OK: $id'"
    case " $kits " in *" $id "*) continue ;; esac
    grep -qE "^[[:space:]]*check[[:space:]]+${id//./\\.}[[:space:]]+--[[:space:]]" "$g" \
      || red "$g has no line 'check $id -- <command>'"
  done
  python3 -I lib-kit/tools/check_rules.py --out-markers "$out" | tee -a "$LOG" | grep -q . && red "skip markers in $out"
  check_skips "$s" "$out"
}

# check_skips SNN FILE: every "SKIPPED: x" in FILE must be allowed for SNN in budgets.toml [skips].
check_skips() {
  local s="$1" f="$2" allowed line
  allowed=$(python3 -I -c "import tomllib,sys;print('\n'.join(tomllib.load(open('lib-kit/budgets.toml','rb'))['skips'].get(sys.argv[1],[])))" "$s")
  while IFS= read -r line; do
    grep -qxF "${line#*SKIPPED: }" <<< "$allowed" || red "not allowed for $s: $line"
  done < <(grep -oE 'SKIPPED: .*' "$f" || true)
}

section "4 step gate tests/gates/g${step#S}.sh"
step_gate "$step"

section "5 skip markers in the base gate output (N18)"
python3 -I lib-kit/tools/check_rules.py --out-markers run/base.out | tee -a "$LOG" | grep -q . \
  && red "skip/xfail/ignored markers in run/base.out"
check_skips "$step" run/base.out

if [ "$all" = "--all" ]; then
  section "6 replay of earlier step gates"
  for i in $(seq 1 $((n - 1))); do step_gate "$(printf 'S%02d' "$i")"; done
fi

if [ "$rc" = 0 ]; then echo "GATE: GREEN" | tee -a "$LOG"; else echo "GATE: RED" | tee -a "$LOG"; fi
exit "$rc"
