<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tests/lib (sidecar README)

Sidecar: `rust/tests/lib/` is hash-checked (kit); no file may be added inside it.

`check.sh` is the only way a gate (`tests/gates/gNN.sh`) may print `OK: <id> <token>`: a check command must be one of a
few whitelisted shapes (python unittest/pytest file, `cargo test --test`, a kit script), is run through the kit's
runners and judged from signed records and a JUnit XML, not from printed text. Usage lines are in its header:
`source tests/lib/check.sh`, `check S01.4 -- python3 -X dev -W error tests/py/test_g01_events.py`, `check_done`.
Run only via `bash lib-kit/tools/gate.sh SNN` (not verified here). State: [lib.STATUS.md](lib.STATUS.md).
