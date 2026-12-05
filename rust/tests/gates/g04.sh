#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S04 - rules made real (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S04: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S04 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S04.1: wrong-handle matrix: every handle kind passed to every function of another kind -> `KK_EINVAL`, no
#       crash; every Python method after `close()` raises `KernelError`
#   S04.2: every write API with `b""` (stream write, ws send text/binary, server body) is a no-op, stream continues
#   S04.3: `tests/budget.sh --dry` prints `LIMIT <name> <value>` equal to `budgets.toml` for every `[lib]`/`[b]`
#       key
#   S04.4: (kit) `check_rules.py --selftest` passes and `check_rules.py --step S04` prints `RULES: OK`
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g04.sh"
exit 1
