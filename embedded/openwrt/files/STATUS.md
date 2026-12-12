# STATUS - embedded/openwrt/files

Purpose: files installed by the OpenWrt package (init script, UCI config).
State: stale (placeholder). Evidence: `cmp` of both files against `embedded/service/` is identical (re-checked 2026-12-12).
Gap: init passes `--config`, which `src/main.c` rejects; the upstream URL is `https://example.invalid/v1`. Not run on a router.
Details: `../STATUS.md`.

Last checked: 2026-12-12
