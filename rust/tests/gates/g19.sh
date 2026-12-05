#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S19 - packaging + portability A (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S19 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S19.1: two fresh venvs (with / without `kiko-kernel` wheel), one prompt against the mock: equal output
#   S19.2: `rexlib.backend_info()` names the right backend in both
#   S19.3: built rexlib wheel tag is `py3-none-any`
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g19.sh"
exit 1
