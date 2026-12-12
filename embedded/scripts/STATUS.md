# STATUS - embedded/scripts

Purpose: one script, sdk-smoke-x86_64.sh, building and running libkiko tests in an OpenWrt SDK container.

State: partial
Evidence:
- git log -1 -- embedded/scripts: b10fa0d 2026-12-05 "x86_64 SDK smoke script + minimal kiko-wrt placeholder binary"
- sdk-smoke-x86_64.sh:8-21 runs docker, compiles the listed sources with gcc, runs kiko_tests

What works:
- Not verified (needs docker and the image openwrt/sdk:x86-64-23.05.5); claimed passing in
  ../docs/log/2026-12-05-x86_64-sdk-milestone.md

Missing / known gaps:
- Source list (:12) omits http_client.c and the daemon, so it does not cover kiko_wrtd
- The gate script that ../docs/FIXES-2026-12-05.md asks for (scripts/gate.sh: build daemon, run mock, test
  reply and SSE) does not exist
- The host build and test script lives in ../libkiko/scripts/check.sh, not here

Docs accuracy: no README here; the smoke result is described only in docs/log and docs/STATUS.md

Duplicates / overlaps: ../libkiko/scripts/check.sh (host build; different purpose)

Next steps:
1. Add gate.sh and call it from CI

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; not run)
