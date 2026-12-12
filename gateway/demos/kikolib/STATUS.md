# STATUS - gateway/demos/kikolib

Purpose: nine tiny runnable demos of kikolib (one idea each); their code is copied into the user guide.

State: done
Evidence:
- `git log -1 -- gateway/demos/kikolib`: 04b59d3 2026-11-29 "kikolib 0.3.2: new yaml_utils module".
- 9 demo_*.py files plus README.md; each puts `gateway/` on sys.path in its first import line.

What works:
- `gateway/tests/kiko/test_kikolib_demos.py` runs every demo; it was part of
  `pytest tests/kiko/test_kikolib_*.py` -> 473 passed, 71 skipped (2026-12-06; skip list not checked).
- `python -I tools/kikolib_guide.py check` -> rc 0: guide code blocks equal the demo files.

Missing / known gaps:
- No demo for `posix`, `logs`, `tokens` or `winhttp`; `websocket` is shown server side only (no WS client in kikolib).
- `demo_keystore.py` is read-only in spirit (env first, then OS store); set/delete are not shown.

Docs accuracy: accurate
- README table lists 9 demos = 9 files; the test path it names exists.

Duplicates / overlaps: none found. The yaml demo is the only non-test code importing `yaml_utils`.

Next steps:
1. Optional: add a small `posix` or `tokens` demo, then run `kikolib_guide.py sync` to keep the guide equal.

Audited: 2026-12-06, read-only; evidence = file:line / git log

Last checked: 2026-12-12 (README/STATUS pass; docs re-read against file lists, code not re-run)
