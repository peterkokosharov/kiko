# STATUS - gateway (root files)

Purpose: folder of the kiko gateway. Live code is the subfolders kiko_lite, kiko_runtime_lib, kikolib; the loose
files at this level are leftovers of an earlier LiteLLM-based gateway (the "0.2.0 era").

State: partial (live packages inside; root files stale)
Evidence:
- `git log -1 -- gateway/` = 6f3ce68 2026-12-05 (a KIT commit under tests, not the root files)
- root files last real change: 2026-11-24 (install.sh, installer.cfg, kiko.service, kiko-config.yaml,
  kiko-sample.yaml); `kiko_build.py` only got header edits on 2026-12-04 (a813e0a)

What works:
- Nothing at the root is part of a current build. The .deb is made by `packaging/build-deb.sh:40-43` (copies
  kikolib, kiko_lite, kiko_runtime_lib), the PyPI wheel by `gateway/tools/kiko_lite_dist.py`, the portable zip by
  `gateway/tools/kiko_lite_bundle.py`. Not one of them reads a root file (checked with git grep outside docs/tests).

Missing / known gaps (stale or dead):
- `kiko_build.py:20-25` VERSION 0.2.0, builds kiko-w/-l/-p zips from `releases/` (folder does not exist) and
  `kiko-sample.yaml`; header uses an `LLM:` line (not the `AI models:` rule). Dead.
- `installer.cfg:6-8` entry point `litellm.proxy.kiko_server:run_server`, packages fastapi/uvicorn/uvloop, files
  `commands.txt` (absent) and `releases\kiko-w-0.2.0.zip` (absent). Dead.
- `kiko.service:6` ExecStart `/usr/bin/python3.12 /usr/local/bin/kiko --config %h/.kircho/kiko-config.yaml`;
  `install.sh:9` runs `kiko --init-db` and pip-installs `kiko-*.whl`. Dead; the live unit is
  `gateway/tools/kiko-lite.service`.
- `kiko-config.yaml`, `kiko-sample.yaml`: LiteLLM `model_list` / `litellm_params` format; the live gateway uses
  `kiko.toml` + SQLite (`kiko_runtime_lib/README.md`, home rule). `kiko-config.yaml:5` names another product's CLI.
- `.pytest_cache/` exists on disk (untracked); `dist/` is git-ignored (`.gitignore:12`) and empty of tracked files.
- No README at this level; a reader cannot tell which subfolder is live.

Docs accuracy: partly stale
- `docs/design/2026-12-04-lib-kiko.md` calls `gateway/pyproject.toml` a stale fork file; it is not tracked any more
  (the note itself is out of date).
- `docs/gateway/DEV.md`, `docs/gateway/STRIP-MANIFEST.md` still describe the LiteLLM layout (see docs audit).

Duplicates / overlaps: `kiko_build.py` + `deb/` vs `packaging/build-deb.sh` + `tools/kiko_lite_bundle.py`;
`kiko.service`/`install.sh` vs `tools/kiko-lite.service`/`tools/install-service.sh`.

Next steps:
1. Remove (or move to an `archive/` note) kiko_build.py, installer.cfg, install.sh, kiko.service, kiko-config.yaml,
   kiko-sample.yaml and `deb/`, after checking `tests/kiko/test_kiko_portable_build.py` and `test_linux_packaging.py`
   (they mention the legacy names).
2. Add a 10-line `gateway/README.md` pointing to kiko_lite, kiko_runtime_lib, kikolib, tools.

Audited: 2026-12-06, read-only; evidence = file:line / git log
