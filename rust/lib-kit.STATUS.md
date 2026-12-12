<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# STATUS - rust/lib-kit (sidecar; also covers lib-kit/reviews)

Sidecar: `rust/lib-kit/` is hash-checked; no file may be added inside it. Longer section: "rust/lib-kit" in [STATUS.md](STATUS.md).

State: partial - kit built and hardened through round 4, not yet used (no `rust/KIT_START`, no branch `rust-lib`).
`lib-kit/reviews/`: only its README (`reviews/SNN-*.md` finding files appear when a step is reviewed; none yet).
Checked 2026-12-12 (pure Python, run from `rust/`):
- `python -I lib-kit/tools/check_rules.py --selftest` -> "all planted bugs caught, no false positive (164 rule samples)".
- `python -I lib-kit/tools/check_kit.py` -> RED, 4 lines, none caused by the kit scripts themselves:
  `kit changed rust/docs/PLAN.md` (edited by the 0.4.0 docs commit 92c983c after the last KIT commit);
  two unlisted files in `.github/workflows/` (README.md, STATUS.md, added by documentation work; `.github/` is all kit);
  `KIT_START` missing (expected). A reviewer "KIT:" commit must re-hash PLAN.md and list or remove the two files
  before any kit run.
- `selftest_kit.py`, `selftest_redteam.py`, `check_audit.py` were not run (slow or need a step argument).
Last checked: 2026-12-12
