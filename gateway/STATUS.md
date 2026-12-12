# STATUS - gateway (root files)

Purpose: folder of the kiko gateway. Live code is in the subfolders kiko_lite, kiko_runtime_lib, kikolib (each with its
own STATUS sidecar), plus tools, kiko-lite-dist, demos, examples and tests.

State: done (0.4.0 clean-up; the LiteLLM-era root files are gone)
Evidence:
- Removed in 0.4.0 (commit 6ed4164): `kiko_build.py`, `installer.cfg`, `install.sh`, `kiko.service`, `deb/` and the
  vendored LiteLLM tests. `git ls-files gateway` shows only the live folders and two sample files.

What works:
- Nothing at the root is part of a build. The .deb is made by `packaging/build-deb.sh` (copies kikolib, kiko_lite,
  kiko_runtime_lib), the PyPI wheel by `gateway/tools/kiko_lite_dist.py`, the portable zip by
  `gateway/tools/kiko_lite_bundle.py`. The live systemd unit is `gateway/tools/kiko-lite.service`.
- Not re-run in this pass: the build scripts.

Missing / known gaps:
- `kiko-config.yaml` and `kiko-sample.yaml` stay: they are real-format samples used by the tests
  (`test_kiko_lite_cli.py`, `test_kikolib_yaml_utils.py`) and by `kiko import`. They are in the old LiteLLM-style
  YAML shape that `kiko import` reads once; the live gateway keeps its settings in `kiko.toml` + SQLite
  (`kiko_runtime_lib/README.md`). `kiko-config.yaml:5` names another product's CLI.
- `dist/` is git-ignored and empty; `README.md` is the map of the folder.

Docs accuracy: accurate
- `docs/gateway/DEV.md` and `STRIP-MANIFEST.md` (LiteLLM layout) were removed with the code they described.

Duplicates / overlaps: three distribution routes (`tools/kiko_lite_dist.py` wheel, `tools/kiko_lite_bundle.py` zip,
`packaging/build-deb.sh`) with different kikolib sources (see tools/STATUS.md).

Next steps:
1. Decide whether the two YAML samples move to `gateway/examples/` (the tests name them by path; change both together).

Audited: 2026-12-06 (refreshed after the 0.4.0 clean-up); evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
