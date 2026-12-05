#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S18 - budgets A (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S18 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S18.1: every `[a]` budget prints `BUDGET ... OK` against `REXLIB-BASELINE.md`
#   S18.2: soak 1000 turns within budget; every Phase A gate `flake_repeats` times GREEN
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g18.sh"
exit 1
