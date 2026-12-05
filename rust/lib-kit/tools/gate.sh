#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The gate for one lib step (lib-kit/STEPS.md). KIT-OWNED; the implementer never edits it.
# Usage (from anywhere):  bash lib-kit/tools/gate.sh S01          one step
#                         bash lib-kit/tools/gate.sh S09 --all    plus a replay of every earlier step gate
# Runs: 1 kit unchanged (check_kit.py), 2 the kernel base gate (container/convict-gate S14: fmt, clippy -D
# warnings, cargo test, release build, size, NEEDED libs, exported symbols == header, Python tests, curl checks,
# stdlib only, file size, no ignore/allow), 3 RULES-N (check_rules.py), 4 tests/gates/gNN.sh, which must print
# "OK: SNN.k" for every check id [SNN.k] that STEPS.md lists for the step, 5 SKIPPED lines only from the
# step's allow-list in budgets.toml [skips]. A SKIP is never a pass (N15).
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

section "1 kit files unchanged"
python3 -I lib-kit/tools/check_kit.py 2>&1 | tee -a "$LOG" | tail -n 3
[ "${PIPESTATUS[0]}" = 0 ] || red "kit changed (lib-kit/KIT.sha256)"

section "2 kernel base gate (container/convict-gate S14)"
bash container/convict-gate S14 >> "$LOG" 2>&1 || red "base gate: see $LOG (grep RED:)"
grep -E '^RED:' "$LOG" | grep -v '^RED: base gate' || true

section "3 RULES-N"
python3 -I lib-kit/tools/check_rules.py --step "$step" > run/rules.out 2>&1 || red "rules (grep '^RED' run/rules.out)"
cat run/rules.out >> "$LOG"; grep -E '^RED' run/rules.out | head -n 20

# step_gate SNN: run tests/gates/gNN.sh and compare its OK lines with the ids in STEPS.md.
step_gate() {
  local s="$1" g out want id
  g="tests/gates/g${s#S}.sh"; out="run/g${s#S}.out"
  [ -f "$g" ] || { red "$g missing"; return; }
  bash "$g" > "$out" 2>&1 || red "$g failed (see $out)"
  cat "$out" >> "$LOG"
  grep -q 'NOT IMPLEMENTED' "$out" && red "$g is not implemented yet"
  want=$(sed -n "/^## $s /,/^## S[0-9]/p" lib-kit/STEPS.md | grep -oE "\[$s\.[0-9]+\]" | tr -d '[]' | sort -u)
  [ -n "$want" ] || red "no check ids for $s in STEPS.md"
  for id in $want; do grep -qx "OK: $id" "$out" || red "$g did not print 'OK: $id'"; done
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
check_skips "$step" "$LOG"

if [ "$all" = "--all" ]; then
  section "5 replay of earlier step gates"
  for i in $(seq 1 $((n - 1))); do step_gate "$(printf 'S%02d' "$i")"; done
fi

if [ "$rc" = 0 ]; then echo "GATE: GREEN" | tee -a "$LOG"; else echo "GATE: RED" | tee -a "$LOG"; fi
exit "$rc"
