#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S16 - fs search (only if S11 said GO) (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S16 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S16.1: fs goldens (from real `_fallback.grep/glob` on a fixture tree) equal
#   S16.2: speedup >= `[a] fs_speedup_x` red
#   S16.3: symlink loop fixture terminates; 1 GB sparse file skipped by the size cap
#   S16.4: free mid-iteration stops the walk < 1 s
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g16.sh"
exit 1
