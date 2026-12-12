# STATUS - embedded

Purpose: kiko-wrt, a small OpenAI-format LLM proxy in C11 for OpenWrt routers, built on libkiko (C sibling of kikolib).

State: partial (libkiko = early library; kiko-wrt = dev prototype that does not build)
Evidence:
- git log -1 -- embedded: 8ba05e9 2026-12-05 "embedded: FIXES add verified findings from second review"
- src/kiko_wrtd.c:174 calls `kiko_http_post_stream`, declared and defined nowhere (grep over embedded/);
  kiko_wrtd.c and health_server.c are in no CMakeLists (CMakeLists.txt:12 builds only src/main.c)
- docs/FIXES-2026-12-05.md WRT-01..20 is the review fix list; its verdict is "daemon does not build"

What works:
- libkiko static library + 152-assertion unit test file (libkiko/tests/test_main.c) - NOT verified by me
  (no cmake/compiler on the audit host); project log docs/STATUS.md says `libkiko/scripts/check.sh` passed
- OpenWrt SDK smoke (scripts/sdk-smoke-x86_64.sh) - not verified; per docs/log/2026-12-05-x86_64-sdk-milestone.md

Missing / known gaps:
- No working proxy: kiko_wrtd does not link; main.c:15-18 is a "not implemented" placeholder
- No client auth, key injection, model mapping, UCI config (FIXES WRT-14, WRT-02)
- libkiko server.h / http.h are stubs (typedefs and error enum only); no uloop server module
- Phase 0 (measuring real kiko) only partial: docs/phase0-findings.md; tests/fixtures/ holds only a README
- No CI job and not covered by tools/run_tests.py; no golden check against kikolib
- Package build (openwrt/Makefile) is an untested skeleton; install line commented out

Docs accuracy: README fixed in 0.4.0 ("experimental"), partly stale (docs)
- README.md "Status" now says what exists (libkiko modules, test file, the daemon draft that does not build).
- README.md:11-13 says native Gemini translation is superseded, but docs/SPEC.md:13,83-148,241-255 still
  specify the gemini provider type and mapping; libkiko/tests/mock_upstream.py:93 still serves a Gemini path
- docs/STATUS.md is the project's own log (not edited here); newer than README, but its "Branch pushed"
  hashes and /tmp paths are session-local, and its "all ok" milestones are unreproducible per FIXES
- Root README.md lists embedded/ as experimental (0.4.0)

Duplicates / overlaps:
- service/kiko-wrt.{init,config} and openwrt/files/kiko-wrt.{init,config} are byte-identical (cmp)
- libkiko vs gateway/kikolib (same contract, no goldens); libkiko/tests/mock_upstream.py vs rust/tests/mock_upstream.py

Next steps:
1. Add the missing http_post_stream, a kiko_wrtd CMake target and a gate script (FIXES WRT-01)
2. (README done in 0.4.0) drop or mark the Gemini sections of SPEC.md
3. Delete one copy of the service files; add CI for libkiko tests

Audited: 2026-12-06, read-only; evidence = file:line / git log

## Section: embedded/docs
Project documentation set (SPEC, PLAN, TEAM, TESTING, REQUIREMENTS en/bg, REPORT, FIXES, phase0-findings, log/).
Last commit 8ba05e9 2026-12-05. docs/STATUS.md already exists and is the project's own log; do not replace it.
docs/PLAN.md:3 still says "Status: plan". docs/TESTING.md describes fuzzing, Docker and real-router levels;
only the unit level and the SDK smoke exist. REQUIREMENTS.bg.md is a Bulgarian copy; sync not checked.

Last checked: 2026-12-12 (file lists and README re-read; build and tests not re-run, no cmake or compiler here; libkiko README fixed, docs list completed)
