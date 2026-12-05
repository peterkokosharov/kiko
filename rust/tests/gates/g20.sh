#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S20 - docs + hand-over (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S20 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S20.1: `bash lib-kit/tools/gate.sh S19 --all` GREEN (every earlier gate replayed)
#   S20.2: every doc link in the new docs resolves to a file
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g20.sh"
exit 1
