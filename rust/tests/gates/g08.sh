#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S08 - kiko-lite end to end (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S08 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S08.1: `gateway/tests/kiko` GREEN on both impls (same pass list)
#   S08.2: `/health`, `/v1/models`, a stream: byte-equal to the mock on both impls
#   S08.3: SIGTERM mid-stream -> exit 0, no traceback
#   S08.4: canary key `test-key-canary-0001` never in stderr or logs
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g08.sh"
exit 1
