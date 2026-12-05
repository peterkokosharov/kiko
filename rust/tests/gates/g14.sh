#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S14 - ABI 1.1 SSE (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S14: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. No sleep waits (tests/curl/lib.sh); Python
# as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml; helpers in tests/support/.
# After the reviewer's ACCEPT of S14 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S14.1: rexlib SSE golden cases (from real `$REX/rexlib/rexlib/wire/sse.py`, script
#       `tests/support/make_golden_lib.py`, output in `tests/data/`) diff 0
#   S14.2: kiko SSE goldens (`tests/golden/sse_*.json`) unchanged and green
#   S14.3: stream of `max_total + 1` bytes -> `KK_ETOOBIG`
#   S14.4: wrapper on a 1.0 library (no `kk_abi_minor`) reports minor 0 and refuses `new2`. The 1.0 library is
#       BUILT by the test from the S00 kit commit (the commit whose subject starts `S00: lib kit for kikolib/rexlib
#       on the Rust kernel`, found with `git log --grep`): `git worktree add "$TMP/abi10" <that sha>`, `cargo build
#       --release` there, worktree removed afterwards. Never a downloaded or hand-made binary.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g14.sh"
exit 1
