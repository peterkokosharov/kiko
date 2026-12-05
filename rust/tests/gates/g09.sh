#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S09 - budgets B (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S09 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S09.1: every `[b]` and `[lib] load_ms` budget prints `BUDGET <name> <value> <red> OK` on impl kernel
#   S09.2: soak `[runs] soak_requests` streams: growth and fds within budget
#   S09.3: every curl script and `g01..g08` run `[runs] flake_repeats` times GREEN (N13)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g09.sh"
exit 1
