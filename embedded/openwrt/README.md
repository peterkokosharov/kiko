<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# embedded/openwrt

OpenWrt package skeleton for kiko-wrt: `Makefile` (marked "NOT TESTED"; builds only `embedded/libkiko`, the binary install
line is commented out) and `files/` (procd init script and UCI config). Not built, not run.
To try later: copy into an OpenWrt buildroot `package/kiko-wrt` and run `make package/kiko-wrt/compile V=s`
(not verified). Green would be an `.ipk`/`.apk` in `bin/packages`. Known defect: the init script passes `--config`,
which `src/main.c` rejects. State: [STATUS.md](STATUS.md).
