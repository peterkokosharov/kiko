# 2026-12-04 - libkiko bootstrap (portable start)

## What changed
- Started `embedded/libkiko/` C11 skeleton (CMake, debug/asan/release presets, `scripts/check.sh`, tests harness).
- Added portable modules: `buf`, `str`, `sse` encode/parser, `tokens`, `posix`, `keystore`, `retry`, `log`, `http1`.
- Added `json-c` module (loads/dumps/getters/array/object/token-estimate) guarded by `KIKO_HAVE_JSONC`.
- Added `embedded/libkiko/tests/mock_upstream.py` (Python stdlib mock upstream).

## Check
```bash
cd /tmp/opencode/kiko/embedded/libkiko
bash scripts/check.sh
```
Result: `OK` (debug + clang ASan/UBSan, tests pass).

## Notes / risks
- Phase 0 not done (no real fixtures/findings yet).
- OpenWRT-dependent parts (uclient/ustream/uloop/libuci) not built on this Ubuntu host.
- L-steps are partial starts, not full acceptance.
