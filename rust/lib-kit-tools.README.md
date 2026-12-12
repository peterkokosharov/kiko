<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/lib-kit/tools (sidecar README)

Sidecar: `rust/lib-kit/tools/` is hash-checked; no file may be added inside it. Map of the kit: `lib-kit/README.md`;
state: [lib-kit.STATUS.md](lib-kit.STATUS.md). All scripts are standard-library Python (3.11+), run from `rust/` with
`python -I`:

| Script | What |
|---|---|
| `gate.sh` | the gate for one lib step: `bash lib-kit/tools/gate.sh S01 [--all]`, branch `rust-lib` only |
| `check_kit.py` | kit hashes (`KIT.sha256`) and commit-history rules; executor and `--reviewer` modes |
| `check_rules.py` | static rules N1-N18, G1-G5; `--selftest`, `--check-cmd`, `--counts` |
| `check_audit.py` | `docs/AUDIT-STATUS.md` vs the two audits; needs `--step SNN` |
| `check_ci.py` | static check of a CI workflow (no swallowed failures) |
| `check_junit.py`, `run_unittest.py`, `kit_records.py`, `kit_proc.py` | run tests in a boxed child, judge signed records and JUnit XML |
| `check_mutants.py`, `kit_mutate.py` | mutation gate: a green Python check must fail on null mutants |
| `selftest_kit.py`, `selftest_redteam.py` | regression tests of the kit itself (every red-team cheat must stay RED) |

Green = the script's last line says OK/GREEN and exit 0 (`check_kit.py`: `KIT: OK`). Red today for `check_kit.py`:
see lib-kit.STATUS.md. After any kit edit: reviewer runs `check_kit.py --update` in a "KIT:" commit.
