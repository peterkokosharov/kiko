# STATUS - tray/tools (sidecar: packaging/build-deb.sh copies all of tray/tools into the .deb)

Purpose: build scripts per platform, plus the Linux gateway lifecycle helper `kiko` and key/model setup scripts.

State: partial
Evidence:
- `git log -1 -- tray/tools` = e09efb4 2026-11-29 (Sonar cleanup). Files: build-{macos,mint,plasma,q4os}.sh,
  build-win10.ps1, kiko, run-kiko.sh, setup-keys.sh, setup-models.sh, migrate-keys.sh, make_icon.py.
- `packaging/build-deb.sh` ships tray/tools in the gateway .deb; BUILD-MATRIX points at the build scripts.

What works:
- build-q4os.sh builds `tray/tqt3` then runs ctest; build-mint.sh feeds the matrix row marked "works".
- I ran none of them: they write into build/ and no toolchain here - not verified.

Missing / known gaps:
- setup-keys.sh hardcodes the author's key layout `/peterk/<KEY>` and a dev fallback under /tmp (lines 4, 9).
- The folder mixes tray build scripts with gateway tools (`kiko`, run-kiko.sh); it is not tray-only.

Docs accuracy: partly stale
- BUILD-MATRIX lists the build scripts correctly; `kiko` and the key scripts are covered only in the install docs.

Duplicates / overlaps: three Linux install docs; CI cmake steps repeat what build-*.sh do.

Next steps:
1. Make the key layout configurable; move gateway tools out of tray/tools or rename the folder.

Audited: 2026-12-06, read-only; evidence = file:line / git log
