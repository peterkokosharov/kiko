#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S11 - budgets B (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S11: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S11 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S11.1: every `[b]` and `[lib] load_ms` budget prints `BUDGET <name> <value> <red> OK` on impl kernel
#   S11.2: soak `[runs] soak_requests` streams: growth and fds within budget
#   S11.3: every curl script and `g01..g10` run `[runs] flake_repeats` times GREEN (N13)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g11.sh"
exit 1
