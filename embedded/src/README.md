<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# embedded/src

The kiko-wrt program. `main.c` (35 lines) is the only file in the CMake target: `--help`/`--version`, prints "not implemented"
otherwise. `kiko_wrtd.c` (proxy draft, uloop) and `health_server.c` (/health) are drafts that are in no CMake target;
`kiko_wrtd.c` calls `kiko_http_post_stream`, which does not exist, so it does not build.
Build the placeholder: `cmake -S .. -B build && cmake --build build` from `embedded/` (not verified, no toolchain).
Green: `build/kiko-wrt --version` prints a version. State: [STATUS.md](STATUS.md).
