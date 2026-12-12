<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tools (sidecar README)

Sidecar: `rust/tools/` is hash-checked (`lib-kit/KIT.sha256`); no file may be added inside it. State: section
"rust/tools" in [STATUS.md](STATUS.md).

Only `make_golden.py`: writes `tests/golden/*.json` from the real kikolib so the kernel is tested against the Python
behaviour it replaces. kikolib is taken from `$KIKOLIB_DIR` (the folder holding `kikolib/`), else `../gateway`.
Run `python3 tools/make_golden.py` from `rust/` ONLY by the reviewer: it rewrites hash-checked goldens, so a run
must be followed by a "KIT:" commit and `check_kit.py --update`. Not run in this check.
