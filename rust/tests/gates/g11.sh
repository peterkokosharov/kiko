#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S11 - rexlib baseline (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S11 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S11.1: bench prints `BENCH <name> <value> <unit>` lines; two runs within `[bench] max_spread_pct`
#   S11.2: `REXLIB-BASELINE.md` has a number for every `[a]` key and one GO/DROP per port
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g11.sh"
exit 1
