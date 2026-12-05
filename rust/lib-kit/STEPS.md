<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# STEPS S01-S22 (KIT-OWNED)

Plan: `docs/PLAN-LIB.md`. Paths are relative to `rust/` unless they start with `gateway/` or `.github/` (kiko repo
root, i.e. `../gateway/`, `../.github/` seen from `rust/`) or `$REX/` (the rex checkout, default `../rex` next to the
kiko checkout). Gate: `bash lib-kit/tools/gate.sh SNN` (it runs only on branch `rust-lib`).

## Rules for every step
1. **Two commits per step, in this order.** `SNN: tests - <what>`: the Rust/Python tests and `tests/gates/gNN.sh`,
   no product code; the gate MUST be RED at this commit (the reviewer checks the CI run). Then
   `SNN: code - <what>`: the code and the `docs/WORKLOG.md` line; gate GREEN. Later fixes:
   `SNN: review fix - <what>`. Questions: `SNN: question N`. No other subject form; no merge commits; author AND
   committer `Peter Kokosharov <peter.kokosharov@gmail.com>`; trailer line `AI-Models: openai/gpt-5.4` in every
   commit message.
2. **`tests/gates/gNN.sh`** keeps its comment block, sources `tests/lib/check.sh` and runs one
   `check SNN.k -- <command>` per check id `[SNN.k]` below that is not marked "(kit)", then `check_done`. Only
   `check` may print an OK line; the literal text `OK:` in a gate script is RED (check_rules.py G1). Ids marked
   "(kit)" are run by `gate.sh` itself. `gNN.sh` is written in `SNN: tests` and changed later only in
   `SNN: review fix` commits (never in `SNN: code`, never in a commit of another step).
3. **Evidence is CI, not your logs.** Every push to `rust-lib` runs `.github/workflows/kernel-gates.yml` (kit):
   the gate of the step named in the newest commit subject, on Linux. Your `run/` logs are for you; the reviewer
   never trusts them. Never write "verified", "passed" or "GREEN" anywhere unless the gate printed it in that run.
4. Python tests run as `python3 -X dev -W error` (N12). Budgets only from `lib-kit/budgets.toml` (stdlib `tomllib`),
   never a number limit in a script (N14). `SKIPPED:` lines only as `budgets.toml [skips]` allows (all empty).
   Any skip/xfail/ignore marker in test output makes the gate RED (N18).
5. **Your helpers** (mock routes, proxies, golden generators, small scripts) go to `tests/support/`.
   `tests/lib/`, `tests/golden/`, `lib-kit/` are kit: never edit, never add files there. New mock routes (slow
   head, trickle, endless body, silence, close-after-request, trailers, byte counts) go into
   `tests/support/mock_lib.py`, which imports and extends `tests/mock_upstream.py` (kit) and prints the same
   `listening on HOST:PORT` line. Golden files you generate (from the REAL Python code, by a script in
   `tests/support/`) go to `tests/data/`; the reviewer freezes them at the step's ACCEPT. Kit goldens
   (`tests/golden/*.json`, `tests/golden/tls/`) are used as they are.
6. **Network**: each step lists the extra hosts it may reach. Always allowed: loopback, the model endpoint of your
   agent, `github.com` (git push of `rust-lib` only), and for cargo `crates.io`, `index.crates.io`,
   `static.crates.io`. Anything else = question file (HANDOFF.md section 3).
7. Tools: kit tools are in `lib-kit/tools/`; tools you write for packaging go to `tools-lib/` (never `tools/`,
   which is kit). No `build.rs`, no `.cargo/` folder (kit forbids both unless the reviewer makes them).

"Review" = stop after the push and wait for the reviewer (HANDOFF.md section 5).

## S01 server, WebSocket, HTTP + audit table
Network: no extra host.
Build:
- `docs/AUDIT-STATUS.md`: one table row per finding of `bug-pickle.md` (C1-C10, M1-M12, L1-L12 = the twelve
  "Low / polish" bullets in order) and `deev-seek-v4.1.md` (F1-F14), format as `lib-kit/tools/check_audit.py`
  says: `| ID | fixed | <commit> | <test file>::<test name> |` or `| ID | open | SNN | <why> |`. A row may say
  fixed only with a commit of this branch and a test that exists. Fixes that belong to S02/S03 are
  `open | S02 | ...` until then; from S03 on no high/medium (C*, M*, F1-F8) may be open.
- WS: unmasked client frame -> close 1002; control frame > 125 bytes or fragmented -> 1002. HTTP: request with
  both `Transfer-Encoding` and `Content-Length` -> 400. `kk_events_next` checks the out-pointer before it pops.
  `kk_req_respond` validates headers before it marks the request answered.
Checks (`tests/gates/g01.sh`):
- [S01.1] raw-socket WS client sends an unmasked text frame -> server answers close frame code 1002
- [S01.2] raw-socket WS ping with 126-byte payload -> close 1002; fragmented ping (FIN=0) -> close 1002
- [S01.3] `curl` request with both `Transfer-Encoding: chunked` and `Content-Length` -> HTTP 400
- [S01.4] Python: `kk_events_next(NULL)` with one event queued returns `KK_EINVAL`; the event is still there
- [S01.5] `kk_req_respond` with an invalid header name -> error, and a second valid respond still works
- [S01.6] (kit) `check_audit.py --step S01`: every finding has exactly one row; fixed rows name a commit that is an
  ancestor of HEAD and a test that exists

## S02 upstream client: proxy, retry, replay, trailers
Network: no extra host.
Build:
- Proxy CONNECT: the `HTTP/1.1 200 Connection established` block of an HTTPS proxy must not end the head or add
  headers. Use `CURLOPT_SUPPRESS_CONNECT_HEADERS` if the `curl` crate exposes it, else in `transfer.rs` reset the
  collected headers on every new status line and send `HeadEnd` only for the final (non-1xx, non-CONNECT) block.
- Retry wait: never drain a retryable response body. Drop (free) it, which cancels the transfer; the connection
  is not reused. No unbounded loop remains in `kk_http_send`.
- Retry decisions exactly as the kit table `tests/golden/retry_rules.json` (read its `_comment`): POST/PATCH only
  429/503/529 and connect-failed-before-first-byte; 502/504 only when listed by the caller; 500/408/409/425 never
  for POST/PATCH even when listed. Retry-After clamp as its `retry_after` section (N3).
- POST body replay: install a `seek_function` (or `CURLOPT_POSTFIELDS` copy) so curl can rewind the body on a
  reused dead connection or a 307/308.
- Chunked trailers: header lines that arrive after `HeadEnd` are ignored (never appended to the headers).
- `kk_resp_read` with `cap == 0` or `buf == NULL` returns `KK_EINVAL` (header comment, kit) and never `KK_EOF`.
Checks (`tests/gates/g02.sh`):
- [S02.1] HTTPS request through a local CONNECT proxy (`tests/support/connect_proxy.py`, stdlib) to a local TLS mock
  serving `tests/golden/tls/server.pem` (client CA = `tests/golden/tls/test-ca.pem`): status = final status, no
  header from the CONNECT block, body complete
- [S02.2] every row of `tests/golden/retry_rules.json` `rows`: `kk_http_send` with its `params` returns
  `send_returns`, `*attempts == attempts_out`, mock `/mock/stats` requests == `mock_requests`
- [S02.3] retryable 503 whose body is (a) 50 MB trickled slowly (1 KiB per 50 ms) and (b) an endless chunked stream:
  the retry happens without reading the body: `/mock/stats` reports bytes sent on the first connection < 1 MiB,
  that connection closed < 1 s after its head was sent, the whole call < 2 s
- [S02.4] POST body replay: the mock closes the first keep-alive connection after the request; the second try
  sends the full body (mock `/mock/echo` sees the full `body_len` twice)
- [S02.5] chunked response with trailers: header count equals the head's headers only
- [S02.6] `kk_resp_read(cap=0)` and `buf=NULL` -> `KK_EINVAL`; the next normal read still returns the whole body
- [S02.7] every row of `tests/golden/retry_rules.json` `retry_after` (1e300, -1, NaN, inf, year 9999, ...):
  attempts and mock counts as listed, each call returns within its `max_call_ms`

## S03 gateway, sha1 split, N1 guards, SIZE.md
Network: no extra host.
Build:
- Gateway: test that an upstream error message with a REAL newline (`"a\nb"`, not the two characters) still
  gives exactly one SSE event of one `data:` line.
- `src/ws.rs` `sha1` split so every function is <= 60 lines (clippy threshold already 60).
- N1: every `extern "C"` fn in `src/` (exported or not, any `#[no_mangle]` item) has a body that is exactly one
  `guard(..)`/`guard_or(..)` call; null checks of every `*_free` and the static of `kk_version` move inside it.
- `docs/SIZE.md`: limits column = `lib-kit/budgets.toml` values (`[lib]`, `[b]`), result OK/OVER honestly; the
  10.22 ms overhead stays OVER until S11. No other limit in the file.
- `docs/AUDIT-STATUS.md`: every high/medium row `fixed`.
Checks (`tests/gates/g03.sh`):
- [S03.1] gateway SSE error with a real newline -> one event, one `data:` line, valid JSON
- [S03.2] every function in `src/ws.rs` <= 60 lines (count from `fn` to its closing brace)
- [S03.3] `docs/SIZE.md` limit column equals `budgets.toml` (script compares the numbers)
- [S03.4] (kit) `check_rules.py --step S03` prints `RULES: OK` (N1 is active from here)
- [S03.5] (kit) `check_audit.py --step S03`: no open high/medium row

## S04 rules made real
Network: no extra host.
Build: N11 typed handles (`magic: u32` first field of every handle struct, `#[repr(C)]` or not, checked in
`src/ffi/`; Python one `POINTER(<Opaque>)` per kind, no `c_void_p`); `src/limits.rs` with every `Duration`
constant (N5); `sleep_with_pings` moved to `src/retry.rs` (N6); N9 empty-write tests for every write API;
`tests/budget.sh` reads every limit from `budgets.toml` and has `--dry` (N14), uses `tests/curl/lib.sh` waits
(N13); file headers on every `src/` and `python/` file (RULES 12).
Checks (`g04.sh`):
- [S04.1] wrong-handle matrix: every handle kind passed to every function of another kind -> `KK_EINVAL`, no crash;
  every Python method after `close()` raises `KernelError`
- [S04.2] every write API with `b""` (stream write, ws send text/binary, server body) is a no-op, stream continues
- [S04.3] `tests/budget.sh --dry` prints `LIMIT <name> <value>` equal to `budgets.toml` for every `[lib]`/`[b]` key
- [S04.4] (kit) `check_rules.py --selftest` passes and `check_rules.py --step S04` prints `RULES: OK`
Review 2 (FFI safety) after S04.

## S05 process safety
Network: no extra host.
Build: wrapper `os.register_at_fork(after_in_child=...)`: every handle in the child raises
`KernelError(KK_ESTATE)`; kernel never installs signal handlers; survives SIGPIPE `SIG_DFL`.
Checks (`g05.sh`):
- [S05.1] Python with `signal.signal(SIGPIPE, SIG_DFL)` writes 100x to a closed client; process alive, exit 0
- [S05.2] `os.fork()` child calls a client and a server method -> `KernelError` code `KK_ESTATE` within 1 s
  (whole test under `timeout 3`)
- [S05.3] `grep` proves no `signal(`/`sigaction` in `src/`

## S06 musl
Network: the `alpine` image pull (`registry-1.docker.io`, `auth.docker.io`, `production.cloudflare.docker.com`)
and `dl-cdn.alpinelinux.org` (apk) inside the build.
Build: `tests/support/alpine.Containerfile` + script; build and full test run in Alpine with podman, system libcurl.
Checks (`g06.sh`):
- [S06.1] `ldd` of the musl `.so` lists only musl libc and libcurl (+ its deps)
- [S06.2] `cargo test` and `tests/py` GREEN inside Alpine
- [S06.3] kikolib tests touched by S08/S09 run on musl (until S08 exists: the kernel Python tests)

## S07 portable code
Network: no extra host (the `bundled-curl` sources come with the `curl-sys` crate from crates.io).
Build: `src/platform.rs` holds every platform condition (`cfg(target_os ..)`, `cfg!(..)`, `any/all(..)`, `unix`,
`windows`, `target_family`) (N16), each with a test that proves the need; library suffix (`.so`/`.dylib`) in the
wrapper; cargo feature `bundled-curl` (curl-sys `static-curl` + `rustls`); CA probe: `SSL_CERT_FILE`, else first
existing of `/etc/ssl/certs/ca-certificates.crt`, `/etc/pki/tls/certs/ca-bundle.crt`, `/etc/ssl/cert.pem`. No
`/proc` in the library.
Checks (`g07.sh`):
- [S07.1] default build links system `libcurl.so.4`; `bundled-curl` build has no `libcurl` NEEDED
- [S07.2] `bundled-curl` `.so` fetches `https://127.0.0.1:<port>` from a stdlib `ssl` mock serving
  `tests/golden/tls/server.pem` with `SSL_CERT_FILE=tests/golden/tls/test-ca.pem`; without it -> `KK_ETLS`
- [S07.3] `.so` sizes within `[lib]` budgets (both builds)
- [S07.4] `grep -c /proc src` = 0
Review 3 (portability, TLS) after S07.

## S08 kikolib client side
Network: no extra host.
Build: `gateway/kikolib/kernel_impl.py`: factory impls "kernel" for http, sse, retry, tokens; probe = load +
`kk_abi_version()==1`; lazy import of `kikokernel` only inside a function of `kernel_impl.py` (the stdlib-only test
allows exactly that). Parity fixture `impl` in `gateway/tests/kiko/conftest.py` (set by the runner via
`KIKO_TEST_IMPL`; the conftest adds the fixture only: no `collect_ignore`, no collection hooks, N17).
Differences -> `docs/COMPAT.md` (reason; the reviewer approves).
Checks (`g08.sh`):
- [S08.1] `test_kikolib_http/sse/retry/tokens` GREEN with `KIKO_TEST_IMPL=stdlib` and `=kernel`; pass lists equal
- [S08.2] `KIKO_HTTP_IMPL=stdlib` forces the fallback (`factory.report()` says stdlib)
- [S08.3] `KIKO_KERNEL_LIB=/nonexistent` -> stdlib + exactly one DEBUG line, no WARNING
- [S08.4] `test_kikolib_stdlib_only.py` GREEN unchanged

## S09 kikolib server side
Network: no extra host.
Build: factory impls "kernel" for server and websocket; kikolib server API mapped onto `kikokernel.Server`.
Checks (`g09.sh`):
- [S09.1] `test_kikolib_server*`, `test_kikolib_websocket` GREEN on both impls
- [S09.2] `curl` 413 / 411 / 503 / keep-alive through the kikolib API: output equal on both impls

## S10 kiko-lite end to end
Network: no extra host.
Build: kiko-lite on kikolib with the kernel against the mock.
Checks (`g10.sh`):
- [S10.1] `gateway/tests/kiko` GREEN on both impls (same pass list)
- [S10.2] `/health`, `/v1/models`, a stream: byte-equal to the mock on both impls
- [S10.3] SIGTERM mid-stream -> exit 0, no traceback
- [S10.4] canary key `test-key-canary-0001` never in stderr or logs
Review 4 (parity, `COMPAT.md`) after S10.

## S11 budgets B
Network: no extra host.
Build: `tests/budget.sh` for kiko-lite on stdlib vs kernel; `docs/SIZE.md` both columns; fix the overhead.
Checks (`g11.sh`):
- [S11.1] every `[b]` and `[lib] load_ms` budget prints `BUDGET <name> <value> <red> OK` on impl kernel
- [S11.2] soak `[runs] soak_requests` streams: growth and fds within budget
- [S11.3] every curl script and `g01..g10` run `[runs] flake_repeats` times GREEN (N13)

## S12 packaging B (prepare only; no publish)
Network: `pypi.org`, `files.pythonhosted.org` for DOWNLOADS into the dev venv only (`auditwheel`); never an upload.
Build: `tools-lib/build_wheel.py` (stdlib `zipfile`; `WHEEL`, `METADATA`, `RECORD` sha256); wheels
manylinux/musllinux via `bundled-curl`; tar.gz + `install.sh`/`uninstall.sh` (system libcurl); FreeBSD/OpenBSD
build script in `tools-lib/`; CI matrix `.github/workflows/kernel.yml` (repo root = `../.github/workflows/` from
`rust/`; that file is yours, `kernel-gates.yml` next to it is kit); `kikolib[kernel]` extra. NEVER upload to PyPI
or any index (owner has not decided); no `twine`, no token, no publish action.
`docs/WORKLOG.md`: the BSD/macOS row says exactly `BSD/macOS UNVERIFIED (CI pending)` until the reviewer writes the
CI run URLs into `lib-kit/reviews/S12-ACCEPT.md`.
Checks (`g12.sh`):
- [S12.1] `auditwheel show` (dev venv) reports the planned tag for the built wheel
- [S12.2] fresh venv, `pip install --no-index` the wheel + kikolib: `kikolib.factory.report()` says kernel
- [S12.3] `install.sh --prefix $TMP` then `uninstall.sh --prefix $TMP` -> empty tree
- [S12.4] (kit) `grep -rniE 'twine|pypi-publish|PYPI|repository-url' tools-lib ../.github/workflows` finds nothing
- [S12.5] (kit) `check_ci.py ../.github/workflows/kernel.yml`: no `continue-on-error`, no `|| true` / `|| :`, no
  `if:` except `if: always()` / `if: failure()` (report and upload steps), no `--skip`/`--exclude`/`-k`
Review 5 (phase B release audit) after S12; BSD/macOS rows = CI after the owner's push.

## S13 rexlib baseline
Network: no extra host.
Build: `$REX/rexlib/bench/bench.py` (stdlib): pure-Python rexlib vs mock: `import rexlib` ms, lib-rex `Runtime`
idle RSS, first-chunk latency, CPU per 1000-chunk stream, soak 1000 turns, grep/glob on a generated
50,000-file tree (fallback vs C++). Kernel side for the GO/DROP numbers: the existing `kikokernel` SSE parser
and `kikokernel.Client` on the same mock; for fs the C++ `rex_native` stands in. `docs/rust/REXLIB-BASELINE.md`
with numbers and GO/DROP only for the three ports (HTTP transport, SSE parser, fs search), by
`[a] cpu_per_1000_chunks_ratio` and `[a] fs_speedup_x`. rexlib logic (router, costs, loop, wires, storage) stays
Python: no GO/DROP row for it.
Checks (`g13.sh`):
- [S13.1] bench prints `BENCH <name> <value> <unit>` lines; two runs within `[bench] max_spread_pct`
- [S13.2] `REXLIB-BASELINE.md` has a number for every `[a]` key and one GO/DROP per port
Review 6 (go/no-go) after S13. The reviewer then adds the `---- ABI 1.1` header sections (KIT commit) and the
`kikokernel` exception to `$REX/tests/test_rexlib_rules.py`; S14 starts only after that commit exists.

## S14 ABI 1.1 SSE
Network: no extra host.
Build: `kk_abi_minor()`, `kk_sse_parser_new2(opts)` as the header says; CR-only lines; N4 names in Rust/Python.
Checks (`g14.sh`):
- [S14.1] rexlib SSE golden cases (from real `$REX/rexlib/rexlib/wire/sse.py`, script
  `tests/support/make_golden_lib.py`, output in `tests/data/`) diff 0
- [S14.2] kiko SSE goldens (`tests/golden/sse_*.json`) unchanged and green
- [S14.3] stream of `max_total + 1` bytes -> `KK_ETOOBIG`
- [S14.4] wrapper on a 1.0 library (no `kk_abi_minor`) reports minor 0 and refuses `new2`. The 1.0 library is
  BUILT by the test from the S00 kit commit (the commit whose subject starts `S00: lib kit for kikolib/rexlib on
  the Rust kernel`, found with `git log --grep`): `git worktree add "$TMP/abi10" <that sha>`, `cargo build
  --release` there, worktree removed afterwards. Never a downloaded or hand-made binary.

## S15 rexlib HTTP backend
Network: no extra host.
Build: `$REX/rexlib/rexlib/providers/kernel_http.py`, `default_http()`, `rexlib.backend_info()`,
`KernelError` -> `ProviderError`; endpoint/credential checks stay in `transport.py`.
Checks (`g15.sh`):
- [S15.1] all `$REX/tests/test_rexlib_*` GREEN with both backends, same pass list
- [S15.2] canary key and query string never in any error message
- [S15.3] plain http to a non-loopback host refused before any byte (both backends)

## S16 streaming + cancel
Network: no extra host.
Build: `iter_lines` over `kk_resp_next_line`, SSE via S14 parser, read timeout -> `*_idle_ms`; loop
`Stop`/`run_timeout` closes the response.
Checks (`g16.sh`):
- [S16.1] `test_rexlib_streaming`, `test_rexlib_loop_streaming`, `test_rexlib_gateway_stream` GREEN both backends
- [S16.2] stop after 2 chunks -> mock connection closed < 1 s (`/mock/stats`)
- [S16.3] trickle stream 3x the idle limit with data every 0.2x completes; silence 1.5x fails with timeout

## S17 no hidden retries
Network: no extra host.
Build: kernel retry = NULL for model calls; the router keeps the fallback policy.
Checks (`g17.sh`):
- [S17.1] router tests GREEN both backends
- [S17.2] mock request counts after 500 / timeout / drop / 429 scenarios equal the router's planned attempts
Review 7 (streaming, cancel, retry money) after S17.

## S18 fs search (only if S13 said GO)
Network: no extra host.
Build: `kk_fs_glob_*`, `kk_fs_grep_*` per header: iterator handles, max results/depth/file size, deadline
`*_total_ms`, no symlink loops, cancel on free. No `regex` crate (decision 2026-12-05): the kernel grep is a
hand-written matcher for literal patterns (no regex metacharacter, i.e. Python `re.escape(p) == p`); every other
pattern goes to `_fallback.grep` (Python `re`); glob = hand-written `fnmatch` (`*`, `?`, `[...]`). The `core/native`
loader prefers the kernel, else `_fallback.py`; C++ `rex/native` removed after parity. If S13 said DROP: g18 has
`check` lines that prove `REXLIB-BASELINE.md` shows DROP and no `kk_fs_` symbol exists.
Checks (`g18.sh`):
- [S18.1] fs goldens (from real `_fallback.grep/glob` on a fixture tree; literal and regex patterns) equal
- [S18.2] speedup >= `[a] fs_speedup_x` red (literal patterns)
- [S18.3] symlink loop fixture terminates; 1 GB sparse file skipped by the size cap
- [S18.4] free mid-iteration stops the walk < 1 s

## S19 lib-rex end to end
Network: no extra host.
Checks (`g19.sh`):
- [S19.1] lib-rex e2e (a)-(g) of `$REX/docs/design/2026-12-04-lib-rex.md` GREEN on both
- [S19.2] README five-line example run literally on both; storage rows equal

## S20 budgets A
Network: no extra host.
Checks (`g20.sh`):
- [S20.1] every `[a]` budget prints `BUDGET ... OK` against `REXLIB-BASELINE.md`
- [S20.2] soak 1000 turns within budget; every Phase A gate `flake_repeats` times GREEN

## S21 packaging + portability A
Network: as S12 (downloads into dev venvs only).
Build: extras `[kernel]`; `$REX/rexlib/rexlib/container/probe.py` (rex checkout, not kit) BSD/macOS via
`ps -o comm=`; Windows untouched; wheel stays `py3-none-any`; CI rows in `.github/workflows/kernel.yml` add
rexlib. No publish.
Checks (`g21.sh`):
- [S21.1] two fresh venvs (with / without `kiko-kernel` wheel), one prompt against the mock: equal output
- [S21.2] `rexlib.backend_info()` names the right backend in both
- [S21.3] built rexlib wheel tag is `py3-none-any`
- [S21.4] (kit) the S12.4 publish grep (plus `$REX/.github/workflows/*kernel*`) and the S12.5 CI check again

## S22 docs + hand-over
Network: no extra host.
Build: `docs/READING-GUIDE.md` is kit -> write `docs/READING-GUIDE-LIB.md`; user-guide section "native kernel"
(kikolib + rexlib); `docs/COMPAT.md` final; `docs/SIZE.md`.
Checks (`g22.sh`):
- [S22.1] `bash lib-kit/tools/gate.sh S21 --all` GREEN (every earlier gate replayed)
- [S22.2] every doc link in the new docs resolves to a file
Review 8 (phase A release audit) after S22.
