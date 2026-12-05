#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S18 - fs search (only if S13 said GO) (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S18: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. No sleep waits (tests/curl/lib.sh); Python
# as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml; helpers in tests/support/.
# After the reviewer's ACCEPT of S18 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S18.1: fs goldens (from real `_fallback.grep/glob` on a fixture tree; literal and regex patterns) equal
#   S18.2: speedup >= `[a] fs_speedup_x` red (literal patterns)
#   S18.3: symlink loop fixture terminates; 1 GB sparse file skipped by the size cap
#   S18.4: free mid-iteration stops the walk < 1 s
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g18.sh"
exit 1
