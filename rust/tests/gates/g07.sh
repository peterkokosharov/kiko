#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S07 - kikolib server side (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S07 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S07.1: `test_kikolib_server*`, `test_kikolib_websocket` GREEN on both impls
#   S07.2: `curl` 413 / 411 / 503 / keep-alive through the kikolib API: output equal on both impls
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g07.sh"
exit 1
