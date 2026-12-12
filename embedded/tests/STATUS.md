# STATUS - embedded/tests

Purpose: sanitized fixtures for replay tests (tests/fixtures/).

State: stub
Evidence:
- git log -1 -- embedded/tests: ab94186 2026-12-04 "embedded P0: add phase0 findings template and fixtures skeleton"
- only fixtures/README.md (13 lines) is tracked

What works: nothing to run

Missing / known gaps:
- No fixture files at all; the README suggests openai/, gemini/, errors/ folders that do not exist
- libkiko tests do not read this folder; the real tests are in ../libkiko/tests

Docs accuracy: accurate as a plan; the gemini/ layout conflicts with the OpenAI-only policy (../README.md:11-13)

Duplicates / overlaps: ../libkiko/tests (the actual tests)

Next steps:
1. Capture real sanitized OpenAI-format fixtures (Phase 0) or delete this folder

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README added)
