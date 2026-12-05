# Embedded report (2026-12-05)

## Scope today
Started/advanced `embedded/` (C11, OpenWrt-first) per `embedded/docs/PLAN.md`, with small verified steps (code -> check/test -> push).

## What is done

### libkiko (portable, Linux-tested)
Implemented and tested small modules:
- `buf`, `str`
- `sse` (encode + parser + raw `parse_next`, `[DONE]` helper)
- `tokens` (`estimate_text`) + JSON token estimate
- `posix` (`rss_bytes`, private file helpers, signal handlers)
- `keystore` (env, 0600 file, env+dir lookup, set secret file)
- `retry` (Retry-After parse, delay, should-retry, budget, next-delay decision)
- `json` (json-c: loads/dumps/getters/array/object + OpenAI delta/message helpers)
- `http1` (status/header/request-line/URL/content-length/parse_u64/header_end/response formatter)
- `http_client` (minimal blocking HTTP POST/stream, no TLS; dev)
- `log`

Build/tests:
- `embedded/libkiko/scripts/check.sh` -> OK (debug + clang ASan/UBSan)

### OpenWrt x86_64 SDK milestone (real)
Image: `openwrt/sdk:x86-64-23.05.5` (x86_64_musl)

Verified:
- staged deps built in SDK: `libubox`, `uclient`, `ustream-ssl`, `libjson-c`, `uci`
- `libkiko` tests cross-compiled with musl toolchain + staged json-c: **all ok**
- `kiko-wrt` placeholder builds/runs
- `kiko_wrtd` (uloop/ustream server) works:
  - `GET /health` -> `{"ok":true}`
  - `GET /v1/models` -> static models JSON
  - `POST /v1/chat/completions` (non-stream) proxied to `KIKO_UPSTREAM=http://...` -> JSON response
  - `POST /v1/chat/completions` (`"stream":true`) proxied SSE chunks + `[DONE]`

## How to reproduce quickly

### Linux (portable)
```bash
cd /tmp/opencode/kiko/embedded/libkiko
bash scripts/check.sh
```

### OpenWrt x86_64 SDK smoke
```bash
docker run --rm -it -v /tmp/opencode/kiko:/work openwrt/sdk:x86-64-23.05.5 /bin/bash
```
Inside container: build staged deps (feeds), then compile with `x86_64-openwrt-linux-musl-gcc` against `/builder/staging_dir/target-x86_64_musl`.

## What remains (to finish embedded)
- Phase 0 (owner): real sanitized fixtures + `embedded/docs/phase0-findings.md` + close `[P0]` in `embedded/docs/SPEC.md`.
- Real upstream client: `uclient/ustream-ssl` (HTTPS/TLS), proper streaming, retries/timeouts, errors.
- Real server: full request parsing/limits, routing, auth/token, config/UCI, keys.
- Service/package: procd/init/config finalization, OpenWrt package build (`.ipk/.apk`), rootfs smoke.
- Multi-arch targets (after x86_64): build/test for router target(s).
- Size/RSS measurements on target and final docs.

## Notes
- No secrets committed.
- `rust/deev-seek-v4.1.md` was left untracked.
