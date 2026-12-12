<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# STATUS - rust/tests/py

Purpose: Python tests of every built step.
State: partial. 15 test files, 52 `def test_` (grep count); steps S01-S12 (no S08) and S15-S18.
Not verified: nothing was run (needs cargo build and Unix).
Open items: no tests yet for the open AUDIT rows (C3, C5, M1, M2, M5, L1); lib-kit gate tests `test_gNN_*.py` do not exist.
Doc mismatch: PLAN.md/STEPS.md do not list S15-S18.
Last checked: 2026-12-12
