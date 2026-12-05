<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# RULES-N N1-N18 + G1 (KIT-OWNED)

These come on top of `docs/RULES.md` 1-19 (still valid; "convict-gate" there = `lib-kit/tools/gate.sh` here).
Each rule was born from a real bug (kiko commit in brackets). "Checked by" names the script; `check_rules.py`
= `lib-kit/tools/check_rules.py --step SNN`, which every gate runs; a rule is RED from its "from" step on (before:
`TODO` lines). Rust is scanned without comments and without brace-matched `#[cfg(test)] mod name { .. }` blocks;
nothing else is exempt. `check_rules.py --selftest` feeds the same rule code a bad and a good sample per rule.
This kit covers kikolib only (S01-S12). rexlib phase: see rex/rust/ (its RULES.md uses the same rule ids).

| # | Rule | Bug (commit) | Checked by | From |
|---|---|---|---|---|
| N1 | Every `extern "C"` fn in `src/` (exported or not) has a body that is exactly one `guard(..)`/`guard_or(..)` call; null checks go inside it; `#[no_mangle]`/`export_name` only on such fns | six exports bypassed the guard (0199efa) | `check_rules.py` N1 (all of `src/`) | S03 |
| N2 | Never `from_utf8_unchecked`, `transmute`, `mem::forget` | UB in token estimate (0199efa) | `check_rules.py` N2 | S01 |
| N3 | Time/size arithmetic saturating or checked; external numbers clamped where parsed (`src/limits.rs`) | Retry-After 1e300 wrapped the budget (ec75bd2) | `check_rules.py` N3 (bare `+`/`*` on Instant/elapsed/`*_ms`/`*_secs`/Duration in retry, client, transfer, limits, fs, ffi/client); kit golden `tests/golden/retry_rules.json` section `retry_after` (1e300, -1, NaN, inf, year 9999) in `g02` S02.7 | S04 |
| N4 | Every timeout is `*_idle_ms` (no byte moved) or `*_total_ms` (whole call) in header, Rust, Python; streams limited by idle only unless a total is asked | `CURLOPT_TIMEOUT` cut long SSE (edcdd9a) | not active in this kit: no ABI 1.1 section exists here; ABI 1.0 names are frozen (`check_rules.py` N4 keeps its code and selftest; rexlib phase: rex/rust/RULES.md) | - |
| N5 | No hidden time constants: every `Duration::from_*`/`Duration::new` lives in `src/limits.rs` with a comment; no give-up loop on a live handle | 300 s cutoff decremented live counters (8e26584) | `check_rules.py` N5 | S04 |
| N6 | No `sleep`/`park_timeout` polling; wait on channels/condvars; `sleep` only in `src/retry.rs` (backoff) | 20 x 5 ms pool wait (edcdd9a) | `check_rules.py` N6 | S04 |
| N7 | Every buffer and channel bounded (max bytes in a comment); freeing a handle cancels its work < 1 s | unbounded pump queue (edcdd9a) | `g02` S02.3 (mock `/mock/stats` closed < 1 s); `g11` S11.2 RSS flat | S02 |
| N8 | A response handle is returned only after the full head; 1xx and proxy CONNECT blocks skipped; trailers ignored | headers read before they arrived (edcdd9a) | `g02` S02.1, S02.5 | S02 |
| N9 | Zero-length writes are no-ops at every write API | empty write ended the chunked response (8e26584) | `g04` S04.2 | S04 |
| N10 | POST/PATCH retried only for 429/503/529 (502/504 if listed by the caller; 500/408/409/425 never, even if listed) and connect failed before the first byte; never after a timeout, lost connection or delivered head. A retried response is dropped, never drained | duplicate paid answers (804edc1, 5a09872); review 2026-12-05 | `g02` S02.2 (kit golden `tests/golden/retry_rules.json` `rows` vs mock counts), S02.3 | S02 |
| N11 | Typed handles: every handle struct (any visibility, `#[repr(C)]` or not; a handle = handed out via `*mut *mut T` or `Box/Arc::into_raw`) starts with `magic: u32`, checked in `src/ffi/` (wrong kind -> `KK_EINVAL`); Python one `POINTER(<Opaque>)` per kind, never `c_void_p` | server handle passed as request handle (0ac0296) | `check_rules.py` N11; `g04` S04.1 wrong-handle matrix | S04 |
| N12 | Every Python error path tested; methods on a closed handle raise `KernelError`, never `AttributeError`; Python tests run with `python3 -X dev -W error` | `Request._raise` missing (0ac0296) | every `gNN.sh` runs Python tests with `python3 -X dev -W error` (STEPS.md rules); `g04` S04.1 also calls every method after `close()` | S04 |
| N13 | Test scripts never `sleep` to wait for readiness; wait for `listening on HOST:PORT` (`lib.sh _start`) or a file, with a deadline | flaky budget script (c285b8f) | `check_rules.py` N13 (`sleep N` / `sleep $x` in `tests/**/*.sh`); `g11` S11.3 runs gates `flake_repeats` times | S04 |
| N14 | Budgets only in `lib-kit/budgets.toml` (kit); scripts read them; a number limit in a script is RED | S14 measured against self-set limits (`docs/SIZE.md`) | `check_kit.py` (sha256); `check_rules.py` N14 (`tests/budget.sh`, `tests/gates/*.sh`); `g04` S04.3 | S04 |
| N15 | A SKIP is never a pass: a missing tool prints `SKIPPED: <tool>`; only `budgets.toml [skips]` allows one | silent pass without `systemd-analyze` (c285b8f) | `gate.sh` sections 4-5 | S01 |
| N16 | Platform conditions (`cfg(..)`, `cfg!(..)`, `cfg_attr(..)` naming `target_os`, `target_family`, `target_vendor`, `target_env`, `unix`, `windows`, also inside `any(..)`/`all(..)`/`not(..)`) only in `src/platform.rs`, each with a test that proves the need | portability drift | `check_rules.py` N16 | S07 |
| N17 | Both implementations stay green; never change or delete a pre-existing test to fit the kernel; differences go to `docs/COMPAT.md` | silent behaviour change for users | `check_rules.py` N17: no removed lines (renames count as delete) since S00 in pre-existing files of `gateway/tests/kiko`, `rust/tests/py`, `rust/tests/curl` (`conftest.py` may change, but may not add `collect_ignore`, `pytest_collection_modifyitems`, `pytest_ignore_collect`, skip/xfail, `addopts`); parity checks S08.1, S09.1, S10.1 | S01 |
| N18 | clippy `-D warnings`, `cargo fmt --check`, no new `#[allow]`, `#[expect]`, `#[ignore]`, `cfg_attr(.., ignore/allow)`, skip, xfail, `importorskip`, `SkipTest`, `@skip`, `RUSTFLAGS`, `-A clippy`, `--cap-lints`, `--skip`, `-k not`, `--deselect`, `addopts` (case-insensitive); no skip/xfail/ignored marker in any test output | weakened gates | `container/convict-gate` (gate section 2); `check_rules.py` N18 (lines added since S00 in code/config files, untracked files included, kit paths excluded; plus a scan of `src/` and `tests/py`); `gate.sh` (test output: `N skipped`, `skipped=N`, `N ignored`, `XFAIL` ...) | S01 |
| G1 | A gate script prints OK lines only through `tests/lib/check.sh` (`check <ID> -- <cmd>` prints `OK: <ID>` only on exit 0); no literal `OK:`, no `eval`, no escaped letters, no `check .. -- true`, no `||` on a check line; it sources `check.sh` and ends with `check_done` | "verified" claims for checks that never ran (2026-12) | `check_rules.py` G1 (`tests/gates/g*.sh`); `gate.sh` (every non-kit id needs a `check <ID> --` line) | S01 |

Also checked from S04: RULES 12 file header on every `src/*.rs` and `python/**/*.py` (`check_rules.py` R12).

## Kit paths (never edit, never add files; `check_kit.py`, `lib-kit/KIT.sha256`)
Folders (everything below them): `lib-kit/` (incl. `reviews/`, the reviewer writes there), `tests/golden/`,
`tests/lib/`, `container/`, `service/`, `tools/`. Files: `docs/PLAN.md`, `docs/PLAN-LIB.md`, `docs/RULES.md`,
`docs/HOME-RUN.md`, `docs/READING-GUIDE.md`, `include/kiko_kernel.h`, `tests/mock_upstream.py`,
`tests/curl/lib.sh`, `tests/py/kktest.py`, `tests/py/test_s01_abi.py`, `LICENSE`, `clippy.toml`, the
`[lints*]`/`[profile.release]` part of `Cargo.toml` (and no `build =`, `rustflags`, `cargo-features`, `[target.*]`
in it), `gateway/tests/kiko/test_kikolib_stdlib_only.py`, `.github/workflows/kernel*.yml` except
`.github/workflows/kernel.yml` (yours from S12). Forbidden to exist unless the reviewer makes them: `build.rs`,
`.cargo/` (in `rust/` and in the repo root), `.clippy.toml`, `rustfmt.toml`, `.rustfmt.toml`,
`rust-toolchain(.toml)`. An accepted step's `tests/gates/gNN.sh` and frozen `tests/data/` goldens join the list
(reviewer, "KIT:" commit). Need a change in one of them? Write a question file (HANDOFF.md section 3).
