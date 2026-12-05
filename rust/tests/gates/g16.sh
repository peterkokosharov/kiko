#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S16 - streaming + cancel (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S16: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. No sleep waits (tests/curl/lib.sh); Python
# as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml; helpers in tests/support/.
# After the reviewer's ACCEPT of S16 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S16.1: `test_rexlib_streaming`, `test_rexlib_loop_streaming`, `test_rexlib_gateway_stream` GREEN both backends
#   S16.2: stop after 2 chunks -> mock connection closed < 1 s (`/mock/stats`)
#   S16.3: trickle stream 3x the idle limit with data every 0.2x completes; silence 1.5x fails with timeout
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g16.sh"
exit 1
