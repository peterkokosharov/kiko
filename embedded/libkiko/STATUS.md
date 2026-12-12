# STATUS - embedded/libkiko

Purpose: small C11 static library, the C sibling of kikolib (buf, str, sse, retry, http1, http client, json, keystore, posix, tokens, log).

State: partial
Evidence:
- git log -1 -- embedded/libkiko: 8733daa 2026-12-05 "minimal http client + kiko_wrtd upstream forward (dev)"
- CMakeLists.txt:19-30 compiles 10 .c files; json.c only if json-c is found (:32-39)
- ../docs/STATUS.md (project log) lists L1-L6 and L12 as "partial", L7-L11 and L13 as blocked/not started

What works:
- buf, str, sse (encode + parser + parse_next), retry, tokens, http1 parser, log, posix, keystore:
  covered by tests/test_main.c (152 assertions) - not run by me (no compiler here); claimed by scripts/check.sh
- Presets debug/asan/release (CMakePresets.json) - not verified

Missing / known gaps:
- server.h (15 lines) and http.h (20 lines) are stubs; no server.c; http_client.c is a blocking plain-HTTP dev
  client (no TLS, no chunked decoding, no SIGPIPE guard: FIXES WRT-04/06/10)
- Open review findings in ../docs/FIXES-2026-12-05.md: keystore symlink/TOCTOU and secret wiping (WRT-07,
  keystore.c:38-41,97; posix.c:52), retry.c Retry-After and method rules (WRT-11/12, retry.c:62-92),
  Content-Length overflow (WRT-13, http1.c:60-64)
- No fuzz targets, no golden comparison with kikolib, not in tools/run_tests.py, no CI
- ../scripts/sdk-smoke-x86_64.sh source list omits http_client.c; tests/CMakeLists.txt is 4 lines

Docs accuracy: partly stale
- README.md:13 "early L1 skeleton (buf/str + tests)" vs 10 modules and 507 lines of tests
- ../README.md:25-31 calls libkiko the single source for C projects; no code is shared with tray/common
  (kt_http.c, kt_json.c)

Duplicates / overlaps: gateway/kikolib (Python, same contract); rust/src; tray/common/kt_http.c, kt_json.c

Next steps:
1. Fix WRT-07/11/13 with unit tests; run check.sh in CI
2. Add golden vectors shared with kikolib (sse, retry, tokens)
3. Refresh README to the real module list

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README rewritten to the real module list; test_main.c is 508 lines; build not re-run)
