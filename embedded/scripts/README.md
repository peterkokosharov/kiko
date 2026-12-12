<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# embedded/scripts

`sdk-smoke-x86_64.sh` - runs a docker OpenWrt SDK image (default `openwrt/sdk:x86-64-23.05.5`), compiles libkiko sources
with gcc and runs `test_main.c` inside it. Run: `bash embedded/scripts/sdk-smoke-x86_64.sh [image]`.
Green: the test binary prints its pass summary and the script exits 0. Red: docker missing or image not pulled (pull it
first); a compile error names the file. Note: the source list omits `http_client.c`. Not verified here (no docker run).
State: [STATUS.md](STATUS.md).
