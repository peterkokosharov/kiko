# STATUS - embedded/libkiko/src

Purpose: C implementation of libkiko (11 files: buf, str, sse, tokens, posix, keystore, retry, log, http1, http_client, json).

State: partial
Evidence:
- git log -1 -- embedded/libkiko/src: 8733daa 2026-12-05
- No server.c / uclient module although embedded/README.md:25 promises an "HTTP client and server"

What works:
- Portable modules compile via ../CMakeLists.txt:19-30 and are tested in ../tests/test_main.c - not run by me
  (no compiler on the audit host)

Missing / known gaps:
- http_client.c:48,79-83 blocking getaddrinfo/connect/read; no SIGPIPE guard; no chunked decoding
- keystore.c:38-41,81-84,97 and posix.c:52: lstat+open race, no name check, writes follow symlinks
- retry.c:62-67 retries by status for every method; :89-92 cast before clamp; no injectable rng/clock
- http1.c:60-64 Content-Length via strtoull without ERANGE check
- all from ../../docs/FIXES-2026-12-05.md; line numbers cited there fall on the described code

Docs accuracy: n/a (no README in this folder; see ../README.md, which is stale)

Duplicates / overlaps: kikolib sse/retry/tokens in gateway/kikolib (no goldens)

Next steps:
1. Work through WRT-06/07/11/13 first (small, testable)

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (11 .c files re-counted; README added; not compiled)
