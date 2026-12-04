#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
cmake --preset debug >/dev/null
cmake --build --preset debug >/dev/null
ctest --preset debug
if command -v clang >/dev/null 2>&1; then
  cmake --preset asan >/dev/null
  cmake --build --preset asan >/dev/null
  ctest --preset asan
fi
echo OK
