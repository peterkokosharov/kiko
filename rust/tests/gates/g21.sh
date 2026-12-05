#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S21 - packaging + portability A (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S21: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. No sleep waits (tests/curl/lib.sh); Python
# as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml; helpers in tests/support/.
# After the reviewer's ACCEPT of S21 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S21.1: two fresh venvs (with / without `kiko-kernel` wheel), one prompt against the mock: equal output
#   S21.2: `rexlib.backend_info()` names the right backend in both
#   S21.3: built rexlib wheel tag is `py3-none-any`
#   S21.4: (kit) the S12.4 publish grep (plus `$REX/.github/workflows/*kernel*`) and the S12.5 CI check again
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g21.sh"
exit 1
