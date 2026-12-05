#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S06 - kikolib client side (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S06 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S06.1: `test_kikolib_http/sse/retry/tokens` GREEN with `KIKO_TEST_IMPL=stdlib` and `=kernel`; result lists equal
#   S06.2: `KIKO_HTTP_IMPL=stdlib` forces the fallback (`factory.report()` says stdlib)
#   S06.3: `KIKO_KERNEL_LIB=/nonexistent` -> stdlib + exactly one DEBUG line, no WARNING
#   S06.4: `test_kikolib_stdlib_only.py` GREEN unchanged
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g06.sh"
exit 1
