# STATUS - packaging

Purpose: build scripts for the Linux packages: build-deb.sh (gateway), build-tray-gtk3-deb.sh (GTK3 tray); pkgkit = Windows zip kit.

State: partial
Evidence:
- git log -1 -- packaging: ab446ca 2026-12-06 (versions 0.4.0, Python floor 3.12)
- build-deb.sh:9 VER default 0.4.0 (Depends: python3 (>= 3.12)); build-tray-gtk3-deb.sh:8 VER default 0.4.0 (ab446ca)

What ships where:
- Linux .deb `kiko` (arch all): copies gateway/kikolib, kiko_lite, kiko_runtime_lib and tray/tools (build-deb.sh:40-43). Not web/, not spy/.
- Linux .deb `kiko-tray-gtk3` (amd64): built from the CMake GTK3 tray.
- Windows installer (tools/win, not packaging): kikolib from PyPI, gateway files from another repo at HEAD, kiko-lite bundle, trays.
- PyPI wheels: kikolib and kiko-lite via the workflows below. web/ and spy/ ship nowhere.

Missing / known gaps:
- Windows chain pulls gateway files from a separate repository at git HEAD (tools/win/install.py:110-120): not reproducible.
- Local branch refactor/cli-complexity: 24 commits ahead of main, 228 behind, 61 files changed (git rev-list --count, git diff --stat); last commit 5485301 2026-11-26. Unmerged and far behind; merge or drop is an owner decision.
- No test for the .deb builds.

Docs accuracy: accurate
- README.md names the 0.4.0 package files (`kiko_0.4.0_all.deb`, `kiko-tray-gtk3_0.4.0_amd64.deb`), matching the scripts.

Duplicates / overlaps: none (the legacy gateway/deb and gateway/kiko_build.py were removed in 0.4.0).

Next steps:
1. Pin the external inputs of the Windows installer.
2. Decide the fate of refactor/cli-complexity.
3. Add a test for the .deb builds.

Audited: 2026-12-06, read-only; evidence = file:line / git log

CI (.github): see the "CI (.github)" section of the root STATUS.md.

Last checked: 2026-12-12 (README added; `python -I -m unittest discover -s packaging/tests` = 6 tests OK on Windows; .deb scripts not run (no dpkg))
