# STATUS - embedded/openwrt

Purpose: OpenWrt package skeleton (Makefile + files/) for kiko-wrt.

State: stale (skeleton)
Evidence:
- git log -1 -- embedded/openwrt: 87682d5 2026-12-05 "add OpenWrt package skeleton (untested)"
- Makefile:2 "NOT TESTED"; Makefile:34 `CMAKE_SOURCE_SUBDIR:=embedded/libkiko` builds only the library;
  :38 the binary install line is commented out

What works:
- Nothing verified; the package was never built

Missing / known gaps:
- No PKG_SOURCE (Makefile:12-17 commented), no binary installed, version 0.0.1
- files/kiko-wrt.init:10 passes `--config /etc/kiko-wrt/kiko-wrt.conf`, but config lives in /etc/config/kiko-wrt
  and src/main.c rejects --config; procd would respawn-loop
- Makefile DEPENDS lists libuclient and libustream-openssl, which no code uses yet

Docs accuracy: accurate about itself ("skeleton"); embedded/README.md promises .ipk/.apk packages that do not exist

Duplicates / overlaps: files/ is byte-identical to ../service/ (cmp, both files)

Next steps:
1. Keep this copy, delete ../service/, point the Makefile at a real daemon target

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; service files re-compared with cmp (identical))
