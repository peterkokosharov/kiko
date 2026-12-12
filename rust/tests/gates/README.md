<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/tests/gates

`g01.sh`-`g12.sh`: one gate per lib-kit step S01-S12 (kikolib on the kernel; see `../../lib-kit/STEPS.md`). Each is a
kit skeleton that FAILS until the implementer writes its `check SNN.k -- <command>` lines in the "SNN: tests" commit;
after the reviewer's ACCEPT the file is frozen in `../../lib-kit/KIT.sha256`. Titles: S01 server/WS/HTTP, S02
upstream client, S03 gateway, S04 rules, S05 process safety, S06 musl, S07 portable code, S08 kikolib client,
S09 kikolib server, S10 kiko-lite end to end, S11 budgets, S12 packaging.

Run: `bash lib-kit/tools/gate.sh S01` from `rust/`, on branch `rust-lib` only (not verified; that branch does not
exist yet). Green = `OK: <id> <token>` lines and exit 0. Red is the expected state today: do not edit a gate to
make it green; the implementer follows `../../lib-kit/HANDOFF.md`. State: [STATUS.md](STATUS.md).
