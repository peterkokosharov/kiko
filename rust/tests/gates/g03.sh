#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S03 - gateway, sha1 split, N1 guards, SIZE.md (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S03: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S03 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S03.1: gateway SSE error with a real newline -> one event, one `data:` line, valid JSON
#   S03.2: every function in `src/ws.rs` <= 60 lines (count from `fn` to its closing brace)
#   S03.3: `docs/SIZE.md` limit column equals `budgets.toml` (script compares the numbers)
#   S03.4: (kit) `check_rules.py --step S03` prints `RULES: OK` (N1 is active from here)
#   S03.5: (kit) `check_audit.py --step S03`: no open high/medium row
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g03.sh"
exit 1
