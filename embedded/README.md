# kiko embedded

kiko embedded, binary `kiko-wrt`: a small OpenAI-compatible LLM proxy written in C for OpenWrt routers (and plain Linux).
Plain C (C11), final; C++ was considered and rejected (libstdc++ not on default images, size).

It is the little sibling of **kiko**, a Python gateway with LiteLLM-style model routing. It runs on the home router,
keeps the provider API keys there, and lets LAN clients (opencode and other OpenAI-compatible clients) talk
OpenAI Chat Completions to one local endpoint. It forwards to:

- OpenAI and any OpenAI-compatible upstream (passthrough), including Google Gemini through its
  OpenAI-compatible endpoint (`https://generativelanguage.googleapis.com/v1beta/openai/`),

with SSE streaming both ways, tool/function calling, `/v1/models`, a LAN client token, per-model routing
from UCI (`/etc/config/kiko-wrt`), a procd init script and syslog logging.

Policy (owner decision 2026-11-28, same as kiko itself): **upstream = OpenAI chat-completions format only**. The
native Gemini translation planned in [docs/SPEC.md](docs/SPEC.md) is superseded and will not be built; see
[../docs/design/2026-11-28-openai-only-upstream.md](../docs/design/2026-11-28-openai-only-upstream.md).

Targets: stripped binary < 300 KB, < 8 MB RAM idle, OpenWrt-native libraries only, packaged as `.ipk`
(OpenWrt 24.10) and `.apk` (OpenWrt 25.x); also builds with CMake on desktop Linux for development.

## libkiko

kiko-wrt is built on **libkiko** (`libkiko/`), a static C library that is the C sibling of **kikolib**
(`../gateway/kikolib/`, Python). libkiko ports kikolib's HTTP client and server, SSE, retry, keystore,
posix helpers and token estimate to C on OpenWrt's event loop, with the same names where sensible
(`kikolib.sse.Parser.feed` -> `kiko_sse_parser_feed`). kikolib stays the single source for Python
projects; libkiko is the single source for C projects. Neither copies code from the other; when one
changes behaviour, the other is checked against it. Size budget: libkiko <= 80 KB of the 300 KB.
The keystore comes from kiko-identity (C).

## Status

**Experimental.** What exists: libkiko, an early static C library (buf, str, json, log, retry, sse, tokens, posix,
keystore, http1 and an HTTP client; the server and http headers are stubs) with a unit-test file
(`libkiko/tests/test_main.c`), an OpenWrt SDK smoke script, and a daemon draft (`src/kiko_wrtd.c`,
`src/health_server.c`) that does **not build** yet (it calls `kiko_http_post_stream`, which is not written).
`src/main.c` is a placeholder. No CI job builds it and `tools/run_tests.py` does not run it. Phase 0 (measuring
the real kiko) is only partly done. Next: finish libkiko, then the kiko-wrt proxy on it, then hardening and
packaging. See `docs/FIXES-2026-12-05.md`.

## Documents

- [docs/SPEC.md](docs/SPEC.md) - endpoints, OpenAI <-> Gemini mapping, config, security, non-goals
- [docs/PLAN.md](docs/PLAN.md) - kikolib -> libkiko module decisions, phases, "done when", agent-day
  estimates, parallel lanes, risks
- [docs/TEAM.md](docs/TEAM.md) - roles, review rules, C safety checklist
- [docs/TESTING.md](docs/TESTING.md) - unit, mock upstream, contract, fuzzing, Docker/OpenWrt, real router
- [docs/LIBKIKO-REQUIREMENTS.md](docs/LIBKIKO-REQUIREMENTS.md) (+ `.bg.md`) - what libkiko must do (wins over PLAN.md where they differ)
- [docs/REPORT.md](docs/REPORT.md), [docs/FIXES-2026-12-05.md](docs/FIXES-2026-12-05.md) - day report and the review fix list (WRT-01..20)
- [docs/phase0-findings.md](docs/phase0-findings.md) - partial measurements of the real kiko
- [docs/STATUS.md](docs/STATUS.md) (project log) and `docs/log/` (dated session logs)

## Folders and how to build

| Folder | What |
|---|---|
| `libkiko/` | the C library and its unit tests (see its README) |
| `src/` | kiko-wrt program: `main.c` placeholder (the only file in the CMake target), `kiko_wrtd.c` and `health_server.c` drafts (not built) |
| `openwrt/`, `service/` | OpenWrt package skeleton and placeholder procd/UCI files (the two file sets are identical) |
| `scripts/` | `sdk-smoke-x86_64.sh` (needs docker and an OpenWrt SDK image) |
| `tests/fixtures/` | planned sanitized fixtures (empty) |

Build and test (needs cmake + a C compiler; not verified on the 2026-12-12 check host): `bash libkiko/scripts/check.sh`.
Green = ends with `OK`. Red = see `libkiko/README.md`. Folder state: [STATUS.md](STATUS.md).

## License

MIT - Copyright Peter Kokosharov <peter.kokosharov@gmail.com>, see [LICENSE](../LICENSE) in the repository root.
