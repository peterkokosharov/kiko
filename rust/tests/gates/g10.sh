#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S10 - packaging B (prepare only; no publish) (lib-kit/STEPS.md). Skeleton from S00: it FAILS until the implementer writes the checks.
# Print exactly "OK: <id>" per passed check; exit non-zero on any failure; no sleep waits (use
# tests/curl/lib.sh); Python as "python3 -X dev -W error"; limits only from lib-kit/budgets.toml.
# After the Opus ACCEPT of S10 this file is frozen (added to lib-kit/KIT.sha256).
# Checks:
#   S10.1: `auditwheel show` (dev venv) reports the planned tag for the built wheel
#   S10.2: fresh venv, `pip install --no-index` the wheel + kikolib: `kikolib.factory.report()` says kernel
#   S10.3: `install.sh --prefix $TMP` then `uninstall.sh --prefix $TMP` -> empty tree
#   S10.4: `grep -rE 'twine|upload|PYPI_TOKEN' tools-lib .github` finds nothing
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
echo "NOT IMPLEMENTED: tests/gates/g10.sh"
exit 1
