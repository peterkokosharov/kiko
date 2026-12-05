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
| N3 | Time/size arithmetic saturating or checked; external numbers clamped where parsed (`src/limits.rs`) | Retry-After 1e300 wrapped the budget (ec75bd2) | `check_rules.py` N3 (bare `+`/`*` on Instant/elapsed/`*_ms`/`*_secs`/Duration in retry, client, transfer, limits, ffi/client); kit golden `tests/golden/retry_rules.json` section `retry_after` (1e300, -1, NaN, inf, year 9999) in `g02` S02.7 | S04 |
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
| N17 | Both implementations stay green; never change or delete a pre-existing test to fit the kernel; differences go to `docs/COMPAT.md` | silent behaviour change for users; an added `return` neutralises a test without removing a line (review 2026-12-05) | `check_rules.py` N17: in files that existed at the base commit (`KIT: rust-lib start`) below `gateway/tests/kiko` and `rust/tests` (not `gates/`, `golden/`, `lib/`) no line may be added or removed (renames count as delete): new tests go into new files. A pre-existing `conftest.py` may only gain imports and new top-level functions/fixtures (ast check: old statements unchanged and in order, no reused name, no `pytest_*` hook, no `autouse`); no `collect_ignore`, `pytest_collection_modifyitems`, `pytest_ignore_collect`, `pytest_pyfunc_call`, `pytest_runtest_*`, `load_tests`, skip/xfail, `addopts`. `gate.sh` section 2: base-gate pass counts per suite >= `tests/golden/baseline-counts.json` (kit; the reviewer raises it in `KIT:` commits); parity checks S08.1, S09.1, S10.1 | S01 |
| N18 | clippy `-D warnings`, `cargo fmt --check`, no new `#[allow]`, `#[expect]`, `#[ignore]`, `cfg_attr(.., ignore/allow)`, `cfg(any())`, `cfg(false)`, `cfg(not(test))`, skip, xfail, `importorskip`, `SkipTest`, `@skip`, `RUSTFLAGS`, `CARGO_PROFILE_*`, `CARGO_HOME`, `[patch]`, `[replace]`, `-A clippy`, `--cap-lints`, `--skip`, `-k not`, `--deselect`, `addopts`, `python_files`/`python_functions`/`python_classes`/`testpaths`, `load_tests`, `TestCase.run` assignments, `pytest_pyfunc_call`, `pytest_runtest_*` (case-insensitive); no skip/xfail/ignored marker and no zero-test run (`Ran 0 tests`, `no tests ran`, `collected 0`) in any test output | weakened gates | `container/convict-gate` (gate section 2); `check_rules.py` N18 (lines added since the base commit in code/config files, untracked files included, kit paths excluded; plus a scan of `src/` and `tests/py`); `gate.sh` (test output markers) | S01 |
| G1 | A gate script is exactly this grammar, nothing else: line 1 `#!/usr/bin/env bash`; `#` comment and blank lines anywhere; then `set -euo pipefail`, `cd "$(git rev-parse --show-toplevel)/rust"`, `source tests/lib/check.sh`, one or more `check SNN.k -- <command>` (NN = the file's step, each id once), `check_done` as the last line. A command is plain words (letters, digits, `_ . / = : , + @ % * -`: no quotes, `$`, `;`, `|`, `&`, `<`, `>`, brackets, backslash), not trivially true (`true`, `:`, `test`, `[`, `exit`, `echo`, `printf`, `env`, `sh`, ...; an interpreter needs a script file or `-m pytest`/`-m unittest`, never `-c`/`-e`); `check.sh` refuses the same at run time | "verified" claims for checks that never ran (2026-12); printf-forged OK lines (review 2026-12-05) | `check_rules.py` G1 (`tests/gates/g*.sh`); `gate.sh`: ids, kit ids, skips and the gate text frozen before any executor code runs, the text run from memory, one OK line per check line signed with a per-run nonce token, kit files hashed at the start and re-checked after every executor run and at the end | S01 |

Also checked from S04: RULES 12 file header on every `src/*.rs` and `python/**/*.py` (`check_rules.py` R12).

## Kit paths (never edit, never add files; `check_kit.py`, `lib-kit/KIT.sha256`)
Folders (everything below them): `lib-kit/` (incl. `reviews/`, the reviewer writes there), `tests/golden/`
(incl. `baseline-counts.json`), `tests/lib/`, `container/`, `service/`, `tools/`, and ALL of the repo's `.github/`
(your S12 CI matrix is `ci/kernel.yml`, which may not be named `kernel-gates`; the reviewer installs it). Also every
pre-existing test file below `tests/` and `../gateway/tests/kiko/` (frozen in the `KIT: rust-lib start` commit;
not `tests/gates/`, not `conftest.py`). Files: `docs/PLAN.md`,
`docs/PLAN-LIB.md`, `docs/RULES.md`, `docs/HOME-RUN.md`, `docs/READING-GUIDE.md`, `include/kiko_kernel.h`,
`tests/mock_upstream.py`, `tests/curl/lib.sh`, `tests/py/kktest.py`, `tests/py/test_s01_abi.py`, `LICENSE`,
`clippy.toml`, the `[lints*]` and every `[profile.*]` part of `Cargo.toml` (and no `build =`, `rustflags`,
`cargo-features`, `[target.*]`, `[patch.*]`, `[replace]` in it), `gateway/tests/kiko/test_kikolib_stdlib_only.py`.
Forbidden to exist unless the reviewer makes them: `build.rs`, `.cargo/` (in `rust/` and in the repo root),
`.clippy.toml`, `rustfmt.toml`, `.rustfmt.toml`, `rust-toolchain(.toml)`. At a step's ACCEPT the reviewer freezes
every file the step added under `tests/` and `gateway/tests/` (gate script, tests, support, `tests/data/` goldens)
with `check_kit.py --freeze` ("KIT:" commit): from then on they are kit files. Need a change in one of them? Write a
question file (HANDOFF.md section 3).

Commit kinds (checked per commit by `check_kit.py`, both modes): `SNN: tests` touches only `rust/tests/` and
`gateway/tests/`; `SNN: question N` only `rust/questions/`; `SNN: code` nothing under `rust/tests/` or
`gateway/tests/` (no test added, changed or deleted); `SNN: review fix` anything that is not kit.
