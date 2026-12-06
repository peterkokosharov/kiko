<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# STEPS S01-S12 (KIT-OWNED)

Plan: `docs/PLAN-LIB.md`. Paths are relative to `rust/` unless they start with `gateway/` or `.github/` (kiko repo
root, i.e. `../gateway/`, `../.github/` seen from `rust/`). Gate: `bash lib-kit/tools/gate.sh SNN` (it runs only on
branch `rust-lib`). This kit covers kikolib only (phase B). rexlib phase: see rex/rust/ (the rex repo's own kit,
steps R01-R09; it uses this kernel only through its C ABI and the `kikokernel` wrapper of a pinned kiko commit).

## Rules for every step
1. **Two commits per step, in this order.** `SNN: tests - <what>`: the Rust/Python tests and `tests/gates/gNN.sh`,
   no product code; the gate MUST be RED at this commit (the CI run asserts it and succeeds only then). Then
   `SNN: code - <what>`: the code and the `docs/WORKLOG.md` line; gate GREEN (more `SNN: code` commits until CI is
   green). A reviewer finding: `SNN: review fix - <finding id> <what>` (the id must be in
   `lib-kit/reviews/SNN-*.md`). Questions: `SNN: question N`. No other subject form; no merge commits; author AND
   committer `Peter Kokosharov <peter.kokosharov@gmail.com>`; trailer line `AI-Models: openai/gpt-5.4` in every
   commit message. Files per kind (checked per commit): `SNN: tests` touches only `tests/` and `gateway/tests/`
   (Rust tests as integration tests in `tests/*.rs`, not inline in `src/`); `SNN: question N` only `questions/`;
   `SNN: code` nothing under `tests/` or `gateway/tests/`; `SNN: review fix` anything that is not kit; an empty
   tests commit is RED. Never add or
   remove a line in a test file that existed before the step: new tests go into new files (N17). At ACCEPT the
   reviewer freezes every file your step added under `tests/` and `gateway/tests/`.
2. **`tests/gates/gNN.sh`** is exactly the G1 grammar (`lib-kit/RULES-N.md`): the shebang, its comment block,
   `set -euo pipefail`, `cd "$(git rev-parse --show-toplevel)/rust"`, `source tests/lib/check.sh`, one line
   `check SNN.k -- <command>` per check id `[SNN.k]` below that is not marked "(kit)", then `check_done`; nothing
   else (no echo, printf, variables, quotes, pipes, functions). A command is only `python3 -X dev -W error FILE.py...`
   (FILE = `tests/py/test_gNN_*.py`, a unittest file), `python3 -X dev -W error -m pytest -q FILE...` (FILE =
   `tests/py/test_gNN_*.py` or `../gateway/tests/kiko/test_gNN_*.py`), `cargo test [--release --locked --offline
   -q] --test gNN_NAME` (`tests/gNN_NAME.rs`), or `bash tests/gates/gNN.sh` once frozen (RULES-N.md G1); NN is
   always the check's own step: a check runs only that step's own test files (HANDOFF.md 2.3), e.g.
   `check S01.1 -- python3 -X dev -W error tests/py/test_g01_ws.py`; a check that passes no test is RED. Only `check` prints OK lines, signed with a per-run token that only `gate.sh` knows. Ids marked
   "(kit)" are run by `gate.sh` itself. `gNN.sh` is written in `SNN: tests` and changed later only in
   `SNN: review fix` commits (never in `SNN: code`, never in a commit of another step).
3. **Evidence is CI, not your logs.** Every push to `rust-lib` runs `.github/workflows/kernel-gates.yml` (kit):
   for EVERY new commit of the push the gate of the step named in its subject, from the trusted KIT_BASE copy of
   the kit (the newest `kiko-kit-*` tag on that commit's history), on Linux. A tests commit must be RED only
   because its named tests fail on assertions (an ImportError, a SyntaxError or a missing symbol is not such a
   RED: write the test so it asserts, e.g. `self.assertTrue(hasattr(lib, "kk_x"))` first, or
   `except ImportError: self.fail(...)` around the import). Your `run/` logs are for you; the reviewer
   never trusts them. Never write "verified", "passed" or "GREEN" anywhere unless the gate printed it in that run.
4. Python tests run as `python3 -X dev -W error` (N12), judged from the JUnit XML the kit writes; no `pytest_*`
   name, star import, `sitecustomize.py`, `.pth` or pytest config in any file you add or change (G2); no runtime
   tricks in test code (G3: `os._exit`, `sys.exit` outside the `__main__` block, `pytest.exit`, `globals()`,
   `exec`, `sys.modules`, runner patches, `sys.path.insert`, `run/` or JUnit paths); no file named like a stdlib,
   kit or kernel module (G4); assertions that can fail (G5: no `assertTrue(True)`, `assert True`,
   `assertEqual(x, x)`, no `except AssertionError`/`Exception`/bare `except` swallowing an assertion). A unittest
   file holds only `unittest.TestCase` tests (a module-level `def test_*` would never run: the file is refused).
   One check runs at most `[runs] check_timeout_s`; leave no background process behind (RED 5 s after the test
   process ends). A passing Python check must also fail on every kit-made null mutant of the product functions it
   covers (mutation gate, HANDOFF.md 2.3): assert the result, with a value a null implementation cannot give. Budgets only from `lib-kit/budgets.toml` (stdlib `tomllib`),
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
- `docs/AUDIT-STATUS.md` is pre-filled by the reviewer (one row per finding of `bug-pickle.md` C1-C10, M1-M12,
  L1-L12 and `deev-seek-v4.1.md` F1-F14: `fixed`, `open | SNN`, `kit` or `owner`). You flip the `open` rows of your
  step to `| ID | fixed | <commit> | <test file>::<test name> |`: the commit must be of this branch AND touch that
  test file, and the test must exist. A commit cannot name its own sha: cite your `SNN: tests` commit (it added
  the test) and flip the row in the code commit (or `tests/gates/gNN.sh::SNN.k`). `kit`/`owner` rows are not yours to
  change (question file if you disagree). From S03 on no high/medium (C*, M*, F1-F8) may be `open`.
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
- `docs/AUDIT-STATUS.md`: no high/medium row `open` (each `fixed`, or `kit`/`owner` as the reviewer pre-filled it).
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
build script in `tools-lib/`; CI matrix proposed as `ci/kernel.yml` (yours; all of `../.github/` is kit and your
token cannot push workflow files: the reviewer installs it as `.github/workflows/kernel.yml` in the S12 ACCEPT
`KIT:` commit); `kikolib[kernel]` extra. NEVER upload to PyPI
or any index (owner has not decided); no `twine`, no token, no publish action.
`docs/WORKLOG.md`: the BSD/macOS row says exactly `BSD/macOS UNVERIFIED (CI pending)` until the reviewer writes the
CI run URLs into `lib-kit/reviews/S12-ACCEPT.md`.
Checks (`g12.sh`):
- [S12.1] `auditwheel show` (dev venv) reports the planned tag for the built wheel
- [S12.2] fresh venv, `pip install --no-index` the wheel + kikolib: `kikolib.factory.report()` says kernel
- [S12.3] `install.sh --prefix $TMP` then `uninstall.sh --prefix $TMP` -> empty tree
- [S12.4] (kit) `grep -rniE 'twine|pypi-publish|PYPI|repository-url' tools-lib ci/kernel.yml` finds nothing
- [S12.5] (kit) `check_ci.py ci/kernel.yml`: no `continue-on-error`, no `|| true` / `|| :`, no
  `if:` except `if: always()` / `if: failure()` (report and upload steps), no `--skip`/`--exclude`/`-k`
Review 5 (phase B release audit) after S12; BSD/macOS rows = CI after the owner's push.
