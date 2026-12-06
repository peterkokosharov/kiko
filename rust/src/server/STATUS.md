# STATUS - rust/src/server

Purpose: the HTTP/1.1 server for the gateway: accept loop and limits (`mod.rs`, 471 lines), per-connection loop
(`conn.rs`, 148), request parsing with httparse (`http.rs`, 349). Thread per connection, bounded queues.

State: partial
Evidence: `git log -1 -- rust/src/server` = 2323b76 2026-12-05 "clippy: fix the remaining warnings (0 left)".
WORKLOG S03-S05 and S12 (server, keep-alive and limits, streaming, WebSocket) are "GREEN"; tests
`test_s03_server.py`, `test_s04_limits.py`, `test_s05_stream.py`, `test_s12_ws.py`, `test_s16_server_fixes.py`.

What works (per WORKLOG and the fix tests): bad or duplicate Content-Length rejected, 413/411/503, keep-alive, SSE
streaming and ping, graceful stop. Not verified: not built or run here.

Missing / known gaps (`docs/AUDIT-STATUS.md`):
- Transfer-Encoding plus Content-Length must give 400 (C5/F5, open).
- No upstream response size limit, no client auth or Origin check (M6, M7: owner decisions); 64 streams vs systemd
  TasksMax=256 (M3).
- `mod.rs` is near the 500-line limit.

Docs accuracy: partly stale; PLAN/README still say "no code yet". Code comments were accurate where sampled.

Duplicates / overlaps: `gateway/kikolib/server.py` (pure-Python server, same job).

Next steps:
1. Lib-kit S01: C5/F5 with a failing test first.
2. Owner decides the M6/M7 policy.

Audited: 2026-12-06, read-only; evidence = file:line / git log
