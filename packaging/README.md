<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# packaging

Build scripts for the kiko packages. Nothing here is installed by itself; each script writes into `dist/` (git-ignored).

| Path | What |
|---|---|
| `build-deb.sh` | Linux package `dist/kiko_<ver>_all.deb`: gateway (kikolib, kiko_lite, kiko_runtime_lib) and `tray/tools`. Version from env `KIKO_DEB_VERSION` (default 0.4.0). Needs bash, fakeroot, `dpkg-deb`. |
| `build-tray-gtk3-deb.sh` | `dist/kiko-tray-gtk3_<ver>_amd64.deb`, the GTK3 tray built with cmake. Version from env `KIKO_TRAY_VERSION` (default 0.4.0). Needs a Linux with GTK3 dev packages. |
| `pkgkit/` | Windows zip kit (`build.py`, installer scripts); hash-checked and copied unmodified into other projects. See its README; state in `pkgkit.STATUS.md` next to this file. |
| `tests/` | unit tests of pkgkit (see its README) |

Run the .deb builds: `bash packaging/build-deb.sh` (it prints the control file at the end).
Green: the script prints `Built: <path>` and the control file. Red: `set -e` stops at the failing step; a missing tool
(`fakeroot`, `dpkg-deb`, `cmake`, `libgtk-3-dev`) is the usual cause. Neither .deb script was run on the 2026-12-12 host (Windows, no
dpkg): not verified, and no test covers them.

Test pkgkit (works on any OS): `python -I -m unittest discover -s packaging/tests`; green = `OK`.
Folder state: [STATUS.md](STATUS.md).
