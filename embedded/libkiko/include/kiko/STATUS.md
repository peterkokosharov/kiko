# STATUS - embedded/libkiko/include/kiko

Purpose: public headers of libkiko (13 files, 14-52 lines each).

State: partial
Evidence:
- git log -1 -- embedded/libkiko/include/kiko: 8733daa 2026-12-05
- server.h:1-15 and http.h:1-20 say "Stub header (L10/L11)" / "(L7/L8/L9)"; only typedefs / an error enum

What works:
- buf, str, json, sse, retry, tokens, keystore, posix, log, http1, http_client headers exist next to matching
  src/*.c files - checked by file list only, not compiled here

Missing / known gaps:
- No declaration of `kiko_http_post_stream`, which ../../../src/kiko_wrtd.c:174 calls (FIXES WRT-01)
- No server API, no async http API, no UCI wrapper header
- json.h is only usable when json-c is present (KIKO_HAVE_JSONC)

Docs accuracy: partly stale
- Headers carry lane names (L7-L11) from docs/PLAN.md, which is still the plan

Duplicates / overlaps: none found

Next steps:
1. Declare the streaming client call or drop it; freeze headers before the server lane

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (13 headers re-counted; README added)
