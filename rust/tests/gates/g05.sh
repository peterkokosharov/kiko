#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S05 - portable code (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S05 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S05.1: default build links system `libcurl.so.4`; `bundled-curl` build has no `libcurl` NEEDED
#   S05.2: `bundled-curl` `.so` fetches `https://127.0.0.1:<port>` from a stdlib `ssl` mock with a test CA via `SSL_CERT_FILE`; without the CA -> `KK_ETLS`
#   S05.3: `.so` sizes within `[lib]` budgets (both builds)
#   S05.4: `grep -c /proc src` = 0
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g05.sh"
exit 1
