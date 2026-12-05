#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="${1:-openwrt/sdk:x86-64-23.05.5}"
docker run --rm -v "$ROOT:/work" -w /work "$IMAGE" /bin/bash -lc '
set -e
cd /work/embedded/libkiko
mkdir -p /tmp/build && cd /tmp/build
SRCS="/work/embedded/libkiko/src/buf.c /work/embedded/libkiko/src/str.c /work/embedded/libkiko/src/sse.c /work/embedded/libkiko/src/tokens.c /work/embedded/libkiko/src/posix.c /work/embedded/libkiko/src/keystore.c /work/embedded/libkiko/src/retry.c /work/embedded/libkiko/src/log.c /work/embedded/libkiko/src/http1.c /work/embedded/libkiko/tests/test_main.c"
CFLAGS="-std=c11 -Wall -Wextra -Wpedantic -I/work/embedded/libkiko/include"
if pkg-config --exists json-c 2>/dev/null; then
  SRCS="$SRCS /work/embedded/libkiko/src/json.c"
  CFLAGS="$CFLAGS $(pkg-config --cflags json-c) -DKIKO_HAVE_JSONC=1"
  LIBS="$(pkg-config --libs json-c)"
else
  LIBS=""
fi
gcc $CFLAGS $SRCS -o kiko_tests $LIBS
./kiko_tests
'
