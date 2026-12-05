<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# STEPS S01-S20 (KIT-OWNED)

Plan: `docs/PLAN-LIB.md`. Paths are relative to `rust/` unless they start with `gateway/` (kiko repo root) or
`$REX/` (the rex checkout, default `../rex` next to the kiko checkout). Gate: `bash lib-kit/tools/gate.sh SNN`.
Every step: tests first (Rust, Python, `tests/gates/gNN.sh`), then code, `docs/WORKLOG.md` line, gate GREEN.
`gNN.sh` prints exactly one line `OK: SNN.k` per check id `[SNN.k]` below (and nothing that starts with `OK: `
when the check failed); it exits non-zero on any failure. The gate fails if an id has no OK line.
Python tests in every `gNN.sh` run as `python3 -X dev -W error` (N12).
New mock routes (slow head, trickle, silence, close-after-request, big retryable body, trailers) go into
`tests/lib/mock_lib.py`, which imports and extends `tests/mock_upstream.py` (kit, never edited) and prints the
same `listening on HOST:PORT` line. Golden files you need are generated from the REAL Python code by a script
in `tests/lib/` and stored in `tests/data/`; Opus freezes them at the step's ACCEPT.
Allowed `SKIPPED:` lines: only those in `lib-kit/budgets.toml [skips]` (all empty now). Budgets: read them from
`lib-kit/budgets.toml` (stdlib `tomllib`), never write a number limit in a script (N14).
"Review" = stop after the push and wait for Opus (HANDOFF.md section 4).

## S01 audit close + open review items
Build:
- `docs/AUDIT-STATUS.md`: one row per finding of `bug-pickle.md` (C1-C10, M1-M12, lows) and `deev-seek-v4.1.md`
  (F1-F14): `id | fixed in <commit> + <test name>` or `open: <why, which step>`. Fix every open high/medium.
- WS: unmasked client frame -> close 1002; control frame > 125 bytes or fragmented -> 1002. HTTP: request with
  both `Transfer-Encoding` and `Content-Length` -> 400. `kk_events_next` checks the out-pointer before it pops.
  `kk_req_respond` validates headers before it marks the request answered.
- Proxy CONNECT: the `HTTP/1.1 200 Connection established` block of an HTTPS proxy must not end the head or add
  headers. Use `CURLOPT_SUPPRESS_CONNECT_HEADERS` if the `curl` crate exposes it, else in `transfer.rs` reset the
  collected headers on every new status line and send `HeadEnd` only for the final (non-1xx, non-CONNECT) block.
- Retry wait: never drain a retryable response body. Drop (free) it, which cancels the transfer; the connection
  is not reused. No unbounded loop remains in `kk_http_send`.
- POST retry: with `retry_statuses == NULL` a non-idempotent method is retried only for 429/503/529 (+ connect
  failed before the first byte). 502/504 for POST only if the caller lists them in `retry_statuses` (the
  `kk_retry` header comment says so). The table goes to `tests/data/retry_rules.json` (method x failure ->
  retry yes/no; `tests/golden/` is kit) and is tested.
- POST body replay: install a `seek_function` (or `CURLOPT_POSTFIELDS` copy) so curl can rewind the body on a
  reused dead connection or a 307/308; test: first connection closed by the mock after the request, second try
  sends the full body (mock `/mock/echo` `body_len`).
- Chunked trailers: header lines that arrive after `HeadEnd` are ignored (never appended to the headers).
- Gateway: test that an upstream error message with a REAL newline (`"a\nb"`, not the two characters) still
  gives exactly one SSE event of one `data:` line.
- `src/ws.rs` `sha1` split so every function is <= 60 lines (clippy threshold already 60; prove with
  `cargo clippy` and a line count).
- `kk_resp_read` with `cap == 0` or `buf == NULL` returns `KK_EINVAL` (header comment, kit) and never `KK_EOF`.
- N1: move the null checks of every `*_free` and the static of `kk_version` inside `guard`/`guard_or`.
- `docs/SIZE.md`: limits column = `lib-kit/budgets.toml` values (`[lib]`, `[b]`), result OK/OVER honestly; the
  10.22 ms overhead stays OVER until S09. No other limit in the file.
Done when: no open high/medium in `AUDIT-STATUS.md`; each fix has a regression test; check ids below OK.
Checks (`tests/gates/g01.sh`):
- [S01.1] raw-socket WS client sends an unmasked text frame -> server answers close frame code 1002
- [S01.2] raw-socket WS ping with 126-byte payload -> close 1002; fragmented ping (FIN=0) -> close 1002
- [S01.3] `curl` request with both `Transfer-Encoding: chunked` and `Content-Length` -> HTTP 400
- [S01.4] Python: `kk_events_next(NULL)` with one event queued returns `KK_EINVAL`; the event is still there
- [S01.5] `kk_req_respond` with an invalid header name -> error, and a second valid respond still works
- [S01.6] HTTPS request through a local CONNECT proxy (stdlib test helper `tests/lib/connect_proxy.py`) to a local
  TLS mock: status = final status, no header from the CONNECT block, body complete
- [S01.7] POST retry table `tests/data/retry_rules.json` matches `/mock/stats` request counts for every row
  (429, 502, 503, 504, 529, 500, 408, connect refused, read timeout, drop after head)
- [S01.8] retryable response with a 50 MB body: the retry happens without reading the body (time < 2 s)
- [S01.9] POST body replay after a closed keep-alive connection: mock sees full `body_len` twice
- [S01.10] chunked response with trailers: header count equals the head's headers only
- [S01.11] gateway SSE error with a real newline -> one event, one `data:` line, valid JSON
- [S01.12] every function in `src/ws.rs` <= 60 lines (count from `fn` to its closing brace)
- [S01.13] `kk_resp_read(cap=0)` -> `KK_EINVAL`; the next normal read still returns the body
- [S01.14] `docs/SIZE.md` limit column equals `budgets.toml` (script compares the numbers)

## S02 rules made real
Build: N11 typed handles (`magic: u32` first field, checked in `src/ffi/`; Python one `POINTER(<Opaque>)` per
kind, no `c_void_p`); `src/limits.rs` with every `Duration` constant (N5); `sleep_with_pings` moved to
`src/retry.rs` (N6); N9 empty-write tests for every write API; `tests/budget.sh` reads every limit from
`budgets.toml` and has `--dry` (N14), uses `tests/curl/lib.sh` waits (N13); file headers on every `src/` and
`python/` file (RULES 12).
Done when: `check_rules.py --step S02` clean. Checks (`g02.sh`):
- [S02.1] wrong-handle matrix: every handle kind passed to every function of another kind -> `KK_EINVAL`, no crash
- [S02.2] every write API with `b""` (stream write, ws send text/binary, server body) is a no-op, stream continues
- [S02.3] `tests/budget.sh --dry` prints `LIMIT <name> <value>` equal to `budgets.toml` for every `[lib]`/`[b]` key
- [S02.4] `check_rules.py --selftest` passes and `check_rules.py --step S02` prints `RULES: OK`
Review 2 (FFI safety) after S02.

## S03 process safety
Build: wrapper `os.register_at_fork(after_in_child=...)`: every handle in the child raises
`KernelError(KK_ESTATE)`; kernel never installs signal handlers; survives SIGPIPE `SIG_DFL`.
Checks (`g03.sh`):
- [S03.1] Python with `signal.signal(SIGPIPE, SIG_DFL)` writes 100x to a closed client; process alive, exit 0
- [S03.2] `os.fork()` child calls a client and a server method -> `KernelError` code `KK_ESTATE` within 1 s
  (whole test under `timeout 3`)
- [S03.3] `grep` proves no `signal(`/`sigaction` in `src/`

## S04 musl
Build: `tests/lib/alpine.Containerfile` + script; build and full test run in Alpine with podman, system libcurl.
Checks (`g04.sh`):
- [S04.1] `ldd` of the musl `.so` lists only musl libc and libcurl (+ its deps)
- [S04.2] `cargo test` and `tests/py` GREEN inside Alpine
- [S04.3] kikolib tests touched by S06/S07 run on musl (until S06 exists: the kernel Python tests)

## S05 portable code
Build: `src/platform.rs` holds every `cfg(target_os)` (N16), each with a test that proves the need; library
suffix (`.so`/`.dylib`) in the wrapper; cargo feature `bundled-curl` (curl-sys `static-curl` + `rustls`); CA
probe: `SSL_CERT_FILE`, else first existing of `/etc/ssl/certs/ca-certificates.crt`,
`/etc/pki/tls/certs/ca-bundle.crt`, `/etc/ssl/cert.pem`. No `/proc` in the library.
Checks (`g05.sh`):
- [S05.1] default build links system `libcurl.so.4`; `bundled-curl` build has no `libcurl` NEEDED
- [S05.2] `bundled-curl` `.so` fetches `https://127.0.0.1:<port>` from a stdlib `ssl` mock with a test CA via
  `SSL_CERT_FILE`; without the CA -> `KK_ETLS`
- [S05.3] `.so` sizes within `[lib]` budgets (both builds)
- [S05.4] `grep -c /proc src` = 0
Review 3 (portability, TLS) after S05.

## S06 kikolib client side
Build: `gateway/kikolib/kernel_impl.py`: factory impls "kernel" for http, sse, retry, tokens; probe = load +
`kk_abi_version()==1`; lazy import of `kikokernel` only inside a loader function (the stdlib-only test allows
exactly that). Parity fixture `impl` in `gateway/tests/kiko/conftest.py` (set by the runner via
`KIKO_TEST_IMPL`). Differences -> `docs/COMPAT.md` (reason; Opus approves).
Checks (`g06.sh`):
- [S06.1] `test_kikolib_http/sse/retry/tokens` GREEN with `KIKO_TEST_IMPL=stdlib` and `=kernel`; result lists equal
- [S06.2] `KIKO_HTTP_IMPL=stdlib` forces the fallback (`factory.report()` says stdlib)
- [S06.3] `KIKO_KERNEL_LIB=/nonexistent` -> stdlib + exactly one DEBUG line, no WARNING
- [S06.4] `test_kikolib_stdlib_only.py` GREEN unchanged

## S07 kikolib server side
Build: factory impls "kernel" for server and websocket; kikolib server API mapped onto `kikokernel.Server`.
Checks (`g07.sh`):
- [S07.1] `test_kikolib_server*`, `test_kikolib_websocket` GREEN on both impls
- [S07.2] `curl` 413 / 411 / 503 / keep-alive through the kikolib API: output equal on both impls

## S08 kiko-lite end to end
Build: kiko-lite on kikolib with the kernel against the mock.
Checks (`g08.sh`):
- [S08.1] `gateway/tests/kiko` GREEN on both impls (same pass list)
- [S08.2] `/health`, `/v1/models`, a stream: byte-equal to the mock on both impls
- [S08.3] SIGTERM mid-stream -> exit 0, no traceback
- [S08.4] canary key `test-key-canary-0001` never in stderr or logs
Review 4 (parity, `COMPAT.md`) after S08.

## S09 budgets B
Build: `tests/budget.sh` for kiko-lite on stdlib vs kernel; `docs/SIZE.md` both columns; fix the overhead.
Checks (`g09.sh`):
- [S09.1] every `[b]` and `[lib] load_ms` budget prints `BUDGET <name> <value> <red> OK` on impl kernel
- [S09.2] soak `[runs] soak_requests` streams: growth and fds within budget
- [S09.3] every curl script and `g01..g08` run `[runs] flake_repeats` times GREEN (N13)

## S10 packaging B (prepare only; no publish)
Build: `tools-lib/build_wheel.py` (stdlib `zipfile`; `WHEEL`, `METADATA`, `RECORD` sha256); wheels
manylinux/musllinux via `bundled-curl`; tar.gz + `install.sh`/`uninstall.sh` (system libcurl);
FreeBSD/OpenBSD build script; `.github/workflows/kernel.yml` matrix; `kikolib[kernel]` extra. NEVER upload to
PyPI or any index (owner has not decided); no `twine`, no token.
Checks (`g10.sh`):
- [S10.1] `auditwheel show` (dev venv) reports the planned tag for the built wheel
- [S10.2] fresh venv, `pip install --no-index` the wheel + kikolib: `kikolib.factory.report()` says kernel
- [S10.3] `install.sh --prefix $TMP` then `uninstall.sh --prefix $TMP` -> empty tree
- [S10.4] `grep -rE 'twine|upload|PYPI_TOKEN' tools-lib .github` finds nothing
Review 5 (phase B release audit) after S10; BSD/macOS rows = CI after the owner's push.

## S11 rexlib baseline
Build: `$REX/rexlib/bench/bench.py` (stdlib): pure-Python rexlib vs mock: `import rexlib` ms, lib-rex `Runtime`
idle RSS, first-chunk latency, CPU per 1000-chunk stream, soak 1000 turns, grep/glob on a generated
50,000-file tree (fallback vs C++). Kernel side for the GO/DROP numbers: the existing `kikokernel` SSE parser
and `kikokernel.Client` on the same mock; for fs the C++ `rex_native` stands in. `docs/rust/REXLIB-BASELINE.md` with numbers and GO/DROP only for the three
ports (HTTP transport, SSE parser, fs search), by `[a] cpu_per_1000_chunks_ratio` and `[a] fs_speedup_x`.
rexlib logic (router, costs, loop, wires, storage) stays Python: no GO/DROP row for it.
Checks (`g11.sh`):
- [S11.1] bench prints `BENCH <name> <value> <unit>` lines; two runs within `[bench] max_spread_pct`
- [S11.2] `REXLIB-BASELINE.md` has a number for every `[a]` key and one GO/DROP per port
Review 6 (go/no-go) after S11. Opus then adds the `---- ABI 1.1` header sections (KIT commit) and the
`kikokernel` exception to `$REX/tests/test_rexlib_rules.py`; S12 starts only after that commit exists.

## S12 ABI 1.1 SSE
Build: `kk_abi_minor()`, `kk_sse_parser_new2(opts)` as the header says; CR-only lines; N4 names in Rust/Python.
Checks (`g12.sh`):
- [S12.1] rexlib SSE golden cases (from real `$REX/rexlib/rexlib/wire/sse.py`, script `tests/lib/make_golden_lib.py`) diff 0
- [S12.2] kiko SSE goldens (`tests/golden/sse_*.json`) unchanged and green
- [S12.3] stream of `max_total + 1` bytes -> `KK_ETOOBIG`
- [S12.4] wrapper on a 1.0 library (no `kk_abi_minor`) reports minor 0 and refuses `new2`

## S13 rexlib HTTP backend
Build: `$REX/rexlib/rexlib/providers/kernel_http.py`, `default_http()`, `rexlib.backend_info()`,
`KernelError` -> `ProviderError`; endpoint/credential checks stay in `transport.py`.
Checks (`g13.sh`):
- [S13.1] all `$REX/tests/test_rexlib_*` GREEN with both backends, same pass list
- [S13.2] canary key and query string never in any error message
- [S13.3] plain http to a non-loopback host refused before any byte (both backends)

## S14 streaming + cancel
Build: `iter_lines` over `kk_resp_next_line`, SSE via S12 parser, read timeout -> `*_idle_ms`; loop
`Stop`/`run_timeout` closes the response.
Checks (`g14.sh`):
- [S14.1] `test_rexlib_streaming`, `test_rexlib_loop_streaming`, `test_rexlib_gateway_stream` GREEN both backends
- [S14.2] stop after 2 chunks -> mock connection closed < 1 s (`/mock/stats`)
- [S14.3] trickle stream 3x the idle limit with data every 0.2x completes; silence 1.5x fails with timeout

## S15 no hidden retries
Build: kernel retry = NULL for model calls; the router keeps the fallback policy.
Checks (`g15.sh`):
- [S15.1] router tests GREEN both backends
- [S15.2] mock request counts after 500 / timeout / drop / 429 scenarios equal the router's planned attempts
Review 7 (streaming, cancel, retry money) after S15.

## S16 fs search (only if S11 said GO)
Build: `kk_fs_glob_*`, `kk_fs_grep_*` per header: iterator handles, max results/depth/file size, deadline
`*_total_ms`, no symlink loops, cancel on free; `core/native` loader prefers kernel, else `_fallback.py`; C++
`rex/native` removed after parity. If S11 said DROP: g16 prints `OK: S16.1..4` only after
`REXLIB-BASELINE.md` shows DROP and no `kk_fs_` symbol exists.
Checks (`g16.sh`):
- [S16.1] fs goldens (from real `_fallback.grep/glob` on a fixture tree) equal
- [S16.2] speedup >= `[a] fs_speedup_x` red
- [S16.3] symlink loop fixture terminates; 1 GB sparse file skipped by the size cap
- [S16.4] free mid-iteration stops the walk < 1 s

## S17 lib-rex end to end
Checks (`g17.sh`):
- [S17.1] lib-rex e2e (a)-(g) of `$REX/docs/design/2026-12-04-lib-rex.md` GREEN on both
- [S17.2] README five-line example run literally on both; storage rows equal

## S18 budgets A
Checks (`g18.sh`):
- [S18.1] every `[a]` budget prints `BUDGET ... OK` against `REXLIB-BASELINE.md`
- [S18.2] soak 1000 turns within budget; every Phase A gate `flake_repeats` times GREEN

## S19 packaging + portability A
Build: extras `[kernel]`; `container/probe.py` BSD/macOS via `ps -o comm=`; Windows untouched; wheel stays
`py3-none-any`; CI rows add rexlib. No publish.
Checks (`g19.sh`):
- [S19.1] two fresh venvs (with / without `kiko-kernel` wheel), one prompt against the mock: equal output
- [S19.2] `rexlib.backend_info()` names the right backend in both
- [S19.3] built rexlib wheel tag is `py3-none-any`

## S20 docs + hand-over
Build: `docs/READING-GUIDE.md` is kit -> write `docs/READING-GUIDE-LIB.md`; user-guide section "native kernel"
(kikolib + rexlib); `docs/COMPAT.md` final; `docs/SIZE.md`.
Checks (`g20.sh`):
- [S20.1] `bash lib-kit/tools/gate.sh S19 --all` GREEN (every earlier gate replayed)
- [S20.2] every doc link in the new docs resolves to a file
Review 8 (phase A release audit) after S20.
