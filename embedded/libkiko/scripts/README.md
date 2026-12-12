<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# libkiko/scripts

`check.sh` - configures and builds the `debug` preset and runs ctest; if `clang` exists it also runs the `asan` preset.
Run from anywhere: `bash embedded/libkiko/scripts/check.sh`. Green: the last line is `OK`. Red: `set -e` stops at the first
failing step; the ctest output (`--output-on-failure`) shows the assertion. Needs cmake and a C compiler; not verified on
the 2026-12-12 host (none installed). State: see `../STATUS.md`.
