<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# STATUS - rust/tests

Purpose: acceptance tests for the kernel and the gates for the lib-kit steps (details also in `../STATUS.md`).
State: partial. Python tests for S01-S12 and S15-S18 (15 files, 52 test functions, counted with grep); curl scripts
s01-s14 without s08 (13 scripts + `lib.sh` + 6 `*_app.py`); gates g01-g12 are skeletons that fail by design.
Not verified: no test was run in this check (no cargo, Windows); the files were only listed and counted.
Open items: no test for the open AUDIT rows; no kikolib parity fixture yet; S08 has neither a curl nor a py test.
Doc mismatch: PLAN/STEPS mention neither tests S15-S18 nor `tests/support/` (named in gate headers; it does not exist).
Last checked: 2026-12-12
