# STATUS - gateway/tools

Purpose: build, install and check tools of the gateway: PyPI dist, portable zip, systemd service, manifests.

State: partial (7 live tools, 2 legacy, 1 doubtful)
Evidence:
- `git log -1 -- gateway/tools` = 1748a5e 2026-12-04 "kiko-lite dist: SHA256SUMS, ... wheel smoke test"
- sizes: kiko_lite_bundle.py 253 lines, kiko_lite_dist.py 87, kiko_lite_smoke.py 106, kikolib_manifest.py 67,
  linux_keystore_check.py 521, kiko_verify_day.py 89, install-service.sh 124, kiko-lite.service 27

What works:
- `kiko_lite_dist.py` (PyPI wheel, used by CI `kiko-lite-pypi.yml:43`) and `kiko_lite_smoke.py` (CI line 58, and
  `tests/kiko/test_lib_kiko_e2e.py:357`); `kikolib_manifest.py` (CI + Windows installer); `kiko_lite_bundle.py`
  (tested by `tests/kiko/test_kiko_lite_bundle.py`); `install-service.sh` + `kiko-lite.service`
  (`test_kiko_service_unit.py`). Per-file test results: see gateway/tests/STATUS.md. Tools not run here.

Missing / known gaps:
- `kiko_verify_day.py` (last change 6f0290e 2026-11-09) has no caller in git outside itself; header uses an `LLM:` line.
  Possibly dead.
- `kiko-lite.service` and `install-service.sh` are shipped only in the portable zip
  (`kiko_lite_bundle.py:48-52`), the .deb uses `tray/tools/kiko` instead - two ways to install the service.
- Header formats: `LLM:` (kiko_lite_bundle.py:4, kiko_lite_tests_conftest.py:4, install-service.sh:4,
  kiko-lite.service:4, kiko_verify_day.py:4) vs the `AI models:` rule.
- `kiko_lite_tests_conftest.py` is a 30-line file that is only copied into the zip as `tests/kiko/conftest.py`
  (`kiko_lite_bundle.py:54`); its name looks like a test but it is a template.
- `kiko_lite_bundle.py:24` and `:54` still talk about litellm fixtures of the repo conftest (true, see tests).

Docs accuracy: partly stale - README.md added 2026-12-12; the usage docstrings in the files are accurate.
`docs/gateway/DEV.md` (old build) was removed in 0.4.0.

Duplicates / overlaps: three distribution routes (wheel, zip, .deb) with different kikolib sources.

Next steps:
1. Decide on `kiko_verify_day.py` (document or delete). 2. Normalise headers. 3. Add a 15-line README listing
   which tool serves which release route.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
