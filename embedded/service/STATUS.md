# STATUS - embedded/service

Purpose: placeholder procd init script and UCI config for kiko-wrt.

State: stale (duplicate)
Evidence:
- git log -1 -- embedded/service: f4b7b5f 2026-12-05 "S6: add placeholder OpenWRT service/config skeleton"
- `cmp` shows kiko-wrt.init and kiko-wrt.config identical to ../openwrt/files/ copies

What works:
- Nothing verified; init passes an option the binary rejects (kiko-wrt.init:10 vs ../src/main.c)

Missing / known gaps:
- Real UCI schema (SPEC lists providers and models; this config has only listen/upstream placeholders,
  kiko-wrt.config:3-6)
- upstream_base_url 'https://example.invalid/v1' is a placeholder; the daemon reads env KIKO_UPSTREAM instead

Docs accuracy: accurate ("placeholder", "Not final")

Duplicates / overlaps: ../openwrt/files/kiko-wrt.{init,config} (byte-identical); FIXES WRT-02 says remove one

Next steps:
1. Delete this folder once the package skeleton owns the files

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; cmp identical to openwrt/files)
