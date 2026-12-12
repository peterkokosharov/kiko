<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# gateway/tools

Build, install and check tools of the gateway. Details and test coverage: `STATUS.md`.

| File | What |
|---|---|
| `kiko_lite_dist.py` | builds the PyPI wheel `kiko-lite` from git-tracked files (needs `build` + `hatchling`) |
| `kiko_lite_smoke.py` | runs the wheel README examples with `--python <venv python>` |
| `kiko_lite_bundle.py` | builds the portable zip |
| `kikolib_manifest.py` | writes/checks `kikolib/SHA256SUMS` |
| `install-service.sh`, `kiko-lite.service` | systemd unit and installer (portable zip) |
| `linux_keystore_check.py` | checks the Linux keystore backends |
| `kiko_lite_tests_conftest.py` | template copied into the zip as `tests/kiko/conftest.py` (not a test) |
| `kiko_verify_day.py` | no caller found; possibly dead |

Tests: `tests/kiko/test_kiko_lite_bundle.py`, `test_lib_kiko_e2e.py`, `test_kikolib_manifest.py`,
`test_kiko_service_unit.py`, `test_linux_keystore_check.py`. Green = exit 0. The tools themselves were not run in
this pass.
