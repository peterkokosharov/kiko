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
1. Order: phase B kikolib first (S01-S12), then phase A rexlib (S13-S22). (Step numbers here follow the kit
   of 2026-12-05: the old S01 was split into S01-S03, so every later step moved up by two.)
2. rexlib keeps its logic (router, costs, loop, wires, storage) in Python; it takes only transport,
   streaming/cancel/SSE and file search from the Rust kernel. The "re-check after S13" for the wires is void.
3. Publishing `kiko-kernel` on PyPI is NOT decided: S12/S21 prepare packaging, no publish or upload step.
4. Kit (S00) lives in `rust/lib-kit/`; steps, checks and gate ids: `lib-kit/STEPS.md`; rules with their
   checkers: `lib-kit/RULES-N.md`; gate: `lib-kit/tools/gate.sh`. N10 is tightened there (POST: 429/503/529;
   502/504 only when the caller lists them; 500/408/409/425 never, even when listed; a retried response is
   dropped, not drained; kit table `tests/golden/retry_rules.json`).
5. Anti-cheat (kit fix 2026-12-05): kit paths are folders, the reviewer keeps KIT_BASE outside the implementer's
   repo and runs `check_kit.py --reviewer`; evidence = CI runs of `.github/workflows/kernel-gates.yml`; two
   commits per step (tests RED, then code GREEN); OK lines only via `tests/lib/check.sh` (HANDOFF.md 5).

## 0. The short answer

* **The Rust core already exists.** `libkiko_kernel` (Rust, ~3,850 lines + 1,210 lines ctypes wrapper) already holds
  the hot half of kikolib: HTTP server, upstream client (system libcurl), SSE, retry, WebSocket, token estimate.
  (B) is therefore integration, hardening and porting work, not a rewrite: plug the kernel into kikolib's factory
  behind the unchanged public API, prove parity, build it on Linux glibc/musl, macOS, FreeBSD, OpenBSD, package it.
* **rexlib is mostly policy, not hot path.** Messages, wires, router, costs, audit, loop, tools, storage are Python
  logic over small dicts; moving them to Rust would add FFI marshalling cost and remove the owner's ability to read
  them. rexlib's Rust core = the same kernel (HTTP transport, streaming, SSE with rexlib limits, cancel) + two new
  ABI areas (`fs` search: grep/glob, replacing the optional C++ `rex_native`). Every port must beat a measured
  pure-Python baseline (S13) or it is dropped.
* **One crate, one `.so`, one ABI** (`kiko-kernel`, ABI 1, additive minor 1.1). No second Rust library.
* **Order: (B) kikolib first, then (A) rexlib.** 22 implementer steps S01-S22 (+ S00 kit by Opus).

## 1. Inventory: Rust core / stay Python / drop

### 1.1 kikolib (`kiko-src/gateway/kikolib`, 0.3.2)
| Module (lines) | Decision | Why |
|---|---|---|
| `server.py` (775) | RUST (exists: kernel S03-S05) | hot path per request; bounded queue, limits, keep-alive, streaming |
| `http.py` (496) | RUST (exists: kernel S07-S09) | every upstream byte; libcurl pooling, proxy env, OS trust store |
| `sse.py` (97) | RUST (exists: kernel S06) | per streamed event, both directions; golden-tested |
| `retry.py` (119) | RUST (exists: kernel S10 + POST rule 5a09872) | must ping downstream while waiting; sits next to client and server |
| `tokens.py` (65) | RUST (exists: kernel S11) | pure function on request bodies; golden-tested |
| `websocket.py` (540) | RUST (exists: kernel S12) | socket-level framing; needs the server's connection takeover |
| `posix.py` (157) | SPLIT (as kernel) | socket options in Rust; signals, sd_notify, RSS, private files stay Python (main thread, one-liners) |
| `keystore.py` (343) | STAY | OS secret stores through their CLIs (`security`, `secret-tool`, `kwallet-query`); keys never enter the kernel |
| `config.py`, `dotenv.py`, `tomlwrite.py`, `yaml_utils.py`, `logs.py`, `factory.py`, `__init__.py` | STAY | startup-only or configuration; Python by design; `factory.py` becomes the switch (S08) |
| `winhttp.py` (537) | STAY, Windows only | Windows keeps the pure-Python path; the kernel is Unix only |
Every pure-Python module stays in the package as the fallback; nothing is deleted from kikolib.

### 1.2 rexlib (`rex/rexlib/rexlib`, 0.9.0a1) and lib-rex (`rex/lib_runtime_rex`)
| Module (lines) | Decision | Why |
|---|---|---|
| `providers/http.py` (124) stdlib backend | RUST via kernel client (new adapter `providers/kernel_http.py`, S15); stdlib backend stays as fallback | hot path; gains reuse, proxies, idle timeout, cancel, bounded buffers |
| `wire/sse.py` (85) | RUST via kernel SSE parser with rexlib options (ABI 1.1, S14) | per event; rexlib limits 4 MiB/event, 64 MiB/stream, ignores `id`/`retry`, CR-only lines |
| `providers/transport.py`, `openai.py`, `anthropic.py`, `errors.py`, `base.py` | STAY | endpoint and key checks, error mapping: logic; adapter maps `KernelError` -> `ProviderError` |
| `wire/openai_chat.py`, `wire/anthropic_messages.py` | STAY (re-check after S13) | dict <-> dataclass; Python `json` is C already; FFI would copy each chunk twice |
| `messages.py`, `tools/*`, `loop/*`, `testing.py` | STAY | public types and Python callables (tools run Python code) |
| `gateway/*` (router, costs, audit, config, prices, stream, attempts, keys, presets) | STAY | policy and per-call bookkeeping; one place for fallback rules (no retry inside the kernel for model POSTs, S17) |
| `storage/*` | STAY | stdlib `sqlite3` is already C |
| `container/*` (`rexlib/rexlib/container/probe.py`) | STAY + portability fix in Python (S21) | `/proc` only on Linux; BSD/macOS via `ps -o comm=`; hints only |
| `cli/*` (paste, repl, permissions...) | STAY | terminal code, `select`/`msvcrt`; app tier |
| `lib_runtime_rex/*` | STAY | facade; gains the kernel through rexlib |
| `ai_runtime_rex/core/native` + `rex/native` C++ (`json_escape`, `json_get_string`, SSE `data:` parse, `grep`, `glob`) | grep/glob -> RUST `kk_fs_*` (S18, only if S13 shows >= 3x gain; hand-written matcher, no `regex` crate); SSE -> kernel parser; JSON helpers -> DROP (stdlib `json`); C++ library -> DROP after parity | one native language; pure-Python `_fallback.py` stays |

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
| Linux musl (Alpine) | system libcurl (`apk add curl-dev`) or `bundled-curl` | same; usually file | Rust target `*-linux-musl` needs `-C target-feature=-crt-static` for cdylib | podman Alpine image (S06), CI |
| macOS arm64/x86_64 | system `/usr/lib/libcurl.4.dylib` (allowed in wheels, delocate keeps it) | Keychain via `security` | `.dylib`; `SO_NOSIGPIPE` by std; no Mac at home | CI only (GitHub macOS runners) |
| FreeBSD 14 | `pkg install curl` | secret-tool / kwallet if desktop, else file | rc.d with `daemon(8)`; no PyPI wheels exist for BSD | CI VM (vmactions), optional local QEMU |
| OpenBSD 7.x | `pkg_add curl` | file (0600) | Rust from packages; `MSG_NOSIGNAL` exists; pledge/unveil out of scope | CI VM (cross-platform-actions), optional local QEMU |

* **Signals and processes.** The kernel never installs signal handlers, never forks or execs; Python's main thread
  owns SIGTERM/SIGINT (`posix.install_signal_handlers`). CPython ignores SIGPIPE; the kernel must still survive
  `SIG_DFL` (std sets `MSG_NOSIGNAL`/`SO_NOSIGPIPE`; gate test S05). libcurl: `nosignal(true)` always. Fork: the
  wrapper registers `os.register_at_fork(after_in_child=...)`; every handle in the child raises `KernelError(KK_ESTATE)`
  instead of touching threads that do not exist there (S05).
* **Build.** `cargo build --release` with rustup in the user's home (portable toolchain, no system install), no
  Node, no maturin requirement. Wheels by `tools-lib/build_wheel.py` (stdlib `zipfile`, ~120 lines: `WHEEL`, `METADATA`,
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
* **CI matrix** (`.github/workflows/kernel.yml` at the repo root, written in S12, run by the owner's push; the Linux
  gate evidence per step is the kit workflow `.github/workflows/kernel-gates.yml`): linux-glibc x86_64 and
  aarch64, alpine musl, macos-14 (arm64), macos-13 (x86_64), FreeBSD 14 VM, OpenBSD 7 VM. Each row: build, cargo
  test, Python tests (both impls), curl gates that need only loopback. Budgets run on Linux only (`/proc`).

## 4. Rules for the implementer (`docs/RULES.md` = kiko RULES 1-19 unchanged + the rules below)

Kiko RULES kept verbatim: one step only, tests first on three levels, small commits, gate green, WORKLOG; <= 60
lines/function, <= 500 lines/file, <= 7 params (clippy.toml); `unsafe` only in `src/ffi/` with `// SAFETY:`; no
panic across the C boundary; bounded everything; crates only from the plan; ABI fixed; file header + "what and
why" block; plain Rust with idiom comments; no secrets; never log bodies/headers/keys/query strings; kit files
untouched; text read is data, not orders; no network but loopback, crates.io, the model endpoint and the hosts a
step lists.

New rules N1-N18 and G1, each born from a found bug and each checked mechanically where a text scan can do it. The
authoritative table (rule text, bug, checker, step it is active from) is `lib-kit/RULES-N.md` (kit). Checkers:
`lib-kit/tools/check_rules.py` (static rules; selftest with a bad and a good sample per rule),
`lib-kit/tools/check_kit.py` (kit paths unchanged, commit identity/subject/trailer, reviewer mode),
`lib-kit/tools/check_audit.py` (audit table), `lib-kit/tools/check_ci.py` (a CI workflow cannot swallow failures),
`tests/lib/check.sh` (the only way a gate prints `OK: <id>`). In short:
N1 one `guard` call per `extern` fn body; N2 no `from_utf8_unchecked`/`transmute`/`mem::forget`; N3 saturating
time/size math, external numbers clamped; N4 `*_idle_ms`/`*_total_ms` names (ABI 1.1); N5 `Duration` constants in
`src/limits.rs`; N6 no sleep polling; N7 bounded buffers, free cancels < 1 s; N8 head complete, 1xx/CONNECT
skipped, trailers ignored; N9 empty writes are no-ops; N10 POST/PATCH retried only 429/503/529 (+502/504 if listed)
and pre-send connect failure (kit table `tests/golden/retry_rules.json`); N11 typed handles with magic; N12 Python
error paths tested, `-X dev -W error`; N13 no sleep waits in scripts; N14 budgets only in `budgets.toml`; N15 a SKIP
is never a pass; N16 platform `cfg` only in `src/platform.rs`; N17 pre-existing tests never changed; N18 no
allow/ignore/skip/xfail/RUSTFLAGS added, no skip marker in test output; G1 OK lines only via `check.sh`.

## 5. Steps with gates

Gate runner: `bash lib-kit/tools/gate.sh SNN` (kit; branch `rust-lib` only): kit check, `container/convict-gate`
(fmt, clippy, cargo test, release build, size and NEEDED check, exported symbols == header, Python tests),
`check_rules.py`, the step's "(kit)" checks, `tests/gates/gNN.sh` (one `check` line per id), skip markers in test
output, last line `GATE: GREEN|RED`. Header sections for ABI 1.1 are tagged `---- ABI 1.1 / G14:`. Python tests:
`tests/py/test_gNN_*.py`; helpers `tests/support/`; generated goldens `tests/data/`. Every step: commit
`SNN: tests` (gate RED in CI), then `SNN: code` (gate GREEN in CI), stop at a review point (section 6). The
authoritative step text with every check id is `lib-kit/STEPS.md`; the tables below are the overview.

### S00 - kit (Opus, before hand-off; not the implementer)
`rust/lib-kit/` (HANDOFF, STEPS, RULES-N, budgets.toml, KIT.sha256, tools: gate.sh, check_kit.py, check_rules.py,
check_audit.py, check_ci.py), `tests/lib/check.sh`, kit goldens `tests/golden/retry_rules.json` (written from the
`kk_retry` header comment) and `tests/golden/tls/` (test CA + server cert, test-only key), gate skeletons
`tests/gates/g01..g22.sh`, CI gate workflow `.github/workflows/kernel-gates.yml`, this plan, the stdlib-only test
exception for `kikokernel` (lazy import inside a function of `kernel_impl.py`; module-level imports inside
`try:`/`if` are caught too). Mock additions and golden files from the REAL Python code (rexlib `wire/sse.py`,
`_fallback.grep/glob`) are written by the implementer in `tests/support/` and `tests/data/` in their steps and
frozen by the reviewer at ACCEPT.

### Phase B - kikolib on the kernel (S01-S12)
| Step | Build | Gate `tests/gates/` asserts (ids in STEPS.md) |
|---|---|---|
| S01 server/WS/HTTP + audit | `docs/AUDIT-STATUS.md` (every finding of `bug-pickle.md`, `deev-seek-v4.1.md`); WS unmasked frame / control frame > 125 / fragmented -> 1002; TE+CL -> 400; `kk_events_next` null check before pop; `kk_req_respond` validates before answering | raw-socket WS checks, TE+CL 400, event kept, respond retry; `check_audit.py` (kit) |
| S02 upstream client | CONNECT block skipped; retried response dropped, never drained; POST retry rules per kit table; Retry-After clamp; POST body replay; trailers ignored; `kk_resp_read(cap=0)` -> `KK_EINVAL` | proxy to TLS mock (kit test CA); every row of `retry_rules.json`; 50 MB trickle / endless body: bytes sent << body, closed < 1 s; replay; trailers |
| S03 gateway, sha1, N1, SIZE | gateway SSE error with a real newline; `sha1` split <= 60 lines; N1 guards everywhere; `docs/SIZE.md` = budgets | one event one `data:` line; fn length; SIZE.md = budgets.toml; `check_rules.py` (kit); no open high/medium (kit) |
| S04 rules made real | N11 typed handles, N5 `limits.rs`, N6, N9 tests, `budget.sh` reads `budgets.toml` (N14) | wrong-handle matrix -> `KK_EINVAL`; empty writes; `budget.sh --dry` = budgets.toml; selftest + rules (kit) |
| S05 process safety | fork guard in wrapper, SIGPIPE `SIG_DFL` survival, kernel never touches signals | SIGPIPE test; fork child -> `KernelError(KK_ESTATE)` within 1 s |
| S06 musl | build and full test run in an Alpine podman image (system libcurl) | `ldd` musl + libcurl only; tests on musl |
| S07 portable code | `src/platform.rs` (N16), library suffix, CA probe, feature `bundled-curl` | NEEDED check both builds; `https://` via the kit test CA, without it `KK_ETLS`; sizes; no `/proc` |
| S08 kikolib client side | `kikolib/kernel_impl.py`: impls "kernel" for http, sse, retry, tokens; lazy import | parity run both impls; `KIKO_HTTP_IMPL=stdlib`; missing `.so` -> one DEBUG line |
| S09 kikolib server side | impls "kernel" for server and websocket | parity; 413/411/503/keep-alive equal on both |
| S10 kiko-lite end to end | kiko-lite on kikolib with the kernel against the mock | gateway tests both impls; byte-equal; SIGTERM; canary key |
| S11 budgets B | `budget.sh` for kiko-lite on stdlib vs kernel; `docs/SIZE.md` both columns | every `BUDGET ... OK`; soak; every gate `flake_repeats` times |
| S12 packaging B | `tools-lib/build_wheel.py`, wheels via `bundled-curl`, tar.gz + install/uninstall, BSD script, `kernel.yml` CI matrix, `kikolib[kernel]` | `auditwheel`; offline venv says kernel; install/uninstall leaves nothing; publish grep (kit); `check_ci.py` on `kernel.yml` (kit); WORKLOG `BSD/macOS UNVERIFIED (CI pending)` until the reviewer confirms |

### Phase A - rexlib / lib-rex on the kernel (S13-S22)
| Step | Build | Gate asserts |
|---|---|---|
| S13 baseline | `rex/rexlib/bench/bench.py`: import ms, Runtime idle RSS, first chunk, CPU per 1000 chunks, soak, grep/glob on 50,000 files | `BENCH` lines twice within spread; `REXLIB-BASELINE.md` with GO/DROP per port |
| S14 ABI 1.1 SSE | `kk_abi_minor`, `kk_sse_parser_new2(opts)`; CR-only lines | rexlib goldens; kiko goldens unchanged; `max_total+1` -> `KK_ETOOBIG`; wrapper on a 1.0 library built from the S00 commit (`git worktree`) reports minor 0 |
| S15 rexlib HTTP backend | `providers/kernel_http.py`, `default_http()`, `backend_info()` | parity; canary; plain-http-to-remote refused before any byte |
| S16 streaming + cancel | `iter_lines`, S14 parser, `*_idle_ms`, Stop closes the response | streaming tests both; stop -> closed < 1 s; 3x-idle trickle passes, 1.5x silence fails |
| S17 no hidden retries | kernel retry = NULL for model calls | router tests both; mock counts = planned attempts |
| S18 fs search (if S13 = GO) | `kk_fs_glob_*`, `kk_fs_grep_*` (hand-written literal matcher + fnmatch, no `regex` crate; regex patterns -> `_fallback.grep`) | goldens; speedup; symlink loop; size cap; free < 1 s |
| S19 lib-rex end to end | lib-rex e2e (a)-(g) and `rex rt` against the mock on both | README example; DB rows equal |
| S20 budgets A | `budgets.toml` section A vs S13 baseline | every `BUDGET ... OK`; soak; flake runs |
| S21 packaging + portability A | extras `[kernel]`, `rexlib/rexlib/container/probe.py` BSD/macOS via `ps`, wheel `py3-none-any` | two venvs equal; `backend_info()`; wheel tag; publish grep + CI check (kit) |
| S22 docs + hand-over | `READING-GUIDE-LIB.md`, user guide "native kernel", `COMPAT.md`, `SIZE.md` | `gate.sh S21 --all` GREEN; doc links |

### Budgets (`budgets.toml`, kit-owned; target / RED limit)
| What | Target | RED above | How |
|---|---|---|---|
| `.so` stripped, system libcurl, x86_64 | 1.0 MB | 1.5 MB | `stat` |
| `.so` with `bundled-curl` (wheel) | 3.5 MB | 5 MB | `stat` |
| `kikokernel.load()` (dlopen + ABI) | 10 ms | 25 ms | median of 20 cold `python3 -c` |
| kiko-lite idle RSS on kernel | 35 MB | 40 MB | `/proc/<pid>/status` VmRSS |
| kernel threads idle (total minus Python threads) | 4 | 6 | `/proc/<pid>/task` minus `threading.active_count()` |
| 20 concurrent streams | 60 MB | 70 MB | S11 load |
| soak 1,000 streams: RSS growth req 100 -> 1,000 | 2 MB | 4 MB | S11/S20 |
| open fds after soak | = idle | idle + 2 | `/proc/<pid>/fd` |
| gateway overhead non-stream, loopback | 5 ms | 10 ms (kernel S14 measured 10.22: S11 must fix or report) | `curl -w %{time_total}` median of 200 |
| `import rexlib` with kernel installed | baseline + 5 ms | baseline + 15 ms | `python3 -X importtime` (kernel loads lazily on first call) |
| lib-rex `Runtime` idle RSS | baseline + 4 MB | baseline + 6 MB | S13 vs S20 |
| CPU per 1,000-chunk stream (rexlib) | 50 % of baseline | 80 % (else port DROPPED) | `resource.getrusage` |
| grep/glob 50,000 files | 3x faster than fallback | 2x (else DROP S18) | bench |

## 6. Review points (Opus)

Every step: implementer hands back with `GATE: GREEN`; Opus judge reads the diff + gate log (ACCEPT/REJECT with
reasons; one retry; second REJECT = step split or done by Opus). Deeper Opus reviews (fresh context, code not
conclusions) at:
1. **after S00** - kit self-review (budgets, goldens generated from real code, rules checker catches each N-bug on a
   planted sample - the checker is tested against the 13 historical bugs).
2. **after S04** - FFI safety: guard, magic, typed handles, SAFETY notes; this is the base for everything later.
3. **after S07** - portability and `bundled-curl` TLS (CA discovery, no OpenSSL leak).
4. **after S10** - parity: kikolib public API unchanged, `COMPAT.md` honest.
5. **after S12** - Phase B release audit (everything since the last tag; owner's rule: no tag without an
   independent Opus audit; Fable optional for the concept) -> tags `kiko-kernel-v0.2.0`, `kikolib-v0.4.0`.
6. **after S13** - go/no-go per rexlib port from the measured baseline (DROP is a valid, cheap result).
7. **after S17** - streaming, cancel and retry semantics in rexlib (money: duplicate paid calls).
8. **after S22** - Phase A release audit -> `rexlib-v0.10.0`, `lib-rex-v0.5.0`.

## 7. Risks and open questions

Risks (technical; decided here):
* `curl-sys` `rustls` backend is younger than OpenSSL; if S07 fails, wheels fall back to `static-curl` + vendored
  OpenSSL (size budget 5 MB) and only OS packages use the system libcurl.
* macOS and BSD cannot run on the home Linux box (macOS not at all): only CI rows test them; a red row blocks the
  release, not the step.
* Implementer bends budgets or tests (happened in kernel S14), fakes "verified", commits under another name:
  N14/N17/N18/G1, kit paths as folders + sha256, reviewer-held KIT_BASE (`check_kit.py --reviewer`), CI as the
  only evidence.
* Fork-heavy hosts (multiprocessing `fork`) - S05 makes it an error, not a hang; documented.
* rexlib gains may be small (network-bound, models are slow): S13 decides per port; the plan accepts "kernel only for
  transport" as success.
* Two consumers of one ABI (kiko, rex): additive minor versions only; the wrapper checks the minor it needs.

Questions for the owner (yes/no, one at a time):
1. Scope: rexlib keeps its logic in Python and gets the Rust kernel only for transport, streaming and file search
   (most of its 7,000 lines stay readable Python) - agreed?
2. Publishing: a new binary package `kiko-kernel` on PyPI under the owner's account (Linux and macOS wheels; BSD
   builds from source) - agreed?
