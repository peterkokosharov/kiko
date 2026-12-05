# 2026-12-05 - x86_64 OpenWrt SDK milestone

## What changed
- Added `embedded/scripts/sdk-smoke-x86_64.sh` (manual SDK smoke compile/run helper).
- Added top-level `embedded/CMakeLists.txt` and `embedded/src/main.c` (`kiko-wrt` placeholder: `--help/--version`).
- Added `embedded/src/health_server.c` (minimal uloop+ustream HTTP `/health` skeleton, OpenWrt-only build).

## Verified (x86_64, OpenWrt 23.05 SDK)
Image: `openwrt/sdk:x86-64-23.05.5` (`/builder`, target `x86_64_musl`, toolchain `gcc-12.3.0_musl`).

Built required staged libs in SDK:
- `libubox`, `uclient`, `ustream-ssl`, `libjson-c`, `uci` (`make package/.../compile`)

Result:
- `libkiko` tests cross-compiled with `x86_64-openwrt-linux-musl-gcc` and staged `json-c`: **all ok** (including JSON tests).
- `kiko-wrt` placeholder cross-compiled and runs (`kiko-wrt 0.0.1-dev`).
- `health_server.c` cross-compiled with `-lubox` and responded: `{"ok":true}` on `http://127.0.0.1:8787/health`.

## Notes
- Cross-compiled musl binaries need musl loader/lib path from staging when run inside SDK container.
- `health_server.c` currently compiles with a pedantic warning from libubox `container_of` macro; functionally OK.
- Real proxy (`/v1/models`, `/v1/chat/completions`, upstream uclient, config/keys) still TODO.
