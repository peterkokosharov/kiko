#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S05 - process safety (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S05: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S05 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S05.1: Python with `signal.signal(SIGPIPE, SIG_DFL)` writes 100x to a closed client; process alive, exit 0
#   S05.2: `os.fork()` child calls a client and a server method -> `KernelError` code `KK_ESTATE` within 1 s (whole
#       test under `timeout 3`)
#   S05.3: `grep` proves no `signal(`/`sigaction` in `src/`
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g05.sh"
exit 1
