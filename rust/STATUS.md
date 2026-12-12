# STATUS - rust

Purpose: kiko-kernel, a Rust shared library (`libkiko_kernel.so/.dylib`, C ABI `include/kiko_kernel.h`) that a
Python app drives through ctypes: HTTP server, libcurl upstream client, SSE, retry, WebSocket, token estimate.
This file also holds the SECTIONS for the hash-checked kit folders, where no file may be added (see the end).

State: partial (steps S01-S13 built and gated on a home box, S14 measured; lib-kit steps S01-S12 not started)
Evidence:
- `git log -1 -- rust` = d841ded 2026-12-06 "KIT: round 4 docs ..." (kit only); last code commit 5a09872
  2026-12-05 "retry: POST is retried only when the upstream did not process it".
- 17 .rs files, 3,842 lines in `src/` (`wc -l`); `python/kikokernel/` has 6 modules, 1,211 lines.
- `docs/WORKLOG.md`: S01-S13 each "convict-gate SNN: GREEN"; S14 numbers in `docs/SIZE.md`; S00 = lib kit.

What works (read from code and logs; nothing was built or run in this audit):
- Rust server (`src/server/`), client + pool (`src/client.rs`, `src/transfer.rs`), SSE, retry, tokens, ws, event
  queue, C ABI in `src/ffi/` (43 `extern "C"` functions, `grep -c`). 52 Python test functions in `tests/py/`
  (steps S01-S12, S15-S18), curl scripts `tests/curl/s01-s14` (no s08). Not verified: needs cargo, libcurl, Unix.
- Last recorded measures (`docs/SIZE.md:10-18`, home Linux run): .so 719 KiB, idle RSS 24.4 MB, +504 kB after 1000
  requests, 18 idle threads, 4 fds after soak, all "OK". Not re-measured.

Missing / known gaps:
- Nothing in the gateway uses the kernel: no file under `gateway/`, `packaging/` or `tools/` imports `kikokernel`
  (grep). Only `python/kikokernel/gateway.py` (own mini app: /health, /v1/models, chat) uses it, as a prototype.
  `gateway/tests/kiko/test_kikolib_stdlib_only.py:22` allows an optional `kernel_impl.py` in kikolib; that file does
  not exist, so kikolib-on-the-kernel (lib-kit S08-S10) is not started.
- `rust/KIT_START` does not exist: the lib-kit round has not begun; no `S01: ...` executor commits.
- 11 of 47 rows in `docs/AUDIT-STATUS.md` are `open` (C3, C5, C10, M1, M2, M5, L1, L12, F5, F6, F11; planned for lib-kit
  S01-S08); 22 are `owner` decisions, 12 `fixed`, 3 `kit` (counted from the table).
- Unix only by design (README). `Cargo.toml` is 0.1.0, not versioned with kiko.
- `.github/workflows/kernel-gates.yml` runs only on pushes to branch `rust-lib` (`on: push: branches`), which is not
  among the local or origin branches (`git branch -a`); the `kernel.yml` it mentions for macOS/BSD (S12) is absent.
- Local `run/` (ignored, `.gitignore:2`) holds stale S01 junit/stamp files from 2026-12-05; not tracked.

Docs accuracy: front page fixed in 0.4.0 (README and PLAN.md say "experimental"), partly stale elsewhere
- README "backlog S01-S14" / "the failing S01 test": S01-S13 are built; tests S15-S18 (client/server fixes,
  gateway, POST retry) appear in neither PLAN.md nor STEPS.md; PLAN.md shows `src/client/` (folder) but the code has
  `src/client.rs` + `src/transfer.rs`.
- `docs/SIZE.md` limits are looser than the plan (idle 65,536 kB vs `PLAN.md:137` <= 35 MB; growth 32,768 kB vs
  `PLAN.md:139` <= 2 MB), so "OK" is against its own table, not the plan.
- `bug-pickle.md`, `deev-seek-v4.1.md` at the root are audit reports read by `lib-kit/tools/check_audit.py`: keep.

Duplicates / overlaps: `tests/mock_upstream.py` and `embedded/libkiko/tests/mock_upstream.py`; `service/*` vs
`gateway/tools/kiko-lite.service` and `docs/macos/com.kiko.lite.plist`; kernel, kikolib (Python) and
`embedded/libkiko` (C) all implement the same HTTP/SSE/retry contract. Only Rust is cross-checked against kikolib
(`tests/golden/*.json`, made by `tools/make_golden.py`).

Next steps:
1. Owner decides: kernel replaces kikolib on Unix (then start lib-kit S01) or stays a prototype.
2. (done in 0.4.0) README/PLAN status text now says "experimental"; AUDIT row M10 is an owner item.
3. Create branch `rust-lib` or change the CI trigger before any kit run.

Audited: 2026-12-06, read-only; evidence = file:line / git log
Last checked: 2026-12-12 (README/STATUS per folder added; sidecars for kit folders; `check_kit.py` run: RED, see
`lib-kit.STATUS.md`; `check_rules.py --selftest` green; no cargo here, nothing built)

---------------------------------------------------------------------------------------------------------------
KIT FOLDER SECTIONS (hash-checked by `lib-kit/tools/check_kit.py` + `lib-kit/KIT.sha256`; no file may go inside)
---------------------------------------------------------------------------------------------------------------

## rust/lib-kit
Purpose: rules, steps, gates and checker scripts for "kikolib on the Rust kernel" (steps S01-S12, rules N1-N18).
State: partial - kit built and hardened through round 4, not yet used (no `KIT_START`).
Evidence: `git log -1 -- rust/lib-kit` = d841ded 2026-12-06; kit tags `kiko-kit-262ba6f5e726`, `-50929ba2b6cd`,
`-e4402eb22a05`. Commits after the newest tag, all untagged: 0204459, 12e211a, a837bf7, 32c7234, d841ded (round 4).
Kit round 4 (0204459..d841ded): process box for the test process (`kit_proc.py`), exact `builtins.AssertionError`
class for `--expect-red`, declared-vs-run test ids, mutation gate (`kit_mutate.py`, `check_mutants.py`,
`mutants.toml`) so a GREEN Python check must fail on null mutants, red-team regression cases
(`selftest_redteam.py`), docs. A reviewer tag for round 4 is still to be cut.
Documented limits (`HANDOFF.md` section 8, line 261 on): executor-mode GREEN is a guide only; CI runs trusted
scripts but in the same job and user; in-process tampering of the child runner is possible (dynamic spellings,
ctypes), so the reviewer must read every diff; `setsid()` escapes the process box; cargo checks are not boxed and
trust printed "test result:" text; `--expect-red` accepts an AssertionError raised for the wrong reason; the
mutation gate does not prove the right value is checked and misses methods reached through instances unless listed
in `mutants.toml`; static rules are text/AST scans; protection of `.github/` and tags depends on GitHub settings;
N17 guards only tests that existed at the start commit.
Not verified: kit scripts were not run (audit rule); `KIT.sha256` was not re-checked.
Docs accuracy: accurate and current (section 8 matches the round-4 commit subjects).
Next: reviewer cuts the next `kiko-kit-*` tag after the STATUS commit; only then `KIT_START`.

## rust/tests (curl, gates, golden, lib, py; budget.sh, mock_upstream.py)
Purpose: acceptance tests per step: `py/` unittest files, `curl/s01-s14.sh`, `gates/g01-g12.sh` (lib-kit gates),
`golden/` (retry, sse, tokens vectors from kikolib, tls), `lib/check.sh`, `budget.sh`.
State: partial. `git log -1` = 12e211a 2026-12-05. Python tests for S01-S12 and S15-S18 (15 files, 52 test
functions); curl scripts S01-S14 (no s08.sh); gates g01-g12 are for the lib steps, RED by design until built
(WORKLOG S00: "g01 RED (not implemented)").
Missing: no test for the open AUDIT rows; no kikolib parity fixture yet (L12 / S08.1).
Docs accuracy: `tests/py/kktest.py` header gives the right run line; no README in the folder.
Not verified: no test run (needs a built .so).

## rust/container
Purpose: the agent-team Docker kit: `Dockerfile`, `run.sh`, `stop.sh`, `convict-gate`, `convict-step`,
`opus-check.sh`, `allowlist.txt`, `team.env`, `opencode.json`. `git log -1` = 262ba6f 2026-12-05.
State: unknown - written for a home Linux box; not run here; no CI uses it. `docs/HOME-RUN.md` describes the steps.

## rust/service
Purpose: systemd unit `kiko-kernel.service`, rc.d script `kiko_kernel`, launchd `net.kiko.kernel.plist`, sample
`kernel.toml`. `git log -1` = 9496bd2 2026-12-04 (untouched since the move).
State: partial - checked by the S14 curl script (`systemd-analyze verify`, `sh -n`, plist keys; `docs/SIZE.md` notes);
not re-run here. Overlaps with `gateway/tools/kiko-lite.service` (a different service: pure-Python kiko-lite).

## rust/tools
Purpose: `make_golden.py` writes `tests/golden/*.json` from kikolib. `git log -1` = 9496bd2 2026-12-04.
State: done for its job; not run here (it would rewrite hash-checked goldens).
