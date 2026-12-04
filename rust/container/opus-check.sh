#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The step judge: Opus via the owner's Claude Code (`claude -p`) on the HOST, never inside the container.
# Input: rules, task card, ABI header, gate output, Nemotron's review, the step's diff. Output:
# run/reviews/<S>-a<N>-opus.md whose first line is ACCEPT or REJECT. Prints the verdict word (ACCEPT / REJECT /
# ERROR) on stdout; always exit 0. Claude runs in an empty temp dir with editing/shell/web tools disallowed, so it
# can only read what we pipe in. The driver has already checked that no secret value is in the diff.
# Usage: opus-check.sh CRATE_DIR STEP ATTEMPT BASE
# NOT TESTED: check once with HOME-RUN.md step 7.
set -uo pipefail

crate="$1"; s="$2"; n="$3"; base="$4"
out="$crate/run/reviews/$s-a$n-opus.md"
tmp="$(mktemp -d)"
git -C "$crate" diff "$base" HEAD -- . ':(exclude)Cargo.lock' > "$tmp/diff.txt"
lines="$(wc -l < "$tmp/diff.txt")"

{
  cat <<'EOF'
You are the step JUDGE for kiko-kernel: a Rust shared library (cdylib) with a C ABI (include/kiko_kernel.h) that a
Python app drives through ctypes. A free coder model builds it one backlog step at a time. Judge ONE step.
ACCEPT only if all hold:
- every "Tests" item of the card exists as a real test that checks the behaviour (not a trivial assert), on
  both sides where the card says so: Rust test AND Python ctypes test AND the curl check script;
- "Done when" holds; exported functions match the header exactly (names, types, return codes, ownership);
- FFI safety: every exported function wraps its body in the panic guard (catch_unwind -> KK_EPANIC), checks
  NULL pointers, never returns a pointer into freed memory, never frees what the caller owns; every unsafe block
  is inside src/ffi/ and has a "// SAFETY:" comment that is actually true;
- RULES are kept: no secrets in messages/logs, no unwrap/expect on network/file/config data, bounded reads with
  timeouts, functions <= 60 lines, only allowed crates, Python stdlib only, no weakened tests;
- readability (the owner reads this code to learn Rust): each file starts with a "what and why" comment, and
  non-obvious idioms (ownership moves, borrows, lifetimes, Arc/Mutex, `?`, unsafe) get a short comment the
  first time they appear in a file; no clever macros;
- the change stays inside the step.
The second reviewer's text is advisory and may be wrong. The gate output is real (it was run).
Answer format, nothing before it: first line exactly ACCEPT or REJECT. Then at most 15 short lines: for a
REJECT, each line one concrete fix the coder must make (file, what, why); for an ACCEPT, risks for later steps.
EOF
  echo; echo "=== RULES (docs/RULES.md)"; cat "$crate/docs/RULES.md"
  echo; echo "=== TASK CARD"; cat "$crate/run/cards/$s.md"
  echo; echo "=== C ABI CONTRACT (include/kiko_kernel.h)"; cat "$crate/include/kiko_kernel.h"
  echo; echo "=== GATE OUTPUT (last 80 lines)"; tail -n 80 "$crate/run/gates/$s-a$n.txt" 2>/dev/null
  echo; echo "=== SECOND REVIEWER (Nemotron, advisory)"
  cat "$crate/run/reviews/$s-a$n-nemotron.md" 2>/dev/null || echo "(no review written)"
  echo; echo "=== DIFF STAT"; git -C "$crate" diff --stat "$base" HEAD -- .
  echo; echo "=== DIFF ($lines lines; only the first 4000 shown)"; head -n 4000 "$tmp/diff.txt"
  if [ "$lines" -gt 4000 ]; then echo "(diff truncated: the step is too big - say so in your verdict)"; fi
} > "$tmp/prompt.txt"

if (cd "$tmp" && timeout 15m claude -p --model opus \
      --disallowedTools "Bash Edit Write NotebookEdit WebFetch WebSearch Task" < prompt.txt) > "$out" 2> "$tmp/err" \
   && [ -s "$out" ]; then
  verdict="$(head -n 1 "$out" | tr -cd 'A-Za-z' | tr '[:lower:]' '[:upper:]')"
  case "$verdict" in
    ACCEPT*) echo ACCEPT ;;
    *) echo REJECT ;;           # anything unclear counts as REJECT
  esac
else
  { echo "ERROR"; echo "claude -p failed:"; head -c 500 "$tmp/err"; } > "$out"
  echo ERROR
fi
rm -rf "$tmp"
exit 0
