#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S12 - ABI 1.1 SSE (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S12 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S12.1: rexlib SSE golden cases (from real `$REX/rexlib/rexlib/wire/sse.py`, script `tests/lib/make_golden_lib.py`) diff 0
#   S12.2: kiko SSE goldens (`tests/golden/sse_*.json`) unchanged and green
#   S12.3: stream of `max_total + 1` bytes -> `KK_ETOOBIG`
#   S12.4: wrapper on a 1.0 library (no `kk_abi_minor`) reports minor 0 and refuses `new2`
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g12.sh"
exit 1
