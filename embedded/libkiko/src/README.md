<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# libkiko/src

C11 sources of libkiko: buf, str, sse, tokens, posix, keystore, retry, log, http1, http_client, json (11 files).
json.c is compiled only when json-c is found by pkg-config. No server module exists yet.
Build and test: `../README.md` (`bash ../scripts/check.sh`; green = `OK`). State and open review findings: [STATUS.md](STATUS.md).
