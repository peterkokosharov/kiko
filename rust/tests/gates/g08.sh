#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S08 - kikolib client side (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S08: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S08 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S08.1: `test_kikolib_http/sse/retry/tokens` GREEN with `KIKO_TEST_IMPL=stdlib` and `=kernel`; pass lists equal
#   S08.2: `KIKO_HTTP_IMPL=stdlib` forces the fallback (`factory.report()` says stdlib)
#   S08.3: `KIKO_KERNEL_LIB=/nonexistent` -> stdlib + exactly one DEBUG line, no WARNING
#   S08.4: `test_kikolib_stdlib_only.py` GREEN unchanged
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g08.sh"
exit 1
