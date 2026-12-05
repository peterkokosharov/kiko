#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S10 - kiko-lite end to end (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S10: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S10 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S10.1: `gateway/tests/kiko` GREEN on both impls (same pass list)
#   S10.2: `/health`, `/v1/models`, a stream: byte-equal to the mock on both impls
#   S10.3: SIGTERM mid-stream -> exit 0, no traceback
#   S10.4: canary key `test-key-canary-0001` never in stderr or logs
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g10.sh"
exit 1
