# STATUS - embedded/src

Purpose: the kiko-wrt program: main.c placeholder, kiko_wrtd.c (uloop proxy prototype), health_server.c.

State: partial (does not build)
Evidence:
- git log -1 -- embedded/src: d008eb6 2026-12-05 "dev SSE stream forwarding in kiko_wrtd (http upstream)"
- kiko_wrtd.c:174 calls undefined `kiko_http_post_stream`; no CMake target includes kiko_wrtd.c or
  health_server.c (../CMakeLists.txt:12 builds main.c only)

What works:
- main.c (34 lines): --help / --version only - not run (no compiler)
- kiko_wrtd.c routes /health, /v1/models, POST /v1/chat/completions to env KIKO_UPSTREAM (plain HTTP), per
  ../docs/STATUS.md; not reproducible here, and ../docs/FIXES-2026-12-05.md contradicts it

Missing / known gaps:
- 4 KiB request buffer, 64 KiB reply cap (kiko_wrtd.c:77,154-156,224); blocking upstream inside the loop;
  use-after-free risk in client_close (:52-65); naive stream detection (:166); no auth, keys, models or UCI
- main.c rejects `--config`, which the init script passes (../service/kiko-wrt.init:10)

Docs accuracy: wrong
- main.c:15-18 says "Proxy server not implemented"; docs/STATUS.md says a proxy works; README says "no code"

Duplicates / overlaps: health_server.c overlaps the /health route in kiko_wrtd.c

Next steps:
1. Make one daemon target build and pass a gate script (FIXES WRT-01..06)

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; main.c is 35 lines; not built)
