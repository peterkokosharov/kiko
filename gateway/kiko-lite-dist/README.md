<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# gateway/kiko-lite-dist

Packaging files of the PyPI distribution `kiko-lite` (wheel = `kiko_lite` + `kiko_runtime_lib`; depends on `kikolib`).

- `pyproject.toml`: hatchling build; version from `kiko_runtime_lib.__version__`; Python >= 3.12.
- `README-PYPI.md`: the long description shown on PyPI (the smoke tool runs its examples).
- `CHANGES.md`, `LICENSE`.

Build: `python gateway/tools/kiko_lite_dist.py` (needs `build` + `hatchling`; output in `gateway/dist/`, git-ignored).
Check a built wheel: `python gateway/tools/kiko_lite_smoke.py --python <venv python>`. Green = both README examples
start, `/health` answers, exit 0. Not built in this pass. State: `STATUS.md`.
