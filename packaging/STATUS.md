# STATUS - packaging

Purpose: build scripts for the Linux packages: build-deb.sh (gateway), build-tray-gtk3-deb.sh (GTK3 tray); pkgkit = Windows zip kit.

State: partial
Evidence:
- git log -1 -- packaging: 4047a02 2026-11-28 (kiko_runtime_lib added to the .deb)
- build-deb.sh:9 VER default 0.3.0; build-tray-gtk3-deb.sh:8 VER default 0.1.0

What ships where:
- Linux .deb `kiko` (arch all): copies gateway/kikolib, kiko_lite, kiko_runtime_lib and tray/tools (build-deb.sh:40-43). Not web/, not spy/.
- Linux .deb `kiko-tray-gtk3` (amd64): built from the CMake GTK3 tray.
- Windows installer (tools/win, not packaging): kikolib from PyPI, gateway files from another repo at HEAD, kiko-lite bundle, trays.
- PyPI wheels: kikolib and kiko-lite via the workflows below. web/ and spy/ ship nowhere.

Missing / known gaps:
- Version mismatch: .deb is 0.3.0 (build-deb.sh:9) but contains kiko_runtime_lib 0.4.0 (gateway/kiko_runtime_lib/__init__.py:35); CHANGELOG says "Unreleased (planned 0.4.0)".
- `Depends: python3 (>= 3.10)` (build-deb.sh control block) vs kikolib requires-python >=3.11 and kiko-lite >=3.12 (gateway/kikolib/pyproject.toml:20, gateway/kiko-lite-dist/pyproject.toml:20): the .deb can install on an interpreter too old to run it.
- Windows chain pulls gateway files from a separate repository at git HEAD (tools/win/install.py:110-120): not reproducible.
- Local branch refactor/cli-complexity: 24 commits ahead of main, 228 behind, 61 files changed (git rev-list --count, git diff --stat); last commit 5485301 2026-11-26. Unmerged and far behind; merge or drop is an owner decision.
- Tags: CHANGELOG.md:7-8 lists only kikolib-v0.2.1 and pkgkit-v0.1.0; kikolib-v0.3.1 and v0.3.2 also exist.
- No test for the .deb builds.

Docs accuracy: partly stale
- README.md:18-20 names kiko_0.3.0 and tray 0.1.0 files, matching the scripts but not the runtime library version inside.

Duplicates / overlaps: legacy gateway/deb/kiko_0.2.0_amd64 and gateway/kiko_build.py are superseded by build-deb.sh.

Next steps:
1. Align the .deb version with kiko_runtime_lib; raise Depends to python3 (>= 3.12) or lower the wheels' floor.
2. Pin the external inputs of the Windows installer.
3. Decide the fate of refactor/cli-complexity.

Audited: 2026-12-06, read-only; evidence = file:line / git log

CI (.github): see the "CI (.github)" section of the root STATUS.md.
