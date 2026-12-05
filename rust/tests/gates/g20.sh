#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S20 - budgets A (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S20: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. No sleep waits (tests/curl/lib.sh); Python
# as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml; helpers in tests/support/.
# After the reviewer's ACCEPT of S20 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S20.1: every `[a]` budget prints `BUDGET ... OK` against `REXLIB-BASELINE.md`
#   S20.2: soak 1000 turns within budget; every Phase A gate `flake_repeats` times GREEN
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g20.sh"
exit 1
