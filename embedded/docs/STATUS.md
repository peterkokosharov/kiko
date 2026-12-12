# embedded/libkiko status

Updated: 2026-12-04 (local session)
Branch pushed: `main` (`09e539a..69b5691` range for this batch; see git log)

## Where we are (vs `embedded/docs/PLAN.md`)

Phase 0 is **NOT done** (owner/lead task). Code work started only on portable pieces that do not need OpenWRT libs.

Latest pushed portable commits (after bootstrap log): `c7e0444`, `d000c54`, `0ddab74`, `75a2e6d`, `a5646ab`, `6e0d049`, `f4b7b5f`, `e49ad52`, `7a3c623`, `17f450e`, `3e9ab2b`, `87682d5`.

### Done (partial, local-verified, pushed)
- **L1 (partial, started):** `embedded/libkiko/` skeleton (`CMakeLists.txt`, presets debug/asan/release, `scripts/check.sh`, `.gitignore`, README), `buf` + `str` + tests.
- **L2 (partial, started):** `embedded/libkiko/tests/mock_upstream.py` (Python stdlib mock upstream; OpenAI chat stream/non-stream, 429/500/slow scenarios, basic Gemini endpoint).
- **L3 (partial):** `posix` (`rss_bytes`, `make_private`, `write_private`, signal handlers) and `keystore` (env lookup, 0600 file read, env+dir lookup, set_secret_file). Tests cover 0600/symlink rejection and dir/env precedence.
- **L4 (partial):** JSON helpers over `json-c` (`loads/dumps/getters/array/object`, rough token estimate). Compiles only when `json-c` is found (`KIKO_HAVE_JSONC`); tests guarded.
- **L5 (partial):** SSE encode + ping + minimal parser (multiline data/comment/basic event) + raw-buffer `parse_next` (CRLF/LF). Tests.
- **L6 (partial):** retry helpers (parse Retry-After seconds, delay calc, should_retry_status, budget_exceeded, next_delay decision). Tests.
- **L12 (partial):** `tokens_estimate_text` + JSON token estimate helper. Tests.
- **Extra portable helper:** tiny `log` module and `http1` status/header/request-line/URL/content-length parser. Tests.
- **S6 placeholder:** `embedded/service/` procd init + config skeleton (not final).
- **S8 skeleton:** `embedded/openwrt/` package Makefile/files placeholder (untested).

### Not done / blocked
- **P0 (owner):** `embedded/docs/phase0-findings.md`, sanitized fixtures under `tests/fixtures/`, resolve `[P0]` items in `embedded/docs/SPEC.md`.
- **L1 remaining:** full drafted public headers review against spec, fuzz targets, examples, size note/review discipline per lane, standalone clean-copy proof note.
- **L4 remaining:** spec-complete JSON limits/shape helpers needed by real parsing.
- **L5/L6 remaining:** full WHATWG/SSE edge cases and full retry policy integration with HTTP client.
- **L7-L11/L13 (blocked on this host):** need OpenWRT libs/SDK (`libubox`, `libustream-ssl`, `libuclient`, `libuci`) and target/rootfs testing. Ubuntu apt does not provide these; use Docker OpenWRT SDK/rootfs.
- **S1+ proxy/service/package:** not started.

## Verification
Run:

```bash
cd /tmp/opencode/kiko/embedded/libkiko
bash scripts/check.sh
```

Expected: `OK` (debug + clang ASan/UBSan tests pass). Current tests pass on this host.

OpenWrt x86_64 SDK smoke (verified 2026-12-05, `openwrt/sdk:x86-64-23.05.5`):
- libkiko tests cross-compiled with musl toolchain + staged json-c: **all ok**.
- `kiko-wrt` placeholder builds/runs.
- minimal uloop health server returns `{"ok":true}`.
See `embedded/docs/log/2026-12-05-x86_64-sdk-milestone.md`.

## What you should do next (practical)
1. **Do Phase 0 (at home, on real setup):** measure real kiko + capture sanitized fixtures; write `embedded/docs/phase0-findings.md`; resolve `[P0]` in `embedded/docs/SPEC.md`.
2. **For OpenWRT build/testing (L7+):** use Docker OpenWRT SDK/rootfs (you already have Docker). Mount `/tmp/opencode/kiko` and build/test inside container with OpenWRT libs.
3. **If continuing on Ubuntu host:** keep adding portable modules/tests only (SSE parser edge cases, retry policy integration API, HTTP parse/format helpers, JSON schema helpers). Avoid claiming L7-L11 done without uclient/ustream/uloop.
4. **Before next code session:** `git pull` then run `bash embedded/libkiko/scripts/check.sh`.

## Suggested Docker starting point (for later)
Use an OpenWRT SDK/rootfs image matching target arch (x86_64 first), install/build deps in-container, mount repo, run CMake/build/tests there. Exact image/tag should match the target router/OpenWRT version you care about.

## Latest milestone (2026-12-05, x86_64 SDK)
- `kiko_wrtd` (uloop/ustream server) routes `/health`, `/v1/models`, and proxies `POST /v1/chat/completions` to `KIKO_UPSTREAM=http://...` (non-stream + SSE stream, dev plain-HTTP client).
- Verified end-to-end in OpenWrt SDK container against local mock upstream: non-stream JSON completion proxied; SSE `data:` chunks + `[DONE]` proxied.

Last checked: 2026-12-12 (README added; this file is the project log dated 2026-12-04, not edited)
