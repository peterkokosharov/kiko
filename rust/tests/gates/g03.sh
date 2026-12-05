#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S03 - process safety (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S03 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S03.1: Python with `signal.signal(SIGPIPE, SIG_DFL)` writes 100x to a closed client; process alive, exit 0
#   S03.2: `os.fork()` child calls a client and a server method -> `KernelError` code `KK_ESTATE` within 1 s (whole test under `timeout 3`)
#   S03.3: `grep` proves no `signal(`/`sigaction` in `src/`
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g03.sh"
exit 1
