#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S14 - streaming + cancel (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S14 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S14.1: `test_rexlib_streaming`, `test_rexlib_loop_streaming`, `test_rexlib_gateway_stream` GREEN both backends
#   S14.2: stop after 2 chunks -> mock connection closed < 1 s (`/mock/stats`)
#   S14.3: trickle stream 3x the idle limit with data every 0.2x completes; silence 1.5x fails with timeout
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g14.sh"
exit 1
