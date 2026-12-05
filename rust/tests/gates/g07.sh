#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S07 - portable code (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S07: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S07 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S07.1: default build links system `libcurl.so.4`; `bundled-curl` build has no `libcurl` NEEDED
#   S07.2: `bundled-curl` `.so` fetches `https://127.0.0.1:<port>` from a stdlib `ssl` mock serving
#       `tests/golden/tls/server.pem` with `SSL_CERT_FILE=tests/golden/tls/test-ca.pem`; without it -> `KK_ETLS`
#   S07.3: `.so` sizes within `[lib]` budgets (both builds)
#   S07.4: `grep -c /proc src` = 0
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g07.sh"
exit 1
