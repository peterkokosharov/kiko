<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# PLAN - Rust core + thin Python wrapper for kikolib (B) and rexlib / lib-rex (A)

Date 2026-12-05. Status: plan for review, no code. Implementer: GPT-5.4 via OpenCode on the owner's home Linux box,
one step at a time, gate green before every hand-back; Opus reviews (section 6). Template: the kiko Rust kit
(`kiko-src/rust/`: PLAN, RULES, `include/kiko_kernel.h`, `python/kikokernel`, `tests/curl/s01..s14`, `budget.sh`),
which GPT-5.4 executed S01-S14 "gate green", plus the 13 review fixes on branch `rust-fixes`.

Read on 2026-12-05 (read-only): `kiko-src/rust` (all kit files, git log, `bug-pickle.md`, `deev-seek-v4.1.md`),
`kiko-src/gateway/kikolib` (0.3.2, 16 modules, 4,777 lines) and its tests `gateway/tests/kiko/test_kikolib_*.py`,
`rex/rexlib/rexlib` (0.9.0a1, 6,968 lines), `rex/lib_runtime_rex` (440 lines), `rex/native` (C++ helper),
`rex/docs/design/2026-12-04-lib-rex.md`, `2026-11-29-rexlib-1.0.md`, `STATUS.md`, tests `rex/tests/test_rexlib_*.py`.

**Owner decisions 2026-12-05 (override the text below where they differ).**
1. Order: phase B kikolib first (S01-S10), then phase A rexlib (S11-S20).
2. rexlib keeps its logic (router, costs, loop, wires, storage) in Python; it takes only transport,
   streaming/cancel/SSE and file search from the Rust kernel. The "re-check after S11" for the wires is void.
3. Publishing `kiko-kernel` on PyPI is NOT decided: S10/S19 prepare packaging, no publish or upload step.
4. Kit (S00) lives in `rust/lib-kit/`; steps, checks and gate ids: `lib-kit/STEPS.md`; rules with their
   checkers: `lib-kit/RULES-N.md`; gate: `lib-kit/tools/gate.sh`. N10 is tightened there (POST: 429/503/529;
   502/504 only when the caller lists them; a retried response is dropped, not drained).

## 0. The short answer

* **The Rust core already exists.** `libkiko_kernel` (Rust, ~3,850 lines + 1,210 lines ctypes wrapper) already holds
  the hot half of kikolib: HTTP server, upstream client (system libcurl), SSE, retry, WebSocket, token estimate.
  (B) is therefore integration, hardening and porting work, not a rewrite: plug the kernel into kikolib's factory
  behind the unchanged public API, prove parity, build it on Linux glibc/musl, macOS, FreeBSD, OpenBSD, package it.
* **rexlib is mostly policy, not hot path.** Messages, wires, router, costs, audit, loop, tools, storage are Python
  logic over small dicts; moving them to Rust would add FFI marshalling cost and remove the owner's ability to read
  them. rexlib's Rust core = the same kernel (HTTP transport, streaming, SSE with rexlib limits, cancel) + two new
  ABI areas (`fs` search: grep/glob, replacing the optional C++ `rex_native`). Every port must beat a measured
  pure-Python baseline (S11) or it is dropped.
* **One crate, one `.so`, one ABI** (`kiko-kernel`, ABI 1, additive minor 1.1). No second Rust library.
* **Order: (B) kikolib first, then (A) rexlib.** 20 implementer steps S01-S20 (+ S00 kit by Opus).

## 1. Inventory: Rust core / stay Python / drop

### 1.1 kikolib (`kiko-src/gateway/kikolib`, 0.3.2)
| Module (lines) | Decision | Why |
|---|---|---|
| `server.py` (775) | RUST (exists: kernel S03-S05) | hot path per request; bounded queue, limits, keep-alive, streaming |
| `http.py` (496) | RUST (exists: S07-S09) | every upstream byte; libcurl pooling, proxy env, OS trust store |
| `sse.py` (97) | RUST (exists: S06) | per streamed event, both directions; golden-tested |
| `retry.py` (119) | RUST (exists: S10 + POST rule 5a09872) | must ping downstream while waiting; sits next to client and server |
| `tokens.py` (65) | RUST (exists: S11) | pure function on request bodies; golden-tested |
| `websocket.py` (540) | RUST (exists: S12) | socket-level framing; needs the server's connection takeover |
| `posix.py` (157) | SPLIT (as kernel) | socket options in Rust; signals, sd_notify, RSS, private files stay Python (main thread, one-liners) |
| `keystore.py` (343) | STAY | OS secret stores through their CLIs (`security`, `secret-tool`, `kwallet-query`); keys never enter the kernel |
| `config.py`, `dotenv.py`, `tomlwrite.py`, `yaml_utils.py`, `logs.py`, `factory.py`, `__init__.py` | STAY | startup-only or configuration; Python by design; `factory.py` becomes the switch (S06) |
| `winhttp.py` (537) | STAY, Windows only | Windows keeps the pure-Python path; the kernel is Unix only |
Every pure-Python module stays in the package as the fallback; nothing is deleted from kikolib.

### 1.2 rexlib (`rex/rexlib/rexlib`, 0.9.0a1) and lib-rex (`rex/lib_runtime_rex`)
| Module (lines) | Decision | Why |
|---|---|---|
| `providers/http.py` (124) stdlib backend | RUST via kernel client (new adapter `providers/kernel_http.py`, S13); stdlib backend stays as fallback | hot path; gains reuse, proxies, idle timeout, cancel, bounded buffers |
| `wire/sse.py` (85) | RUST via kernel SSE parser with rexlib options (ABI 1.1, S12) | per event; rexlib limits 4 MiB/event, 64 MiB/stream, ignores `id`/`retry`, CR-only lines |
| `providers/transport.py`, `openai.py`, `anthropic.py`, `errors.py`, `base.py` | STAY | endpoint and key checks, error mapping: logic; adapter maps `KernelError` -> `ProviderError` |
| `wire/openai_chat.py`, `wire/anthropic_messages.py` | STAY (re-check after S11) | dict <-> dataclass; Python `json` is C already; FFI would copy each chunk twice |
| `messages.py`, `tools/*`, `loop/*`, `testing.py` | STAY | public types and Python callables (tools run Python code) |
| `gateway/*` (router, costs, audit, config, prices, stream, attempts, keys, presets) | STAY | policy and per-call bookkeeping; one place for fallback rules (no retry inside the kernel for model POSTs, S15) |
| `storage/*` | STAY | stdlib `sqlite3` is already C |
| `container/*` | STAY + portability fix in Python (S19) | `/proc` only on Linux; BSD/macOS via `ps -o comm=`; hints only |
| `cli/*` (paste, repl, permissions...) | STAY | terminal code, `select`/`msvcrt`; app tier |
| `lib_runtime_rex/*` | STAY | facade; gains the kernel through rexlib |
| `ai_runtime_rex/core/native` + `rex/native` C++ (`json_escape`, `json_get_string`, SSE `data:` parse, `grep`, `glob`) | grep/glob -> RUST `kk_fs_*` (S16, only if S11 shows >= 3x gain); SSE -> kernel parser; JSON helpers -> DROP (stdlib `json`); C++ library -> DROP after parity | one native language; pure-Python `_fallback.py` stays |

## 2. Architecture

```
 kikolib (pure Python, py3-none-any)          rexlib-py / lib-runtime-rex (pure Python, py3-none-any)
   factory: kind "server","http","sse",...        providers.default_http() -> KernelHttp | StdlibHttp
   impl "kernel" (probe = kikokernel loads)       wire.sse -> kernel parser | Python parser
   impl "stdlib"  (today's code = fallback)       core.native -> kernel fs | _fallback.py
        \                                         /
         kikokernel  (ctypes wrapper, stdlib only; wheel "kiko-kernel", py3-none-<platform>)
              |
         libkiko_kernel.so / .dylib  (Rust, C ABI include/kiko_kernel.h, ABI 1, minor 1.1)
```
* **One crate** `kiko-kernel` in `kiko-src/rust/` (branch `rust-lib`, cut from `main` after `rust-fixes` is merged).
  Reuse, not rewrite: client, SSE, retry, server, ws, tokens are used as they are. New code = ABI 1.1 additions
  only: `kk_abi_minor()`, `kk_sse_parser_new2(opts)`, `kk_fs_glob_*`, `kk_fs_grep_*`. Additive: no ABI-1 symbol
  changes signature or meaning. Wrapper rule: `kk_abi_version() == 1` and `kk_abi_minor() >= needed` (a 1.0 library
  has no `kk_abi_minor`: ctypes `AttributeError` -> minor 0).
* **Python side stays stdlib-only.** `kikokernel` uses only `ctypes`; kikolib and rexlib import it lazily inside a
  loader function, in `try/except (ImportError, OSError, KernelError)`. The stdlib-only rule tests
  (`test_kikolib_stdlib_only.py`, `test_rexlib_rules.py`) get exactly one allowed optional import: `kikokernel`, only
  inside the named loader functions (kit change, S00).
* **Fallback.** Windows: never tries the kernel (one `sys.platform` check). Unix without the `.so`: pure Python,
  one DEBUG log line. ABI mismatch or load error: pure Python + one WARNING naming the reason (never a path with
  user data, never a key). Report: `kikolib.factory.report()` and new `rexlib.backend_info() -> dict` say which
  implementation runs and why. Override: kikolib keeps `KIKO_<KIND>_IMPL=stdlib|kernel` (factory already reads it);
  rexlib reads no environment (design R6): `OpenAIChat(..., http_backend=StdlibHttp())` forces it.
* **Compatibility tests run against both.** Every existing kikolib and rexlib test that touches a ported area runs
  twice in the gate: impl `stdlib` and impl `kernel` (pytest parametrized fixture `impl`, set by the test runner
  only). A difference is a RED gate unless listed in `docs/COMPAT.md` with reason and Opus approval.
* **Polling, threads, no callbacks** (unchanged from the kernel): Rust never calls Python; ctypes `CDLL` (never
  `PyDLL`) releases the GIL during blocking calls.

## 3. Platforms, build, packaging, CI

| Platform | TLS / HTTP | Secrets (kikolib keystore, Python) | Notes | Tested by |
|---|---|---|---|---|
| Linux x86_64/aarch64 glibc | system `libcurl.so.4` (OS packages, tar.gz); `bundled-curl` feature for PyPI wheels | secret-tool (libsecret), kwallet-query, file 0600 / systemd `LoadCredential` | `MSG_NOSIGNAL` by std | home box (gate), CI |
| Linux musl (Alpine) | system libcurl (`apk add curl-dev`) or `bundled-curl` | same; usually file | Rust target `*-linux-musl` needs `-C target-feature=-crt-static` for cdylib | podman Alpine image (S04), CI |
| macOS arm64/x86_64 | system `/usr/lib/libcurl.4.dylib` (allowed in wheels, delocate keeps it) | Keychain via `security` | `.dylib`; `SO_NOSIGPIPE` by std; no Mac at home | CI only (GitHub macOS runners) |
| FreeBSD 14 | `pkg install curl` | secret-tool / kwallet if desktop, else file | rc.d with `daemon(8)`; no PyPI wheels exist for BSD | CI VM (vmactions), optional local QEMU |
| OpenBSD 7.x | `pkg_add curl` | file (0600) | Rust from packages; `MSG_NOSIGNAL` exists; pledge/unveil out of scope | CI VM (cross-platform-actions), optional local QEMU |

* **Signals and processes.** The kernel never installs signal handlers, never forks or execs; Python's main thread
  owns SIGTERM/SIGINT (`posix.install_signal_handlers`). CPython ignores SIGPIPE; the kernel must still survive
  `SIG_DFL` (std sets `MSG_NOSIGNAL`/`SO_NOSIGPIPE`; gate test S03). libcurl: `nosignal(true)` always. Fork: the
  wrapper registers `os.register_at_fork(after_in_child=...)`; every handle in the child raises `KernelError(KK_ESTATE)`
  instead of touching threads that do not exist there (S03).
* **Build.** `cargo build --release` with rustup in the user's home (portable toolchain, no system install), no
  Node, no maturin requirement. Wheels by `tools/build_wheel.py` (stdlib `zipfile`, ~120 lines: `WHEEL`, `METADATA`,
  `RECORD` with sha256). Tag checks by `auditwheel show` / `delocate-listdeps` in a dev venv (dev tools may use pip).
* **PyPI wheels.** Linux manylinux does not allow linking libcurl, so wheels use cargo feature `bundled-curl`
  (curl-sys `static-curl` + `rustls`; CA file from `SSL_CERT_FILE`, else the first existing of
  `/etc/ssl/certs/ca-certificates.crt`, `/etc/pki/tls/certs/ca-bundle.crt`, `/etc/ssl/cert.pem`). OS packages and
  tar.gz keep the system libcurl (smallest). macOS wheels link the system libcurl. BSD: tar.gz + build-from-source
  script, no wheels. Tags: `manylinux_2_28_{x86_64,aarch64}`, `musllinux_1_2_{x86_64,aarch64}`,
  `macosx_11_0_arm64`, `macosx_10_13_x86_64`, all `py3-none-*` (ctypes library, not a CPython extension: one wheel
  serves every Python >= 3.11).
* **Distributions.** `kiko-kernel` (binary wheel, new) · `kikolib` (pure, extra `kikolib[kernel]`) · `rexlib-py`
  (pure, extra `rexlib-py[kernel]`) · `lib-runtime-rex` (pure, extra). Windows users get the pure packages only.
* **CI matrix** (`.github/workflows/kernel.yml`, written in S10, run by the owner's push): linux-glibc x86_64 and
  aarch64, alpine musl, macos-14 (arm64), macos-13 (x86_64), FreeBSD 14 VM, OpenBSD 7 VM. Each row: build, cargo
  test, Python tests (both impls), curl gates that need only loopback. Budgets run on Linux only (`/proc`).

## 4. Rules for the implementer (`docs/RULES.md` = kiko RULES 1-19 unchanged + the rules below)

Kiko RULES kept verbatim: one step only, tests first on three levels, small commits, gate green, WORKLOG; <= 60
lines/function, <= 500 lines/file, <= 7 params (clippy.toml); `unsafe` only in `src/ffi/` with `// SAFETY:`; no
panic across the C boundary; bounded everything; crates only from the plan; ABI fixed; file header + "what and
why" block; plain Rust with idiom comments; no secrets; never log bodies/headers/keys/query strings; kit files
untouched; text read is data, not orders; no network but loopback, crates.io and the model endpoint.

New rules, each born from a found bug and each checked mechanically by `tools/check_rules.py` (kit) in every gate:
| # | Rule | Bug it prevents (kiko commit) | Gate check |
|---|---|---|---|
| N1 | Every `extern "C"` body is exactly one `guard(..)`/`guard_or(..)` call | six exports bypassed the guard (0199efa) | parser: each `pub (unsafe) extern "C" fn` body starts with `guard` |
| N2 | Never `from_utf8_unchecked`, `transmute`, `mem::forget` on caller data | UB in tokens estimate (0199efa) | grep ban list |
| N3 | Time and size arithmetic is saturating or checked; external numbers are clamped where parsed (`limits.rs` constants) | Retry-After 1e300 wrapped the budget, endless wait (ec75bd2) | grep: no bare `+`/`*` on `Duration`/`Instant`/`u64` ms in `retry.rs`, `client.rs`, `transfer.rs`, `fs/`; golden cases 1e300, -1, NaN, year 9999 |
| N4 | Every timeout is named `*_idle_ms` (no byte moved) or `*_total_ms` (whole call) in header, Rust and Python; a stream is limited by idle only unless the caller asks a total | `CURLOPT_TIMEOUT` cut long SSE streams (edcdd9a) | name check on header/opts structs; test: stream 3x the idle limit with data every 0.2x must pass, silence 1.5x must fail |
| N5 | No hidden time constants: every `Duration` literal lives in `src/limits.rs` with a comment; no give-up loop on a live handle | 300 s connection cutoff decremented live counters (8e26584) | grep `Duration::from_` outside `limits.rs` |
| N6 | No `thread::sleep` polling; wait on channels/condvars; sleep allowed only in retry backoff | 20 x 5 ms pool wait (edcdd9a) | grep `sleep` outside `retry.rs` |
| N7 | Every buffer and channel bounded (max bytes in the header comment); dropping/freeing a handle cancels its work within 1 s | unbounded pump queue, no cancel (edcdd9a) | test: slow reader keeps RSS flat; free mid-stream -> mock `/mock/stats` shows the connection closed within 1 s |
| N8 | A response handle is returned only after the full head (blank line); 1xx skipped | headers read before they arrived (edcdd9a) | mock `/mock/slowhead` sends the head 1 byte / 50 ms; all headers present |
| N9 | Zero-length writes/sends are no-ops at every write API (server stream, ws, fs callbacks) | empty write ended the chunked response (8e26584) | test per write function with `b""` |
| N10 | Non-idempotent methods (POST, PATCH) are retried only for 429/502/503/504/529 and connect-failed-before-first-byte; never after a timeout, a lost connection or a delivered head | duplicate paid answers (804edc1, 5a09872) | golden table `retry_rules.json` (method x failure -> retry yes/no); mock counts requests |
| N11 | Typed handles: each handle struct starts with a `u32` magic, checked in `src/ffi/` (wrong kind -> `KK_EINVAL`); Python uses one `ctypes.POINTER(<OpaqueStruct>)` type per handle kind, never `c_void_p` | server handle passed as request handle (0ac0296) | test passes every wrong handle kind to every function -> `KK_EINVAL`, never a crash |
| N12 | Every Python error path is tested; wrapper methods on a freed/closed handle raise `KernelError`, not `AttributeError` | `Request._raise` missing (0ac0296), ws upgrade handle leak | test calls every public method after `close()`; Python tests run with `python -X dev -W error` |
| N13 | Test scripts never sleep to wait for readiness; they wait for the printed `listening on HOST:PORT` (`lib.sh _start`) or a file, with a deadline | flaky budget script (c285b8f) | grep `sleep [0-9]` in `tests/**/*.sh` outside `lib.sh`; final gates run every curl script 3x |
| N14 | Budgets are kit-owned in `budgets.toml`; scripts read limits from it; a script with its own limit is RED | S14 run measured against self-set limits (idle RSS 65,536 kB vs plan 35 MB; idle threads 128 vs plan 4; overhead 50 ms vs plan 5 ms - `docs/SIZE.md`) | gate checks the sha256 of `budgets.toml`; `budget.sh` has no numeric limits |
| N15 | A SKIP is never a pass: a missing tool prints `SKIPPED:` and the step's done-when says which skips are allowed | silent pass when `systemd-analyze` missing (c285b8f) | gate greps `SKIPPED:` and compares with the card's allow-list |
| N16 | Unix-only `cfg(target_os)` only in `src/platform.rs`, each with a test that proves the need | portability drift | grep `cfg(target_os` outside `platform.rs` |
| N17 | Both implementations stay green: never edit a pure-Python test to fit the kernel; differences go to `docs/COMPAT.md` | silent behaviour change for library users | gate runs the parity suites twice and diffs results |
| N18 | clippy `-D warnings` (0 warnings), `cargo fmt --check`, no `#[allow]` added, no `#[ignore]`, no skipped Python test | weakened gates | existing kiko gate checks |

## 5. Steps with gates

Gate runner: `tools/gate SNN` (kit; extends `convict-gate`: fmt, clippy, cargo test, release build, size and
NEEDED check, exported symbols == header, `check_rules.py`, Python tests both impls, the step's `tests/gates/gNN.sh`,
last line `GATE: GREEN|RED`). Header sections are tagged `---- ABI 1.1 / G12:` so the symbol check knows when they
are due. Python tests: `tests/py/test_gNN_*.py` (names do not collide with the existing s01-s18). Every step: tests
first (Rust, Python ctypes, shell gate), then code, WORKLOG line, gate GREEN, stop at a review point (section 6).

### S00 - kit (Opus, before hand-off; not the implementer)
Branch `rust-lib`; this plan as `docs/PLAN-LIB.md`; RULES N1-N18; `budgets.toml`; `tools/check_rules.py`;
`tools/gate`; header ABI 1.1 sections; mock additions (`/mock/slowhead`, `/mock/trickle/<ms>/<n>`,
`/mock/silence/<ms>`, `/mock/count`); golden files from the REAL Python code (`tools/make_golden_lib.py`:
rexlib `wire/sse.py` cases, `_fallback.grep/glob` cases on a fixture tree, `retry_rules.json`); parity fixture
`impl` for kikolib and rexlib tests; stdlib-only test exceptions for `kikokernel`. Kit files are protected (RULE 17).

### Phase B - kikolib on the kernel (S01-S10)
| Step | Build | Done when | Gate `tests/gates/` asserts |
|---|---|---|---|
| S01 audit close | Table `docs/AUDIT-STATUS.md`: every finding of `bug-pickle.md` (C1-C10, M*) and `deev-seek-v4.1.md` (F1-F14) -> fixed (commit + test) or open; fix the open high/medium ones (expected: WS unmasked client frame -> 1002, control frame > 125 bytes / fragmented -> 1002, TE+CL ambiguity -> 400, `kk_events_next` null out-pointer checked before pop, `kk_req_respond` validates headers before marking answered) | no open high/medium; each fix has a regression test | `g01.sh`: raw-socket WS unmasked frame -> close 1002; `curl` with both TE and CL -> 400; Python null-pointer event test keeps the event |
| S02 rules made real | N11 typed handles (magic + typed ctypes pointers), N5 `limits.rs`, N6, N9 tests for all write APIs, `budget.sh` reads `budgets.toml` (N14) | `check_rules.py` clean on the whole crate | `g02.sh`: wrong-handle matrix -> all `KK_EINVAL`; `budget.sh --dry` prints limits equal to `budgets.toml` |
| S03 process safety | fork guard in wrapper, SIGPIPE `SIG_DFL` survival, kernel never touches signals | child after fork raises `KernelError(KK_ESTATE)` within 1 s, no deadlock | `g03.sh`: Python with `signal.signal(SIGPIPE, SIG_DFL)` writes to a closed client 100x, process alive; fork test with 3 s timeout |
| S04 musl | build and full test run in an Alpine podman image (system libcurl) | same gate GREEN on musl | `g04.sh`: `ldd` shows only musl + libcurl; Python tests both impls on musl |
| S05 portable code | `src/platform.rs` (N16), library suffix in wrapper, CA probe for `bundled-curl`, feature `bundled-curl` builds | Linux build with and without the feature; no `/proc` in the library | `g05.sh`: `bundled-curl` .so has no `libcurl` NEEDED and fetches `https://` from a local TLS mock (stdlib `ssl` server with a test CA via `SSL_CERT_FILE`) |
| S06 kikolib client side | `kikolib/kernel_impl.py`: factory impls "kernel" for http, sse, retry, tokens; probe = load + ABI; lazy import | `test_kikolib_http/sse/retry/tokens` GREEN with impl stdlib and kernel; `COMPAT.md` empty or approved | `g06.sh`: parity run; `KIKO_HTTP_IMPL=stdlib` forces fallback; missing `.so` -> stdlib + 1 DEBUG line |
| S07 kikolib server side | factory impls "kernel" for server and websocket; kikolib server API mapped onto `kikokernel.Server` | `test_kikolib_server*/websocket` GREEN both impls | `g07.sh`: parity run; `curl` 413/411/503/keep-alive checks through the kikolib API on both impls give equal output |
| S08 kiko-lite end to end | kiko-lite runs on kikolib with the kernel against the mock | kiko gateway tests (`gateway/tests/kiko`) GREEN on both impls | `g08.sh`: `/health`, `/v1/models`, stream equal to mock byte for byte on both; SIGTERM mid-stream -> exit 0; key never in stderr |
| S09 budgets B | `budget.sh` for kiko-lite on stdlib vs kernel; `docs/SIZE.md` both columns | every `BUDGET ... OK` | `g09.sh`: budgets section B (below); soak 1,000 streams; every curl gate 3x (N13) |
| S10 packaging B | `tools/build_wheel.py`, wheels (manylinux/musllinux via `bundled-curl`), tar.gz + `install.sh`/`uninstall.sh` (system libcurl), FreeBSD/OpenBSD build script, `kernel.yml` CI matrix, `kikolib[kernel]` extra | fresh venv: wheel installs offline, `kikolib.factory.report()` says kernel; uninstall leaves nothing | `g10.sh`: `auditwheel show` tag ok; venv smoke; `install.sh --prefix $TMP` then `uninstall.sh` -> empty tree. BSD/macOS rows: CI green (owner push) |

### Phase A - rexlib / lib-rex on the kernel (S11-S20)
| Step | Build | Done when | Gate asserts |
|---|---|---|---|
| S11 baseline | `rex/rexlib/bench/bench.py` (stdlib): pure-Python rexlib vs mock: idle RSS of a lib-rex `Runtime`, `import rexlib` ms, first-chunk latency, CPU per 1,000-chunk stream, soak 1,000 streamed turns, grep/glob on a generated 50,000-file tree (fallback vs C++) | `docs/rust/REXLIB-BASELINE.md` with numbers; each planned port marked GO (expected win >= 2x CPU or >= 3x fs) or DROP | `g11.sh`: bench prints `BENCH name value unit` lines, run twice, spread < 20 % |
| S12 ABI 1.1 SSE | `kk_abi_minor`, `kk_sse_parser_new2(opts: max_event, max_total, keep_id)`; CR-only line split | rexlib SSE golden cases equal; kiko goldens unchanged | `g12.sh`: golden diff 0 for both parsers; 64 MiB+1 stream -> `KK_ETOOBIG` |
| S13 rexlib HTTP backend | `providers/kernel_http.py` (`request(...)` interface of `providers/http.py`), `default_http()`, `backend_info()`, `KernelError` -> `ProviderError` kinds; endpoint/credential checks stay in `transport.py` | all `test_rexlib_*` GREEN with both backends | `g13.sh`: parity; error messages contain no key/query (canary); plain-http-to-remote still refused before any byte |
| S14 streaming + cancel | `iter_lines` over `kk_resp_next_line`, SSE via S12 parser, rexlib read timeout -> `*_idle_ms` (N4); loop `Stop`/`run_timeout` closes the response | `test_rexlib_streaming`, `loop_streaming`, `gateway_stream` GREEN both | `g14.sh`: stop after 2 chunks -> mock connection closed < 1 s; 3x-idle trickle stream completes |
| S15 no hidden retries | kernel retry = NULL for model calls; router keeps fallback policy | router tests GREEN both; request counts equal across impls | `g15.sh`: `/mock/count` after 500, timeout, drop, 429 scenarios equals the router's planned attempts exactly |
| S16 fs search (if S11 = GO) | `kk_fs_glob_*`, `kk_fs_grep_*`: iterator handles, max results/depth/file size, deadline `*_total_ms`, no symlink loops, cancel on free; `core/native` loader prefers kernel, else `_fallback.py`; C++ `rex/native` removed after parity | fs goldens equal; win >= 3x vs fallback | `g16.sh`: goldens; symlink loop fixture terminates; 1 GB sparse file skipped by size cap |
| S17 lib-rex end to end | lib-rex e2e (a)-(g) of `2026-12-04-lib-rex.md` and `rex rt` against the mock on both | GREEN both | `g17.sh`: README five-line example run literally on both; DB rows equal |
| S18 budgets A | `budgets.toml` section A vs S11 baseline | every `BUDGET ... OK` | `g18.sh`: budgets A; soak; 3x flake run |
| S19 packaging + portability A | extras `[kernel]`, `container/probe.py` BSD/macOS via `ps`, Windows untouched; wheel stays `py3-none-any` | fresh venv with and without `kiko-kernel`: same answers; Windows test run (pure) unchanged | `g19.sh`: two venvs, one prompt, equal output; `rexlib.backend_info()` correct in both; CI rows add rexlib |
| S20 docs + hand-over | `READING-GUIDE.md` update, user-guide section "native kernel" (kikolib + rexlib), `COMPAT.md` final, `SIZE.md` | Opus final audit no high finding | `g20.sh`: whole gate S01-S19 replay GREEN; docs build |

### Budgets (`budgets.toml`, kit-owned; target / RED limit)
| What | Target | RED above | How |
|---|---|---|---|
| `.so` stripped, system libcurl, x86_64 | 1.0 MB | 1.5 MB | `stat` |
| `.so` with `bundled-curl` (wheel) | 3.5 MB | 5 MB | `stat` |
| `kikokernel.load()` (dlopen + ABI) | 10 ms | 25 ms | median of 20 cold `python3 -c` |
| kiko-lite idle RSS on kernel | 35 MB | 40 MB | `/proc/<pid>/status` VmRSS |
| kernel threads idle (total minus Python threads) | 4 | 6 | `/proc/<pid>/task` minus `threading.active_count()` |
| 20 concurrent streams | 60 MB | 70 MB | S09 load |
| soak 1,000 streams: RSS growth req 100 -> 1,000 | 2 MB | 4 MB | S09/S18 |
| open fds after soak | = idle | idle + 2 | `/proc/<pid>/fd` |
| gateway overhead non-stream, loopback | 5 ms | 10 ms (S14 measured 10.22: S09 must fix or report) | `curl -w %{time_total}` median of 200 |
| `import rexlib` with kernel installed | baseline + 5 ms | baseline + 15 ms | `python3 -X importtime` (kernel loads lazily on first call) |
| lib-rex `Runtime` idle RSS | baseline + 4 MB | baseline + 6 MB | S11 vs S18 |
| CPU per 1,000-chunk stream (rexlib) | 50 % of baseline | 80 % (else port DROPPED) | `resource.getrusage` |
| grep/glob 50,000 files | 3x faster than fallback | 2x (else DROP S16) | bench |

## 6. Review points (Opus)

Every step: implementer hands back with `GATE: GREEN`; Opus judge reads the diff + gate log (ACCEPT/REJECT with
reasons; one retry; second REJECT = step split or done by Opus). Deeper Opus reviews (fresh context, code not
conclusions) at:
1. **after S00** - kit self-review (budgets, goldens generated from real code, rules checker catches each N-bug on a
   planted sample - the checker is tested against the 13 historical bugs).
2. **after S02** - FFI safety: guard, magic, typed handles, SAFETY notes; this is the base for everything later.
3. **after S05** - portability and `bundled-curl` TLS (CA discovery, no OpenSSL leak).
4. **after S08** - parity: kikolib public API unchanged, `COMPAT.md` honest.
5. **after S10** - Phase B release audit (everything since the last tag; owner's rule: no tag without an
   independent Opus audit; Fable optional for the concept) -> tags `kiko-kernel-v0.2.0`, `kikolib-v0.4.0`.
6. **after S11** - go/no-go per rexlib port from the measured baseline (DROP is a valid, cheap result).
7. **after S15** - streaming, cancel and retry semantics in rexlib (money: duplicate paid calls).
8. **after S20** - Phase A release audit -> `rexlib-v0.10.0`, `lib-rex-v0.5.0`.

## 7. Risks and open questions

Risks (technical; decided here):
* `curl-sys` `rustls` backend is younger than OpenSSL; if S05 fails, wheels fall back to `static-curl` + vendored
  OpenSSL (size budget 5 MB) and only OS packages use the system libcurl.
* macOS and BSD cannot run on the home Linux box (macOS not at all): only CI rows test them; a red row blocks the
  release, not the step.
* Implementer bends budgets or tests (happened in S14): N14/N17 + protected kit files + sha256 check.
* Fork-heavy hosts (multiprocessing `fork`) - S03 makes it an error, not a hang; documented.
* rexlib gains may be small (network-bound, models are slow): S11 decides per port; the plan accepts "kernel only for
  transport" as success.
* Two consumers of one ABI (kiko, rex): additive minor versions only; the wrapper checks the minor it needs.

Questions for the owner (yes/no, one at a time):
1. Scope: rexlib keeps its logic in Python and gets the Rust kernel only for transport, streaming and file search
   (most of its 7,000 lines stay readable Python) - agreed?
2. Publishing: a new binary package `kiko-kernel` on PyPI under the owner's account (Linux and macOS wheels; BSD
   builds from source) - agreed?
