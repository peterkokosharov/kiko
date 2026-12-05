#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S02 - rules made real (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S02 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S02.1: wrong-handle matrix: every handle kind passed to every function of another kind -> `KK_EINVAL`, no crash
#   S02.2: every write API with `b""` (stream write, ws send text/binary, server body) is a no-op, stream continues
#   S02.3: `tests/budget.sh --dry` prints `LIMIT <name> <value>` equal to `budgets.toml` for every `[lib]`/`[b]` key
#   S02.4: `check_rules.py --selftest` passes and `check_rules.py --step S02` prints `RULES: OK`
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g02.sh"
exit 1
