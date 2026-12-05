#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# Gate S12 - packaging B (prepare only; no publish) (lib-kit/STEPS.md). Kit skeleton: it FAILS until the implementer writes the checks
# in the commit "S12: tests - ...". Rules (STEPS.md, rules for every step 2): keep this comment block;
# source tests/lib/check.sh; one 'check <id> -- <command>' per id below that is not marked (kit) (gate.sh runs
# those itself); then check_done. Never print an OK line yourself. Commands only as RULES-N.md G1 allows
# (python3 -X dev -W error FILES, python3 -X dev -W error -m pytest -q FILES, cargo test, bash KITSCRIPT); a check
# that passes no test is RED. No sleep waits (tests/curl/lib.sh); limits only from lib-kit/budgets.toml; helpers
# in tests/support/.
# After the reviewer's ACCEPT of S12 this file is frozen (listed in lib-kit/KIT.sha256).
# Checks:
#   S12.1: `auditwheel show` (dev venv) reports the planned tag for the built wheel
#   S12.2: fresh venv, `pip install --no-index` the wheel + kikolib: `kikolib.factory.report()` says kernel
#   S12.3: `install.sh --prefix $TMP` then `uninstall.sh --prefix $TMP` -> empty tree
#   S12.4: (kit) `grep -rniE 'twine|pypi-publish|PYPI|repository-url' tools-lib ci/kernel.yml` finds nothing
#   S12.5: (kit) `check_ci.py ci/kernel.yml`: no `continue-on-error`, no `|| true` / `|| :`, no
#       `if:` except `if: always()` / `if: failure()` (report and upload steps), no `--skip`/`--exclude`/`-k`
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/rust"
echo "NOT IMPLEMENTED: tests/gates/g12.sh"
exit 1
