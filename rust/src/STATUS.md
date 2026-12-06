# STATUS - rust/src

Purpose: the Rust crate `kiko-kernel` (`Cargo.toml`: cdylib + rlib; deps httparse, curl without default features,
serde_json). Safe Rust except `src/ffi/`.

State: partial (functionally built, S01-S13; see rust/STATUS.md)
Evidence:
- `git log -1 -- rust/src` = 5a09872 2026-12-05 "retry: POST is retried only when the upstream did not process it".
- Modules listed in `lib.rs`: client 361 lines, events 183, retry 169, sse 112, tokens 112, transfer 193, ws 373,
  server/ (conn 148, http 349, mod 471), ffi/ (6 files, 1,340 lines).

What works: built and gated step by step (`docs/WORKLOG.md`); unit tests inside `events.rs:127`, `retry.rs:129`,
`ffi/mod.rs:246` (`#[cfg(test)]`); integration through `tests/py`. Not verified: cargo was not run here.

Missing / known gaps:
- Open AUDIT rows touching this code (`docs/AUDIT-STATUS.md`): C3/F6 (WS unmasked or oversized control frames),
  C5/F5 (Transfer-Encoding with Content-Length), M1/M2 (ffi ordering), M5 (retry vs golden), L1 (`kk_resp_read` cap 0).
- `unwrap()`/`expect(` appear 25 times in `src/` (grep); clippy only warns (`Cargo.toml` lints).
- Largest files `server/mod.rs` 471 and `ws.rs` 373: under the 500-line rule.

Docs accuracy: partly stale. `docs/PLAN.md` lists `src/client/` (folder); the real layout is `client.rs` +
`transfer.rs`. Module docs in `lib.rs` are accurate.

Duplicates / overlaps: same job as `gateway/kikolib` (http, sse, retry, tokens) and `embedded/libkiko` (C).

Next steps:
1. Close the open rows in lib-kit steps S01-S03 (tests first).
2. Update the PLAN layout text.

Audited: 2026-12-06, read-only; evidence = file:line / git log
