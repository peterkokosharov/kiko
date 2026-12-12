<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/docs

Plan, rules, run protocol and logs of the kiko-kernel project. Plain Markdown; nothing here is built or run.

| File | What |
|---|---|
| PLAN.md | the kernel plan: goal, kikolib port-vs-stay, architecture, dependencies, C ABI, budgets, backlog S01-S14 |
| PLAN-LIB.md | the next round: kikolib on the kernel (lib-kit steps S01-S12) |
| RULES.md | the rules every agent reads before it touches code |
| READING-GUIDE.md | the order to read the Rust code in (written for readers who do not know Rust) |
| HOME-RUN.md | the owner's numbered steps for the container run (build image, run, watch, stop, collect, merge); NOT TESTED |
| WORKLOG.md | one line per commit/step with the gate result (ends at S13, then S00) |
| SIZE.md | S14 measures (.so size, idle RSS, growth, threads, fds) from a home Linux run |
| AUDIT-STATUS.md | one row per finding of `../bug-pickle.md` and `../deev-seek-v4.1.md`; checked by `lib-kit/tools/check_audit.py` |
| STATUS.md | folder state |

PLAN.md, PLAN-LIB.md, RULES.md, HOME-RUN.md and READING-GUIDE.md are kit-hashed (`lib-kit/KIT.sha256`): edit them only
in a reviewer "KIT:" commit, then `python -I lib-kit/tools/check_kit.py --update`.

Green = the table in AUDIT-STATUS.md passes `check_audit.py --step SNN` (run by the gate, needs the lib-kit branch).
Red = a doc contradicts the code: trust the code, fix the doc. State: [STATUS.md](STATUS.md).
