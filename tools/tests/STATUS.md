# STATUS - tools/tests

Purpose: unittests for the test runner (test_run_tests.py) and the kikolib guide builder (test_kikolib_guide.py).

State: done
Evidence:
- git log -1 -- tools/tests: d5e4528 2026-11-29
- Listed as suite "test runner (unittest)" in tools/run_tests.py:176

What works:
- Run by `python tools/run_tests.py --only win`; not run in this audit.

Missing / known gaps:
- No tests for tools/check_ai_header.py or tools/inject.py (no test file names them).

Docs accuracy: accurate (no README in the folder)

Duplicates / overlaps: none found.

Next steps:
1. Add a small test for check_ai_header.py (the `LLM:` acceptance is a policy worth pinning).

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added; ran: 14 tests OK)
