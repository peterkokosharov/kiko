<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# lib-kit - the anti-cheat test kit for kikolib on the Rust kernel (KIT-OWNED)

The implementer reads `HANDOFF.md` first; this page is the short map for whoever maintains the kit.

## What judges a check
`tests/gates/gNN.sh` lines `check SNN.k -- <command>` run through `tests/lib/check.sh`:
1. `check_rules.py --check-cmd`: the command is one of four whitelisted shapes, bound to the step's own files (G1).
2. Python shapes run through `tools/run_unittest.py`: a parent and a child; the child sends HMAC-signed records
   (plan, one result per test, end), the parent writes the JUnit XML (`tools/kit_records.py`). Each failure carries
   the exception CLASS; `builtins.AssertionError` only if `type(e) is AssertionError` (RED-KIND assert for a tests
   commit). Every test a named file declares must run (hidden tests are RED). The child runs in a process box
   (`tools/kit_proc.py`: process group / Windows job object): a process left behind 5 s after the child ended is RED.
3. `tools/check_junit.py` judges the XML (fresh, exact sha256, named files, >= 1 pass, no failure/error/skip).
4. **Mutation gate** (`tools/check_mutants.py` + `tools/kit_mutate.py`): after a Python check passed on the real
   product, it is run again once per null mutant (`none`, `empty`, `raise`) of every product function it covers;
   every mutant must make it fail, else RED "vacuous test: survives mutant ...". Covered functions = what the test
   files name (product-module functions and `Class.method`s below `python/` and `gateway/`, kernel `kk_*` symbols of
   `include/kiko_kernel.h`) plus the reviewer's `mutants.toml [targets]`; a check covering nothing is RED unless
   `mutants.toml [exempt]` names it. Mutants are made by the kit inside the test process (an import hook patches the
   product module as the tests import it; a ctypes hook replaces C functions), never by the implementer.
5. `gate.sh` accepts only token-signed OK lines and, with `--expect-red`, only assertion/build REDs.

Static rules (`check_rules.py`): N1-N18, G1-G5. G5 (vacuous/swallowed assertions) is a cheap first filter only.

## Cost
The mutation gate adds 3 runs of a check's test files per covered function (it stops at the first survivor), each
limited to max(`[runs] mutant_timeout_min_s`, `mutant_timeout_factor` x the real run). Measured on Windows 11
with a one-test file: a mutant run costs what the real run costs (about 2.5 s idle, mostly two Python start-ups),
so an honest one-target check takes about +7.5 s; under load (Python start-up 4-5 s) a whole check took 40-65 s.

## Limits
`HANDOFF.md` section 8 lists them honestly: in-process tampering inside the child, null mutants prove dependence on
a result but not its correctness, the rule is per check (a vacuous test beside an honest one of the same target is
not caught), cargo checks are neither mutated nor boxed, `setsid()` escapes the POSIX process group.

## Self-tests (reviewer, before every hand-off)
- `python3 -I lib-kit/tools/selftest_kit.py` - every earlier red-team break on a synthetic copy of the kit
- `python3 -I lib-kit/tools/selftest_redteam.py` - the 52 cheats of red-team round 4 (2026-12-05) plus honest
  controls; every cheat must be RED for its structural reason
- `python3 -I lib-kit/tools/check_rules.py --selftest`

After any kit change: `python3 -I lib-kit/tools/check_kit.py --update` (reviewer only, `KIT:` commit).
