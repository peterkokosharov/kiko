# STATUS - rust/src/ffi

Purpose: the C ABI exports (`kk_*`), the only module allowed unsafe code (one `#![allow(unsafe_code)]` in
`mod.rs`, per the `Cargo.toml` lints comment). Contract: `rust/include/kiko_kernel.h` (243 lines, kit-frozen).

State: partial
Evidence:
- `git log -1 -- rust/src/ffi` = 5a09872 2026-12-05.
- `extern "C"` counts (grep -c): client 10, server 14, mod 7, sse 5, ws 5, tokens 2 = 43.
- `mod.rs:240-244` pulls the area files in with `include!()` (server, sse, client, tokens, ws); AUDIT row L7 calls
  this structure polish, an owner decision.

What works: exercised by the ABI tests in `tests/py` and by the ctypes wrapper `python/kikokernel/_ffi.py`.
Not verified: not built here.

Missing / known gaps (`docs/AUDIT-STATUS.md`):
- C7: `kk_resp_next_line` / `kk_resp_next_event` are in the ABI but not wired in Python (owner: wire or drop).
- F11 (open, S03): every `extern "C"` body should be one `guard()`/`guard_or()` call (rule N1).
- M1, M2 (open, S01): out-pointer checked before the pop; headers validated before marking a request answered.
- F4, F14 (owner): `kk_req_ws_accept` error codes; `kk_str` lifetimes not documented in the header.

Docs accuracy: header comments are the contract and matched the exports where sampled; no README here.

Duplicates / overlaps: none found.

Next steps:
1. Lib-kit S01/S03 fix M1, M2, F11.
2. Owner decides C7 and F4.

Audited: 2026-12-06, read-only; evidence = file:line / git log
