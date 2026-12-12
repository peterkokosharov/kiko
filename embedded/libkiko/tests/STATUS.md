# STATUS - embedded/libkiko/tests

Purpose: unit tests (test_main.c) and a Python stdlib mock upstream for libkiko.

State: partial
Evidence:
- git log -1 -- embedded/libkiko/tests: 89e1e95 2026-12-05 "embedded: http1 header_end helper"
- test_main.c is 507 lines with 152 assertion-like lines; CMakeLists.txt registers one ctest, "kiko_tests"

What works:
- Unit tests for buf/str/sse/retry/tokens/posix/keystore/http1/json - not run by me (no compiler on the audit host)
- mock_upstream.py (118 lines): OpenAI stream/non-stream, 429/500/slow cases - not run

Missing / known gaps:
- No script starts mock_upstream.py; no http_client test
- No tests for the open FIXES items (symlink, ../ name, overflow, Retry-After edge cases)
- mock_upstream.py:93 serves a Gemini path although OpenAI-only is the policy (embedded/README.md:11-13)
- No kikolib golden vectors; not in tools/run_tests.py; no CI

Docs accuracy: partly stale
- embedded/docs/TESTING.md levels (contract, fuzz, Docker rootfs, router) are mostly not present

Duplicates / overlaps: rust/tests/mock_upstream.py

Next steps:
1. Add a runner that starts the mock and tests http_client; add the FIXES regression tests

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; not run)
