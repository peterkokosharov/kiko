#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S13 - rexlib HTTP backend (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S13 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S13.1: all `$REX/tests/test_rexlib_*` GREEN with both backends, same pass list
#   S13.2: canary key and query string never in any error message
#   S13.3: plain http to a non-loopback host refused before any byte (both backends)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g13.sh"
exit 1
