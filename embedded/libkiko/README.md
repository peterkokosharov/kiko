<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# libkiko

Small C11 static library for kiko (OpenWrt-friendly), the C sibling of `../../gateway/kikolib`. Plan and
requirements: `../docs/PLAN.md`, `../docs/LIBKIKO-REQUIREMENTS.md`. State: [STATUS.md](STATUS.md) (early, partial).

## Contents
| Path | What |
|---|---|
| `include/kiko/` | 13 public headers (`server.h` and `http.h` are stubs) |
| `src/` | 11 modules: buf, str, sse, tokens, posix, keystore, retry, log, http1, http_client, json (json only if json-c is found) |
| `tests/` | `test_main.c` (one ctest, `kiko_tests`) and `mock_upstream.py` (stdlib mock OpenAI upstream, not wired to a test) |
| `scripts/check.sh` | debug build + ctest, then ASan/UBSan build + ctest if `clang` exists |
| `CMakeLists.txt`, `CMakePresets.json` | presets `debug`, `asan`, `release` |

## Build and test
```bash
bash scripts/check.sh          # needs cmake + a C compiler (+ clang for the asan pass)
# or by hand:
cmake -S . -B build && cmake --build build && ctest --test-dir build --output-on-failure
```
Green: ctest says `100% tests passed, 0 tests failed out of 1` and `check.sh` ends with `OK`.
Red: read the failing assertion in the ctest output (`test_main.c`). If cmake or the compiler is missing nothing was
built: install them first. There is no cmake or compiler on the 2026-12-12 check host, so the result is not verified.
