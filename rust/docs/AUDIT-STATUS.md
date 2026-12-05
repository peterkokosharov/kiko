<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# AUDIT-STATUS - findings of bug-pickle.md and deev-seek-v4.1.md

Pre-filled by the reviewer (kit commit, 2026-12-05) from the two audits, the git history and `lib-kit/STEPS.md`.
Checked by `lib-kit/tools/check_audit.py` (gate ids S01.6, S03.5). The implementer flips `open` rows to `fixed`:
a `fixed` row names a commit of this branch that touches the named test file, and the test must exist. A commit
cannot name its own sha: in the code commit, flip the row to `fixed | <sha of the SNN: tests commit> | <test>` (the
tests commit added the test; `tests/gates/gNN.sh::SNN.k` works too).
`kit` = covered by the kit (rules, gates, CI); `owner` = an owner decision outside the steps (not "open").
From S03 on no high/medium row (C*, M*, F1-F8) may be `open`.

| ID | status | ref | detail |
|---|---|---|---|
| C1 | fixed | 0199efa | tests/py/test_s16_server_fixes.py::test_estimate_text_takes_bytes_that_are_not_utf8 |
| C2 | fixed | edcdd9a | tests/py/test_s15_client_fixes.py::test_free_cancels_transfer_and_buffering_is_bounded |
| C3 | open | S01 | WS bullet: unmasked frame and control frame > 125 bytes / fragmented -> close 1002 |
| C4 | fixed | edcdd9a | tests/py/test_s15_client_fixes.py::test_idle_timeout_does_not_cut_a_live_stream |
| C5 | open | S01 | HTTP bullet: Transfer-Encoding plus Content-Length -> 400 (bad/duplicate CL already fixed) |
| C6 | fixed | edcdd9a | tests/py/test_s15_client_fixes.py::test_pool_miss_opens_connection_at_once |
| C7 | owner | - | kk_resp_next_line/next_event not wired in Python: wire it or drop it from the ABI (scope) |
| C8 | fixed | dd7c6b0 | tests/py/test_s16_server_fixes.py::test_failed_upgrade_frees_handle |
| C9 | fixed | 5a09872 | tests/py/test_s18_post_retry.py::test_500_is_not_retried_for_post |
| C10 | open | S03 | Gateway bullet: SSE error with a real newline gives one event, one data: line |
| M1 | open | S01 | kk_events_next checks the out-pointer before it pops |
| M2 | open | S01 | kk_req_respond validates headers before it marks the request answered |
| M3 | owner | - | 64 streams vs TasksMax=256: not in any step or budget (budgets cover 20 streams) |
| M4 | owner | - | SSE parser edge cases (retry, BOM, EOF): policy decision, no step |
| M5 | open | S02 | retry decisions exactly as tests/golden/retry_rules.json (default lists aligned) |
| M6 | owner | - | upstream response size limit: a policy value, no step or budget |
| M7 | owner | - | gateway client auth / Origin check: scope and policy decision |
| M8 | owner | - | kk_ws_close contract (wait <= 3 s or fix the kit header): owner/kit decision |
| M9 | fixed | dd7c6b0 | tests/py/test_s16_server_fixes.py::test_unknown_status_reason_is_not_ok |
| M10 | owner | - | stale README/PLAN status text: docs decision, no step |
| M11 | kit | - | kernel-gates.yml runs the full gate (fmt, clippy, tests) on every push to rust-lib |
| M12 | kit | - | N15: a SKIP is never a pass (gate.sh sections 4-6, budgets.toml [skips]) |
| L1 | open | S02 | kk_resp_read with cap == 0 or buf == NULL returns KK_EINVAL, never KK_EOF |
| L2 | owner | - | Server.websocket was rewritten in 0ac0296; nothing left to build |
| L3 | owner | - | SseParser context manager: API polish, no step |
| L4 | owner | - | events::emit allocation under the lock: polish, no step |
| L5 | owner | - | kk_sse_encode with buf NULL: contract decision on the kit header |
| L6 | owner | - | duplicated reason()/error bodies: refactor polish, no step |
| L7 | owner | - | include!() in src/ffi/mod.rs: structure polish, no step |
| L8 | kit | - | kktest.py is kit; Python tests run with -X dev -W error (N12), a ResourceWarning is RED |
| L9 | owner | - | __pycache__ in the working tree: ignored local noise |
| L10 | owner | - | README relocation wording: docs, no step |
| L11 | owner | - | fuzzing the parsers: scope decision, no step |
| L12 | open | S08 | parity fixture test_kikolib_tokens on both impls (S08.1) |
| F1 | fixed | 0199efa | tests/py/test_s16_server_fixes.py::test_estimate_text_takes_bytes_that_are_not_utf8 |
| F2 | fixed | edcdd9a | tests/py/test_s15_client_fixes.py::test_free_cancels_transfer_and_buffering_is_bounded |
| F3 | fixed | dd7c6b0 | tests/py/test_s16_server_fixes.py::test_ws_partial_frame_survives_read_timeout |
| F4 | owner | - | kk_req_ws_accept error codes: no step builds it; owner decides (new step or demote) |
| F5 | open | S01 | HTTP bullet: Transfer-Encoding plus Content-Length -> 400 (411 vs 501 not in scope) |
| F6 | open | S01 | WS bullet: unmasked, control > 125 bytes or fragmented -> close 1002 |
| F7 | owner | - | same as M8: implement the 3 s wait or change the kit header |
| F8 | fixed | ec75bd2 | tests/py/test_s10_retry.py::test_retry_after_huge_value_is_clamped_to_budget |
| F9 | owner | - | jitter source (PRNG choice): not in the S02 retry table |
| F10 | owner | - | only IMF-fixdate Retry-After dates: document or extend, owner decides |
| F11 | open | S03 | N1: every extern "C" fn body is exactly one guard()/guard_or() call |
| F12 | fixed | edcdd9a | tests/py/test_s15_client_fixes.py::test_pool_miss_opens_connection_at_once |
| F13 | owner | - | error_response JSON by format!: nit, no step |
| F14 | owner | - | output kk_str lifetimes: header documentation (kit header), owner decides |
