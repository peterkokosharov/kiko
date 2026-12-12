<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# libkiko/include/kiko

Public C headers of libkiko, one per module in `../../src/`: buf, str, sse, tokens, posix, keystore, retry, log,
http1, http_client, json (needs json-c, guard `KIKO_HAVE_JSONC`). `server.h` and `http.h` are stubs (typedefs only).
Include as `#include <kiko/buf.h>` with `include/` on the include path (CMake target `kiko` does this).
Nothing to run here; headers are compiled through `../../tests/test_main.c`. Build and test: `../../README.md`.
State: [STATUS.md](STATUS.md).
