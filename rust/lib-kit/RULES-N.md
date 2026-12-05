<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# RULES-N N1-N18 (KIT-OWNED)

These come on top of `docs/RULES.md` 1-19 (still valid; "convict-gate" there = `lib-kit/tools/gate.sh` here).
Each rule was born from a real bug (kiko commit in brackets). "Checked by" names the script; `check_rules.py`
= `lib-kit/tools/check_rules.py --step SNN`, which every gate runs; a rule is RED from its "from" step on.

| # | Rule | Bug (commit) | Checked by | From |
|---|---|---|---|---|
| N1 | Every `extern "C"` body is exactly one `guard(..)`/`guard_or(..)` call; null checks go inside it | six exports bypassed the guard (0199efa) | `check_rules.py` N1 (body must start with guard) | S01 |
| N2 | Never `from_utf8_unchecked`, `transmute`, `mem::forget` | UB in token estimate (0199efa) | `check_rules.py` N2 | S01 |
| N3 | Time/size arithmetic saturating or checked; external numbers clamped where parsed (`src/limits.rs`) | Retry-After 1e300 wrapped the budget (ec75bd2) | `check_rules.py` N3 (bare `+`/`*` on Instant/elapsed/`*_ms`/Duration in retry, client, transfer, fs); golden cases 1e300, -1, NaN, year 9999 in `g01` S01.7 table | S02 |
| N4 | Every timeout is `*_idle_ms` (no byte moved) or `*_total_ms` (whole call) in header, Rust, Python; streams limited by idle only unless a total is asked | `CURLOPT_TIMEOUT` cut long SSE (edcdd9a) | `check_rules.py` N4 (header field names); `g14` S14.3 (3x idle trickle passes, 1.5x silence fails) | S12 |
| N5 | No hidden time constants: every `Duration::from_*` lives in `src/limits.rs` with a comment; no give-up loop on a live handle | 300 s cutoff decremented live counters (8e26584) | `check_rules.py` N5 | S02 |
| N6 | No `sleep` polling; wait on channels/condvars; `sleep` only in `src/retry.rs` (backoff) | 20 x 5 ms pool wait (edcdd9a) | `check_rules.py` N6 | S02 |
| N7 | Every buffer and channel bounded (max bytes in a comment); freeing a handle cancels its work < 1 s | unbounded pump queue (edcdd9a) | `g01` S01.8, `g14` S14.2, `g16` S16.4 (mock `/mock/stats` closed < 1 s); `g09` S09.2 RSS flat | S01 |
| N8 | A response handle is returned only after the full head; 1xx and proxy CONNECT blocks skipped; trailers ignored | headers read before they arrived (edcdd9a) | `g01` S01.6, S01.10 | S01 |
| N9 | Zero-length writes are no-ops at every write API | empty write ended the chunked response (8e26584) | `g02` S02.2 | S02 |
| N10 | POST/PATCH retried only for 429/503/529 (502/504 if listed by the caller) and connect failed before the first byte; never after a timeout, lost connection or delivered head. A retried response is dropped, never drained | duplicate paid answers (804edc1, 5a09872); review 2026-12-05 | `g01` S01.7 (`tests/data/retry_rules.json` vs mock counts), S01.8 | S01 |
| N11 | Typed handles: each handle struct starts with `magic: u32`, checked in `src/ffi/` (wrong kind -> `KK_EINVAL`); Python one `POINTER(<Opaque>)` per kind, never `c_void_p` | server handle passed as request handle (0ac0296) | `check_rules.py` N11; `g02` S02.1 wrong-handle matrix | S02 |
| N12 | Every Python error path tested; methods on a closed handle raise `KernelError`, never `AttributeError`; Python tests run with `python3 -X dev -W error` | `Request._raise` missing (0ac0296) | every `gNN.sh` runs Python tests with `python3 -X dev -W error` (STEPS.md preamble); `g02` S02.1 also calls every method after `close()` | S02 |
| N13 | Test scripts never `sleep` to wait for readiness; wait for `listening on HOST:PORT` (`lib.sh _start`) or a file, with a deadline | flaky budget script (c285b8f) | `check_rules.py` N13; `g09` S09.3 / `g18` S18.2 run gates `flake_repeats` times | S02 |
| N14 | Budgets only in `lib-kit/budgets.toml` (kit); scripts read them; a number limit in a script is RED | S14 measured against self-set limits (`docs/SIZE.md`) | `check_kit.py` (sha256); `check_rules.py` N14; `g02` S02.3 | S02 |
| N15 | A SKIP is never a pass: a missing tool prints `SKIPPED: <tool>`; only `budgets.toml [skips]` allows one | silent pass without `systemd-analyze` (c285b8f) | `gate.sh` section 4 | S01 |
| N16 | `cfg(target_os)` only in `src/platform.rs`, each with a test that proves the need | portability drift | `check_rules.py` N16 | S05 |
| N17 | Both implementations stay green; never change a pre-existing Python test to fit the kernel; differences go to `docs/COMPAT.md` | silent behaviour change for users | `check_rules.py` N17 (no removed lines in pre-existing `gateway/tests/kiko` files since S00, `conftest.py` excepted); parity checks S06.1, S07.1, S08.1, S13.1 | S06 |
| N18 | clippy `-D warnings`, `cargo fmt --check`, no new `#[allow]`, `#[ignore]`, skip, xfail | weakened gates | `container/convict-gate` (gate section 2); `check_rules.py` N18 (added lines since S00) | S01 |

Also checked from S02: RULES 12 file header on every `src/*.rs` and `python/**/*.py` (`check_rules.py` R12).

Kit-owned files (never edit; `lib-kit/KIT.sha256`, `check_kit.py`): everything in `lib-kit/` except
`lib-kit/reviews/` (Opus writes there), `docs/PLAN.md`, `docs/PLAN-LIB.md`, `docs/RULES.md`, `docs/HOME-RUN.md`,
`docs/READING-GUIDE.md`, `include/kiko_kernel.h`, `container/`, `service/`, `tools/`, `tests/golden/`,
`tests/mock_upstream.py`, `tests/curl/lib.sh`, `tests/py/kktest.py`, `tests/py/test_s01_abi.py`, `LICENSE`,
`clippy.toml`, the `[lints*]`/`[profile.release]` part of `Cargo.toml`, and
`gateway/tests/kiko/test_kikolib_stdlib_only.py`. An accepted step's `tests/gates/gNN.sh` joins the list (Opus,
"KIT:" commit). Need a change in one of them? Write a question file (HANDOFF.md section 3).
