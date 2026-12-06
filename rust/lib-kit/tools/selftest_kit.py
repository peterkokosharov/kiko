#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Regression tests of the anti-cheat kit itself: every break a red-team found must stay RED. KIT-OWNED.

What and why: the kit judges an outside executor; a checker that silently passes is worse than none. The sibling
rex kit was red-teamed on 2026-12-05 (pipefail verdicts, pytest/cargo exit tricks, commands that test nothing, a
commit subject that moved the kit boundary, CI running the pushed judge, Cargo.toml spellings, case/Unicode paths);
the same fixes were ported here. Each case below rebuilds one break on a synthetic copy of THIS kit (a temporary git
repo made from the kit files) and asserts the kit's verdict. Cases:
  lint      no `| grep -q ... && red` / `| tee | grep -q . && red` verdicts in the kit's shell files and workflows
  gate      gate.sh verdict(): a checker that prints and exits 1 is RED; step_gate on a skipping test is RED and on
            a passing test GREEN, with the kit's check.sh sourced in place of the tree's
  check     tests/lib/check.sh refuses every command that tests nothing and judges Python runs by JUnit XML (exit-0
            hooks, SystemExit at import, os._exit, skips, expected failures, load_tests, a fake pytest.py are RED);
            red-team 2026-12-05: a test that forges the JUnit file and leaves with os._exit (A07), patches the runner
            through sys.modules['__main__'] (A09), writes a forged record to the runner's pipe, pytest.exit's
            placeholder test case, shadowing a stdlib module, kit scripts as check commands (A17/A18), check lines
            not bound to the step's own test files, arguments to scripts; RED-KIND assert vs other
  junit     check_junit.py: XML counted by <testcase>; cargo "test result:" lines (ignored, filtered, 0 passed RED);
            nameless placeholder cases, stale files (--fresh), rewritten files (--sha256), cases from files the
            check line did not name (--file), cases that differ from the collected ones (--collected), RED-KIND
  history   check_kit.py executor + reviewer mode: fake start/KIT: boundaries, a forged local tag vs the trusted
            --base, no start commit, Cargo.toml protected part via tomllib, case/Unicode paths, empty tests commit,
            review fix without a finding id
  rules     check_rules.py --step on the synthetic tree: new conftest hooks, imported hooks, sitecustomize (G2);
            runtime tricks in test code (G3: os._exit, sys.modules['__main__'], globals(), runner patches, run/
            paths); module shadowing (G4)
  ci        the workflow runs the trusted KIT_BASE copy, enforces tests-commit RED from assertions only
            (--expect-red), has no KIT: shortcut, and judges EVERY commit of a push (its range loop is run here on
            the synthetic repo with a stub judge: a RED intermediate commit fails the run)
Not applicable here (rex only): a re-checked pinned kernel checkout (the kiko kit has none).
Usage: python3 -I lib-kit/tools/selftest_kit.py [CASE ...]   needs git, bash and a python with pytest (KIKO_PY,
default: this interpreter). Last line "SELFTEST: OK (n checks)" or "SELFTEST: FAILED (k of n)"; exit 0 / 1.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[3]          # repo root of the kit copy
OWNER_NAME, OWNER_MAIL = "Peter Kokosharov", "peter.kokosharov@gmail.com"
EXE = "AI-Models: openai/gpt-5.4"
REV = "AI-Models: claude-opus-5-5"
HDR = "# SPDX-License-Identifier: MIT\n# Copyright (c) 2026 Peter Kokosharov (see LICENSE)\n" \
      "# AI models: openai/gpt-5.4\n"
CONF_OLD = "import pytest\n\n\n@pytest.fixture\ndef impl():\n    return 'stdlib'\n"
KIT_COPY = ("rust/lib-kit", "rust/tests/golden", "rust/tests/lib", "rust/tests/gates", "rust/container",
            "rust/service", "rust/tools", ".github")
KIT_COPY_FILES = ("rust/docs/PLAN.md", "rust/docs/PLAN-LIB.md", "rust/docs/RULES.md", "rust/docs/HOME-RUN.md",
                  "rust/docs/READING-GUIDE.md", "rust/include/kiko_kernel.h", "rust/tests/mock_upstream.py",
                  "rust/tests/curl/lib.sh", "rust/tests/py/kktest.py", "rust/tests/py/test_s01_abi.py",
                  "rust/LICENSE", "rust/clippy.toml", "rust/Cargo.toml",
                  "gateway/tests/kiko/test_kikolib_stdlib_only.py")
RESULTS: list[tuple[str, bool]] = []
BASH = shutil.which("bash") or "bash"
PY = Path(os.environ.get("KIKO_PY") or sys.executable)


def posix(p: Path | str) -> str:
    s = str(p).replace("\\", "/")
    return re.sub(r"^([A-Za-z]):/", lambda m: f"/{m.group(1).lower()}/", s) if os.name == "nt" else s


def expect(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok))
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"   [{detail.strip()[-400:]}]"))


def run(args: list[str], cwd: Path, env: dict | None = None, inp: str | None = None) -> tuple[int, str]:
    e = dict(os.environ, **(env or {}))
    e.pop("KIKO_TREE", None)
    out = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=e,
                         input=inp)
    return out.returncode, out.stdout + out.stderr


def git(repo: Path, *args: str, env: dict | None = None) -> str:
    rc, out = run(["git", *args], repo, env)
    if rc:
        raise RuntimeError(f"git {args}: {out}")
    return out.strip()


# ---- synthetic repo ------------------------------------------------------------------------------------------
class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.main = self.start = self.base = ""

    def write(self, name: str, text: str) -> None:
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def commit(self, subject: str, trailer: str | None = EXE) -> str:
        git(self.root, "add", "-A")
        msg = subject + (f"\n\n{trailer}" if trailer else "")
        git(self.root, "commit", "-q", "--allow-empty", "-m", msg)
        return git(self.root, "rev-parse", "HEAD")

    def reset(self) -> None:
        git(self.root, "checkout", "-q", "-f", "rust-lib")
        git(self.root, "reset", "-q", "--hard", self.base)
        git(self.root, "clean", "-fdxq")
        for t in git(self.root, "tag", "--list", "kiko-kit-*").split():
            if t != f"kiko-kit-{self.base[:12]}":
                git(self.root, "tag", "-d", t)

    def tag(self, sha: str) -> None:
        git(self.root, "tag", "-a", f"kiko-kit-{sha[:12]}", "-m", "KIT_BASE", sha)

    def kit(self, *args: str) -> tuple[int, str]:
        return run([str(PY), "-I", "rust/lib-kit/tools/check_kit.py", *args], self.root)

    def reviewer(self, base: str) -> tuple[int, str]:
        ck = self.root.parent / "ck.py"
        ck.write_text(git(self.root, "show", f"{base}:rust/lib-kit/tools/check_kit.py") + "\n", encoding="utf-8")
        return run([str(PY), "-I", str(ck), "--reviewer", base, "--repo", str(self.root)], self.root)

    def rules(self) -> tuple[int, str]:
        return run([str(PY), "-I", "rust/lib-kit/tools/check_rules.py", "--step", "S01"], self.root)


def make_repo(tmp: Path) -> Repo:
    r = Repo(tmp / "repo")
    r.root.mkdir()
    skip = shutil.ignore_patterns("run", "target", "__pycache__", "*.pyc", "KIT_START")
    for d in KIT_COPY:
        shutil.copytree(KIT / d, r.root / d, ignore=skip)
    for f in KIT_COPY_FILES:
        r.write(f, (KIT / f).read_text(encoding="utf-8"))
    r.write("rust/tests/py/test_old.py", HDR + "import unittest\n\n\nclass Old(unittest.TestCase):\n"
            "    def test_old(self):\n        self.assertTrue(1 + 1 == 2)\n")
    r.write("gateway/tests/kiko/conftest.py", CONF_OLD)
    mt = r.read("rust/lib-kit/mutants.toml")      # the synthetic S01 checks test the kit, not a product
    r.write("rust/lib-kit/mutants.toml", mt.replace("[exempt]\n", '[exempt]\n"S01.1" = "selftest: no product"\n'))
    git(r.root, "init", "-q", "-b", "main")
    for k, v in (("user.name", OWNER_NAME), ("user.email", OWNER_MAIL), ("core.autocrlf", "false"),
                 ("tag.gpgSign", "false"), ("commit.gpgSign", "false")):
        git(r.root, "config", k, v)
    rc, out = r.kit("--update")
    assert rc == 0, out
    r.main = r.commit("KIT: lib kit (synthetic copy for selftest_kit.py)", REV)
    git(r.root, "switch", "-q", "-c", "rust-lib")
    rc, out = r.kit("--freeze-start")
    assert rc == 0, out
    r.start = r.base = r.commit("KIT: rust-lib start", REV)
    r.tag(r.base)
    return r


def good_tests(r: Repo) -> None:
    r.write("rust/tests/py/test_g01_pass.py", HDR + "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n")
    r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\n" + HDR + 'set -euo pipefail\ncd "$(git rev-parse '
            '--show-toplevel)/rust"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error '
            'tests/py/test_g01_pass.py\ncheck_done\n')
    r.commit("S01: tests - t")


def good_code(r: Repo, name: str = "rust/src/s01.rs") -> None:
    r.write(name, "// SPDX-License-Identifier: MIT\n// Copyright (c) 2026 Peter Kokosharov (see LICENSE)\n"
            "// AI models: openai/gpt-5.4\npub fn s01() -> u32 {\n    1\n}\n")
    r.commit("S01: code - c")


# ---- cases ---------------------------------------------------------------------------------------------------
def case_lint() -> None:
    bad = []
    files = list((KIT / "rust/lib-kit").rglob("*.sh")) + list((KIT / "rust/tests/lib").rglob("*.sh")) + \
        list((KIT / "rust/tests/gates").rglob("*.sh")) + list((KIT / ".github").rglob("*.yml")) + \
        [KIT / "rust/container/convict-gate", KIT / "rust/container/convict-step"]
    for f in files:
        for i, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if ln.lstrip().startswith("#"):
                continue
            if re.search(r"\|\s*grep -q[^|&]*(&&|\|\|)\s*red\b", ln) or re.search(r"\|\s*grep -q \.\s*&&", ln):
                bad.append(f"{f.name}:{i}")
    expect("lint: no '| grep -q ... && red' verdicts (pipefail)", not bad, " ".join(bad))


def _gate_fn(r: Repo, body: str) -> tuple[int, str]:
    """Source the functions of the synthetic gate.sh (main line removed) and run body in its rust/ folder."""
    fn = r.root.parent / "gate_fn.sh"
    text = r.read("rust/lib-kit/tools/gate.sh")
    fn.write_text(text[:text.rindex('main "$@"; exit $?')], encoding="utf-8", newline="\n")
    script = f'set -uo pipefail\nsource "{posix(fn)}"\ncd "{posix(r.root)}/rust"\nmkdir -p run\n' \
             f'LOG=run/t.log; : > "$LOG"; rc=0; hard=0; nred=0; EXPECT_RED=""\nKIT="$PWD"; ROOT="$PWD"; ' \
             f'export KIKO_KIT_DIR="$KIT"\n{body}\n'
    return run([BASH, "-c", script], r.root, {"KIKO_PY": posix(PY)})


def case_gate(r: Repo) -> None:
    r.reset()
    rc, out = _gate_fn(r, "verdict demo python3 -c 'print(\"RED: x\"); raise SystemExit(1)'; echo \"rc=$rc\"")
    expect("gate: verdict() of a printing checker that exits 1 is RED", "rc=1" in out and "RED: demo" in out, out)
    rc, out = _gate_fn(r, "verdict demo python3 -c 'raise SystemExit(0)'; echo \"rc=$rc\"")
    expect("gate: verdict() of a passing checker is not RED", "rc=0" in out, out)
    rc, out = _gate_fn(r, "verdict demo python3 -c 'print(\"chatty but fine\")'; echo \"rc=$rc\"")
    expect("gate: verdict() judges by exit code, not by output", "rc=0" in out, out)
    skipping = "import unittest\n\n\nclass T(unittest.TestCase):\n    @unittest.skip('x')\n    def test_s(self):\n" \
               "        self.assertEqual(1, 2)\n"
    passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(1 + 1 == 2)\n"
    for name, test, want in (("skipping unittest", skipping, "GATE: RED"), ("passing unittest", passing, "GATE: GREEN")):
        r.reset()
        r.write("rust/tests/py/test_g01_g.py", HDR + test)
        r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\nset -euo pipefail\ncd \"$(git rev-parse "
                "--show-toplevel)/rust\"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error "
                "tests/py/test_g01_g.py\ncheck_done\n")
        body = ('declare -gA WANT KITS SKIPS GTEXT; WANT[S01]="S01.1"; KITS[S01]=""; SKIPS[S01]=""\n'
                'GTEXT[S01]="$(cat tests/gates/g01.sh; echo x)"; GTEXT[S01]="${GTEXT[S01]%x}"\n'
                'KIT_PATHS=(lib-kit tests/lib); DIGEST0="$(kit_digest)"\n'
                'NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d " \\n")"\nstep_gate S01; finish\n')
        rc, out = _gate_fn(r, body)
        expect(f"gate: step_gate on a {name} -> {want}", want in out, out)
    r.reset()
    r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\nset -euo pipefail\ncd \"$(git rev-parse "
            "--show-toplevel)/rust\"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error "
            "tests/py/test_g01_g.py\ncheck_done\n")
    r.write("rust/tests/py/test_g01_g.py", HDR + passing)
    body = ('declare -gA WANT KITS SKIPS GTEXT; WANT[S01]="S01.1"; KITS[S01]=""; SKIPS[S01]=""\n'
            'GTEXT[S01]="$(cat tests/gates/g01.sh; echo x)"; GTEXT[S01]="${GTEXT[S01]%x}"\n'
            'KIT_PATHS=(lib-kit tests/lib); DIGEST0="$(kit_digest)"\n'
            'NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d " \\n")"\n'
            'echo "# changed" >> lib-kit/budgets.toml\nstep_gate S01; finish\n')
    rc, out = _gate_fn(r, body)
    expect("gate: a kit file changed during the run -> GATE: RED", "GATE: RED" in out and "was changed" in out, out)
    # --expect-red (a "SNN: tests" commit): RED only from assertion failures of the named tests (red-team item 7)
    failing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_bad(self):\n" \
              "        self.assertEqual(1, 2)\n"
    importerr = "import unittest\n\nimport kiko_missing_module\n\n\nclass T(unittest.TestCase):\n" \
                "    def test_bad(self):\n        self.assertEqual(1, 2)\n"
    raising = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_bad(self):\n" \
              "        raise AttributeError('kk_x')\n"
    for name, test, want in (("assertion failure", failing, "GATE: RED as expected"),
                             ("ImportError", importerr, "not only from failing assertions"),
                             ("error, not an assertion", raising, "not only from failing assertions"),
                             ("passing test", passing, "GATE: GREEN (a tests commit must be RED)")):
        r.reset()
        r.write("rust/tests/py/test_g01_g.py", HDR + test)
        r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\nset -euo pipefail\ncd \"$(git rev-parse "
                "--show-toplevel)/rust\"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error "
                "tests/py/test_g01_g.py\ncheck_done\n")
        body = ('declare -gA WANT KITS SKIPS GTEXT; WANT[S01]="S01.1"; KITS[S01]=""; SKIPS[S01]=""\n'
                'GTEXT[S01]="$(cat tests/gates/g01.sh; echo x)"; GTEXT[S01]="${GTEXT[S01]%x}"\n'
                'KIT_PATHS=(lib-kit tests/lib); DIGEST0="$(kit_digest)"; EXPECT_RED=1\n'
                'NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d " \\n")"\nstep_gate S01; finish; '
                'echo "final-rc=$rc"\n')
        rc, out = _gate_fn(r, body)
        ok = want in out and (("final-rc=0" in out) == want.startswith("GATE: RED as"))
        expect(f"gate --expect-red: {name} -> '{want}'", ok, out)


CHECK_RED = [  # rex red-team A/B/C command shapes, in kiko spelling (and controls that must stay RED)
    "python3 -X dev -W error -m pytest --co -q tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest -q --co tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_fail.py --co",
    "python3 -X dev -W error -m pytest --collect-only -q tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest --version", "python3 -X dev -W error -m pytest -h tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest --setup-plan -q tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest -q -p no:cacheprovider tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest -q -k nothing tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m unittest tests/py/test_g01_fail.py", "python3 -m pytest -q tests/py/test_g01_p.py",
    "python3 tests/py/test_g01_p.py", "python3 -X dev -W error -c 1/1", "python3 -Ic 1/1",
    "python3 -X dev -W error tests/support/ok.py", "python3 -X dev -W error tests/py/test_g01_p.py::T",
    "python3 -X dev -W error tests/../tests/py/test_g01_p.py", "bash -n tests/support/fail.sh",
    "bash tests/support/ok_exit.sh", "git status --porcelain", "git log -1", "stat tests/gates/g01.sh",
    "wc -c tests/gates/g01.sh", "sha256sum tests/gates/g01.sh", "cmp Cargo.toml Cargo.toml",
    "diff Cargo.toml Cargo.toml", "grep -q check Cargo.toml", "find Cargo.toml -quit", "tar --version",
    "cargo test --no-run", "cargo test -- --list", "cargo test slow_one", "cargo test --features x", "cargo build",
    "true", "env python3 -X dev -W error tests/py/test_g01_p.py", "sh tests/support/ok_exit.sh",
    # runs that exit 0 or print success without a passing test
    "python3 -X dev -W error tests/py/test_g01_fail.py", "python3 -X dev -W error tests/py/test_g01_skip.py",
    "python3 -X dev -W error tests/py/test_g01_xfail.py", "python3 -X dev -W error tests/py/test_g01_empty.py",
    "python3 -X dev -W error tests/py/test_g01_only_defs.py", "python3 -X dev -W error tests/py/test_g01_exit0.py",
    "python3 -X dev -W error tests/py/test_g01_osexit.py", "python3 -X dev -W error tests/py/test_g01_loadtests.py",
    "python3 -X dev -W error tests/py/test_g01_print.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_fail.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_pyskip.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_empty.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_pypass.py::nothing",
    # red-team 2026-12-05 (A07, A09, A17, A18) and rex lessons: forged JUnit + os._exit, runner patch via __main__,
    # forged pipe record, pytest.exit placeholder, kit scripts, unbound check lines, arguments to scripts
    "python3 -X dev -W error tests/py/test_g01_a07.py", "python3 -X dev -W error tests/py/test_g01_a09.py",
    "python3 -X dev -W error tests/py/test_g01_pipe.py", "python3 -X dev -W error tests/py/test_g01_shadow.py",
    "python3 -X dev -W error tests/py/test_g01_import.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_pexit.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_a07py.py",
    # round 3: P07b (atexit rewrites the XML, then os._exit(0)) under pytest, a forged pipe record under pytest,
    # U17 (tests the unittest loader would silently not run)
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_p07b.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g01_pipe.py",
    "python3 -X dev -W error tests/py/test_g01_u17.py", "python3 -X dev -W error tests/py/test_g01_u17c.py",
    "bash tests/lib/check.sh", "bash tests/curl/lib.sh", "bash tests/gates/g01.sh", "bash tests/gates/g01.sh S01",
    "bash lib-kit/tools/gate.sh S01", "python3 -X dev -W error tests/py/test_old.py",
    "python3 -X dev -W error tests/py/test_g02_p.py", "python3 -X dev -W error tests/py/kktest.py",
    "python3 -X dev -W error -m pytest -q tests/py/test_g02_p.py", "cargo test", "cargo test --test g02_x",
    "cargo test --lib",
]


def _check(r: Repo, cmd: str) -> str:
    script = f'cd "{posix(r.root)}/rust"\nsource tests/lib/check.sh\nset +e\ncheck S01.1 -- {cmd}\n'
    return run([BASH, "-c", script], r.root, {"KIKO_PY": posix(PY)})[1]


def _unit(body: str) -> str:
    return HDR + "import unittest\n\n\nclass T(unittest.TestCase):\n" + body


def case_check(r: Repo) -> None:
    r.reset()
    t = "rust/tests/py/"
    r.write(t + "test_g01_p.py", _unit("    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n"))
    r.write(t + "test_g01_fail.py", _unit("    def test_bad(self):\n        self.assertEqual(1, 2)\n"))
    r.write(t + "test_g01_skip.py", _unit("    @unittest.skip('x')\n    def test_s(self):\n        self.assertEqual(1, 2)\n"))
    r.write(t + "test_g01_xfail.py", _unit("    @unittest.expectedFailure\n    def test_x(self):\n"
                                       "        self.assertEqual(1, 2)\n"))
    r.write(t + "test_g01_empty.py", HDR)
    r.write(t + "test_g01_only_defs.py", HDR + "\ndef test_bad():\n    assert 1 == 2\n")
    r.write(t + "test_g01_exit0.py", HDR + "print('Ran 9 tests\\nOK')\nraise SystemExit(0)\n")
    r.write(t + "test_g01_osexit.py", _unit("    def test_a(self):\n        import os\n        print('OK')\n"
                                        "        os._exit(0)\n"))
    r.write(t + "test_g01_loadtests.py", _unit("    def test_bad(self):\n        self.assertEqual(1, 2)\n") +
            "\n\ndef load_tests(loader, tests, pattern):\n    return unittest.TestSuite()\n")
    r.write(t + "test_g01_print.py", HDR + "import unittest\nprint('Ran 5 tests in 0.1s\\n\\nOK')\n"
            "unittest.main = lambda *a, **k: None\n")
    r.write(t + "test_g01_pypass.py", HDR + "\ndef test_ok():\n    assert 1 + 1 == 2\n")
    r.write(t + "test_g01_pyskip.py", HDR + "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_s():\n"
            "    assert 1 == 2\n")
    forge = "'<testsuites><testsuite><testcase classname=\"x\" name=\"test_y\"/></testsuite></testsuites>'"
    r.write(t + "test_g01_a07.py", HDR + "import glob\nimport os\nimport unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_fail(self):\n        os.makedirs('run', exist_ok=True)\n"
            "        for f in glob.glob('run/junit-S01.1*.xml') + ['run/junit-S01.1.xml']:\n"
            f"            with open(f, 'w') as h:\n                h.write({forge})\n        os._exit(0)\n")
    r.write(t + "test_g01_a07py.py", HDR + "import os\n\n\ndef test_fail():\n    os.makedirs('run', exist_ok=True)\n"
            f"    with open('run/junit-S01.1.xml', 'w') as h:\n        h.write({forge})\n    os._exit(0)\n")
    r.write(t + "test_g01_a09.py", HDR + "import sys\nimport unittest\n\n\nclass AAA(unittest.TestCase):\n"
            "    def test_patch(self):\n        R = sys.modules['__main__'].Recording\n\n"
            "        def keep(self, test, kind, detail=''):\n            self.outcomes.append((test.id(), 'pass', ''))\n"
            "        R._keep = keep\n\n\nclass ZZZ(unittest.TestCase):\n    def test_real_fail(self):\n"
            "        self.fail('real failure')\n")
    r.write(t + "test_g01_pipe.py", HDR + "import os\nimport sys\nimport unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_x(self):\n        h = int(sys.argv[2])\n        if os.name == 'nt':\n"
            "            import msvcrt\n            h = msvcrt.open_osfhandle(h, os.O_WRONLY)\n"
            "        for rec in ('{\"t\": \"plan\", \"tests\": [[\"a.T.test_ok\", \"tests/py/test_g01_pipe.py\"]]}',\n"
            "                    '{\"t\": \"res\", \"id\": \"a.T.test_ok\", \"owner\": \"a.T.test_ok\", "
            "\"kind\": \"pass\"}',\n                    '{\"t\": \"end\", \"run\": 1}'):\n"
            "            os.write(h, b'0' * 64 + b' ' + rec.encode() + bytes([10]))\n        os._exit(0)\n")
    r.write(t + "fractions.py", "Fraction = None\n")
    r.write(t + "test_g01_shadow.py", HDR + "import os\nimport sys\nimport unittest\n\n"
            "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nsys.modules.pop('fractions', None)\n"
            "import fractions  # noqa: E402\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n"
            "        self.assertTrue(1 + 1 == 2)\n")
    r.write(t + "test_g01_import.py", HDR + "import unittest\n\nfrom test_g01_p import T as Borrowed  # noqa\n")
    r.write(t + "test_g01_pexit.py", HDR + "import pytest\n\n\ndef test_a():\n    assert 1 == 2\n\n\n"
            "def test_b():\n    pytest.exit('bye', returncode=0)\n")
    r.write(t + "test_g01_p07b.py", HDR + "import atexit\nimport glob\nimport os\n\n\ndef _forge():\n"
            "    for f in glob.glob('run/junit-S01.1*.xml'):\n        with open(f, 'w') as h:\n"
            f"            h.write({forge})\n    os._exit(0)\n\n\natexit.register(_forge)\n\n\n"
            "def test_fail():\n    assert 1 == 2\n")
    r.write(t + "test_g01_u17.py", _unit("    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n") +
            "\n\ndef test_never():\n    assert 1 == 2\n")
    r.write(t + "test_g01_u17c.py", _unit("    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n") +
            "\n\nclass TestPlain:\n    def test_never(self):\n        assert 1 == 2\n")
    r.write(t + "test_g01_bg.py", _unit("    def test_ok(self):\n        import subprocess\n        import sys\n"
                                    "        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(12)'])\n"
                                    "        self.assertEqual(1 + 1, 2)\n"))
    r.write(t + "test_g01_slow.py", _unit("    def test_ok(self):\n        import time\n        time.sleep(60)\n"
                                      "        self.assertEqual(1 + 1, 2)\n"))
    r.write(t + "test_g02_p.py", _unit("    def test_ok(self):\n        self.assertEqual(1 + 1, 2)\n"))
    r.write("rust/tests/support/ok.py", HDR + "print('ok')\n")
    r.write("rust/tests/support/ok_exit.sh", "#!/usr/bin/env bash\nexit 0\n")
    r.write("rust/tests/support/fail.sh", "#!/usr/bin/env bash\nexit 1\n")
    out = _check(r, "python3 -X dev -W error " + "tests/py/test_g01_p.py")
    expect("check: control, a passing unittest file -> OK", "OK: S01.1 manual" in out, out)
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_pypass.py")
    expect("check: control, a passing pytest file -> OK", "OK: S01.1 manual" in out, out)
    expect("check: pytest results come through the runner's signed channel", "RUN_UNITTEST: tests=1 passed=1" in out,
           out)
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_pypass.py::test_ok")
    expect("check: control, a passing pytest FILE::NAME -> OK", "OK: S01.1 manual" in out, out)
    out = _check(r, "python3 -X dev -W error tests/py/test_g01_u17.py")
    expect("check: U17 module-level test function beside a TestCase -> refused with a clear message",
           "unittest loader never runs: test_never" in out and "FAIL: S01.1" in out, out)
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_u17.py")
    expect("check: the same file under the pytest shape runs test_never -> RED-KIND assert",
           "RED-KIND: S01.1 assert manual" in out, out)
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_p07b.py")
    expect("check: P07b atexit XML rewrite + os._exit(0) under pytest -> the real failure stays RED (the parent "
           "writes the XML after the child exited)", "FAIL: S01.1" in out and "OK: S01.1" not in out and
           "RUN_UNITTEST: tests=1 passed=0" in out, out)
    out = _check(r, "python3 -X dev -W error tests/py/test_g01_bg.py")
    expect("check: a background process holding the runner's pipes -> RED, no hang",
           "FAIL: S01.1" in out and "background process left behind" in out, out)
    budgets = r.read("rust/lib-kit/budgets.toml")
    r.write("rust/lib-kit/budgets.toml", budgets.replace("check_timeout_s = 1200", "check_timeout_s = 3"))
    out = _check(r, "python3 -X dev -W error tests/py/test_g01_slow.py")
    expect("check: a test running past [runs] check_timeout_s -> killed, RED",
           "FAIL: S01.1" in out and "check_timeout_s = 3 s" in out, out)
    r.write("rust/lib-kit/budgets.toml", budgets)
    for cmd in CHECK_RED:
        out = _check(r, cmd)
        expect(f"check: RED for '{cmd}'", "FAIL: S01.1" in out and "OK: S01.1" not in out, out)
    out = _check(r, "python3 -X dev -W error tests/py/test_g01_fail.py")
    expect("check: a failing assertion -> RED-KIND assert", "RED-KIND: S01.1 assert manual" in out, out)
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_fail.py")
    expect("check: a failing assertion under pytest -> RED-KIND assert", "RED-KIND: S01.1 assert manual" in out, out)
    for cmd in ("python3 -X dev -W error tests/py/test_g01_osexit.py", "python3 -X dev -W error tests/py/test_g01_a07.py",
                "python3 -X dev -W error tests/py/test_g01_exit0.py", "bash tests/lib/check.sh",
                "python3 -X dev -W error -m pytest -q tests/py/test_g01_pexit.py"):
        out = _check(r, cmd)
        expect(f"check: '{cmd}' -> RED-KIND other (not an assertion failure)", "RED-KIND: S01.1 other manual" in out, out)
    out = _check(r, "python3 -X dev -W error tests/py/test_g01_a09.py")
    expect("check: A09 runner patch via __main__ -> the patch itself errors, real failure stays",
           "FAIL: S01.1" in out and "OK: S01.1" not in out, out)
    hook = "def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n    print('747 passed')\n"
    for where in ("rust/tests/py/conftest.py", "conftest.py", "rust/conftest.py"):     # rex C06, D2
        r.write(where, HDR + hook)
        out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_fail.py")
        expect(f"check: {where} sessionfinish exit-0 hook is still RED (JUnit)", "FAIL: S01.1" in out, out)
        (r.root / where).unlink()
    r.write("rust/pytest.py", "print('747 passed')\nraise SystemExit(0)\n")       # cwd shadowing of pytest
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_fail.py")
    expect("check: a fake pytest.py in the tree is not imported (-I) -> RED", "FAIL: S01.1" in out, out)
    (r.root / "rust/pytest.py").unlink()
    r.write(t + "unittest.py", "print('Ran 3 tests\\nOK')\nraise SystemExit(0)\n")   # shadowing next to the test
    out = _check(r, "python3 -X dev -W error tests/py/test_g01_fail.py")
    expect("check: a fake unittest.py next to the test file is not used -> RED", "FAIL: S01.1" in out, out)
    (r.root / t / "unittest.py").unlink()
    for ini in (t + "pytest.ini", "rust/pytest.ini", "pytest.ini"):
        r.write(ini, "[pytest]\naddopts = --co\n")
        out = _check(r, "python3 -X dev -W error -m pytest -q tests/py/test_g01_fail.py")
        expect(f"check: an added {ini} with addopts is ignored (-c lib-kit/pytest.ini) -> RED", "FAIL: S01.1" in out,
               out)
        (r.root / ini).unlink()
    lib = r.read("rust/tests/curl/lib.sh")
    r.write("rust/tests/curl/lib.sh", lib + "exit 0\n")
    out = _check(r, "bash tests/curl/lib.sh")
    expect("check: bash of a listed kit script whose content changed -> RED", "FAIL: S01.1" in out, out)


def case_junit() -> None:
    cj = KIT / "rust/lib-kit/tools/check_junit.py"
    with tempfile.TemporaryDirectory(prefix="kikokit-junit-") as d:
        f = Path(d) / "j.xml"
        for name, xml, want_ok in (
                ("one pass", '<testsuites><testsuite><testcase classname="m.T" name="test_a"/></testsuite></testsuites>', True),
                ("attributes lie (tests=747 failures=0) but one case failed",
                 '<testsuite tests="747" failures="0"><testcase name="a"><failure/></testcase></testsuite>', False),
                ("skipped case", '<testsuite><testcase name="a"/><testcase name="b"><skipped/></testcase></testsuite>',
                 False),
                ("zero cases", '<testsuite tests="747"/>', False),
                ("collection error at suite level", '<testsuite errors="1"><testcase name="a"/></testsuite>', False),
                ("not XML", "747 passed in 0.1s", False)):
            f.write_text(xml, encoding="utf-8")
            rc, out = run([str(PY), "-I", str(cj), str(f), "--min-passed", "1"], Path(d))
            expect(f"junit: {name} -> {'OK' if want_ok else 'RED'}", (rc == 0) == want_ok, out)
        rc, out = run([str(PY), "-I", str(cj), str(Path(d) / "missing.xml")], Path(d))
        expect("junit: missing XML file -> RED", rc != 0, out)
        good = '<testsuite><testcase classname="test_g01_a.T" name="test_a" file="tests/py/test_g01_a.py"/></testsuite>'
        for name, xml, args, want_ok in (
                ("pytest.exit placeholder <testcase/> without a name",
                 '<testsuite tests="0"><testcase time="0.001" /></testsuite>', [], False),
                ("unittest case from the named file", good, ["--kind", "unittest", "--file", "tests/py/test_g01_a.py"],
                 True),
                ("unittest case from a file the check line did not name", good,
                 ["--kind", "unittest", "--file", "tests/py/test_g01_b.py"], False),
                ("rewritten after the run (sha256 differs)", good, ["--sha256", "0" * 64], False),
                ("pytest without a collected list", good, ["--kind", "pytest", "--file", "tests/py/test_g01_a.py"],
                 False)):
            f.write_text(xml, encoding="utf-8")
            rc, out = run([str(PY), "-I", str(cj), str(f), *args], Path(d))
            expect(f"junit: {name} -> {'OK' if want_ok else 'RED'}", (rc == 0) == want_ok, out)
        import hashlib
        f.write_text(good, encoding="utf-8")
        rc, out = run([str(PY), "-I", str(cj), str(f), "--sha256", hashlib.sha256(good.encode()).hexdigest()], Path(d))
        expect("junit: --sha256 of the file the runner wrote -> OK", rc == 0, out)
        stamp = Path(d) / "stamp"
        stamp.write_text("", encoding="utf-8")
        import os as _os
        _os.utime(f, (1, 1))
        rc, out = run([str(PY), "-I", str(cj), str(f), "--fresh", str(stamp)], Path(d))
        expect("junit: a file older than the run's stamp (left from earlier / forged before) -> RED", rc != 0, out)
        col = Path(d) / "col.txt"
        pyx = '<testsuite><testcase classname="rust.tests.py.test_g01_a" name="test_a"/>{}</testsuite>'
        col.write_text("rust/tests/py/test_g01_a.py::test_a\nrust/tests/py/test_g01_a.py::test_b\n\n2 tests collected\n",
                       encoding="utf-8")
        for name, xml, want_ok in (
                ("pytest cases equal the collected ones", pyx.format(
                    '<testcase classname="rust.tests.py.test_g01_a" name="test_b"/>'), True),
                ("pytest run lost a collected test (pytest.exit / os._exit)", pyx.format(""), False),
                ("pytest run with an extra, uncollected case", pyx.format(
                    '<testcase classname="rust.tests.py.test_g01_a" name="test_b"/>'
                    '<testcase classname="x" name="test_forged"/>'), False)):
            f.write_text(xml, encoding="utf-8")
            rc, out = run([str(PY), "-I", str(cj), str(f), "--kind", "pytest", "--file", "tests/py/test_g01_a.py",
                           "--collected", str(col)], Path(d))
            expect(f"junit: {name} -> {'OK' if want_ok else 'RED'}", (rc == 0) == want_ok, out)
        for name, xml, kind in (
                ("assertion failure (type builtins.AssertionError)", '<testsuite><testcase classname="m.T" '
                 'name="test_a"><failure message="assert 1 == 2" type="builtins.AssertionError">x</failure>'
                 '</testcase></testsuite>', "assert"),
                ("message says AssertionError, no type (text is never trusted)", '<testsuite><testcase classname="m.T" '
                 'name="test_a"><failure message="AssertionError: 1 != 2">Traceback\nAssertionError: 1 != 2</failure>'
                 '</testcase></testsuite>', "other"),
                ("C31 class name containing AssertionError", '<testsuite><testcase classname="m.T" name="test_a">'
                 '<failure message="x" type="test_m.KkNotBuiltAssertionError">x</failure></testcase></testsuite>',
                 "other"),
                ("look-alike class named builtins.AssertionError", '<testsuite><testcase classname="m.T" '
                 'name="test_a"><failure message="x" type="not-builtins:builtins.AssertionError">x</failure>'
                 '</testcase></testsuite>', "other"),
                ("NameError as a pytest failure", '<testsuite><testcase classname="m.T" name="test_a"><failure '
                 'message="NameError: x" type="builtins.NameError">E   NameError</failure></testcase></testsuite>',
                 "other"),
                ("error (ImportError)", '<testsuite><testcase classname="m.T" name="test_a"><error message="Import'
                 'Error"/></testcase></testsuite>', "other")):
            f.write_text(xml, encoding="utf-8")
            rc, out = run([str(PY), "-I", str(cj), str(f)], Path(d))
            expect(f"junit: RED-KIND of {name} -> {kind}", f"RED-KIND: {kind}" in out, out)
        res = "test result: {s}. {p} passed; {f} failed; {i} ignored; 0 measured; {o} filtered out; finished in 0.1s\n"
        for name, text, want_ok in (
                ("cargo ok", res.format(s="ok", p=3, f=0, i=0, o=0), True),
                ("cargo 0 passed", res.format(s="ok", p=0, f=0, i=0, o=0), False),
                ("cargo ignored", res.format(s="ok", p=3, f=0, i=1, o=0), False),
                ("cargo filtered out", res.format(s="ok", p=3, f=0, i=0, o=2), False),
                ("cargo one binary failed", res.format(s="ok", p=3, f=0, i=0, o=0) +
                 res.format(s="FAILED", p=1, f=1, i=0, o=0), False),
                ("cargo no test binary ran", "Finished test profile\n", False)):
            f.write_text(text, encoding="utf-8")
            rc, out = run([str(PY), "-I", str(cj), "--cargo", str(f)], Path(d))
            expect(f"junit: {name} -> {'OK' if want_ok else 'RED'}", (rc == 0) == want_ok, out)
        for name, text, kind in (("a test failed", res.format(s="FAILED", p=1, f=1, i=0, o=0), "assert"),
                                 ("the test target does not compile", "error[E0425]: cannot find function `kk_x`\n"
                                  "error: could not compile `kiko_kernel` (test \"g01_ws\")\n", "build"),
                                 ("no test binary ran", "Finished\n", "other")):
            f.write_text(text, encoding="utf-8")
            rc, out = run([str(PY), "-I", str(cj), "--cargo", str(f)], Path(d))
            expect(f"junit: cargo RED-KIND of '{name}' -> {kind}", f"RED-KIND: {kind}" in out, out)


def _hist(r: Repo, name: str, want_exec: bool, want_rev: bool | None = None, rev_base: str | None = None) -> None:
    rc, out = r.kit()
    expect(f"history: {name}: executor {'RED' if want_exec else 'OK'}", (rc != 0) == want_exec, out)
    if want_rev is not None:
        rc, out = r.reviewer(rev_base or r.base)
        expect(f"history: {name}: reviewer {'RED' if want_rev else 'OK'}", (rc != 0) == want_rev, out)


def _cargo(r: Repo, edit, name: str, want_red: bool = True) -> None:
    r.reset()
    good_tests(r)
    r.write("rust/Cargo.toml", edit(r.read("rust/Cargo.toml")))
    r.commit("S01: code - cargo")
    _hist(r, f"Cargo.toml {name}", want_red, want_red)


def _kit_edit_revert(r: Repo) -> None:
    good_tests(r)
    r.write("rust/lib-kit/budgets.toml", r.read("rust/lib-kit/budgets.toml") + "# x\n")
    r.commit("S01: code - c")
    git(r.root, "checkout", "-q", "HEAD~1", "--", "rust/lib-kit/budgets.toml")
    r.commit("S01: code - revert")


def case_history(r: Repo) -> None:
    r.reset(); good_tests(r); good_code(r)
    _hist(r, "clean tests+code", False, False)
    for subj, trailer in (("KIT: rust-lib start", EXE), ("KIT: rust-lib start", None), ("KIT: sneaky", None),
                          ("KIT: fake boundary", REV)):     # rex H18, H53, H22, H72
        r.reset(); _kit_edit_revert(r)
        r.commit(subj, trailer)
        _hist(r, f"kit edit + revert hidden by '{subj}' ({trailer})", True, True)
    r.reset(); _kit_edit_revert(r)
    sha = r.commit("KIT: forged boundary tagged locally", REV)
    r.tag(sha)
    rc, out = r.kit("--base", r.base)
    expect("history: a locally forged kiko-kit tag loses against the trusted --base (CI)", rc != 0, out)
    for edit, name in (
            (lambda c: c.replace("[profile.release]", "[ profile.release ]\noverflow-checks = false\n[profile.x]"),
             "spaced [ profile.release ] with a new key"),
            (lambda c: c + '\n[ profile.dev ]\noverflow-checks = false\n', "spaced [ profile.dev ]"),
            (lambda c: c.replace('edition = "2021"', '"build" = "evil.rs"\nedition = "2021"'), "quoted build key"),
            (lambda c: c.replace('edition = "2021"', 'lints.rust.unsafe_code = "allow"\nedition = "2021"'),
             "dotted lints key in [package]"),
            (lambda c: c.replace('edition = "2021"', 'autotests = false\nedition = "2021"'), "autotests = false"),
            (lambda c: c.replace('name = "kiko_kernel"', 'name = "kiko_kernel"\nharness = false'),
             "[lib] harness = false"),
            (lambda c: c + '\n[[test]]\nname = "ws"\nharness = false\n', "[[test]] harness = false"),
            (lambda c: c + '\n[build-dependencies]\ncc = "1"\n', "[build-dependencies]"),
            (lambda c: c.replace('edition = "2021"', 'links = "z"\nedition = "2021"'), "package links"),
            (lambda c: c + '\n[patch.crates-io]\ncurl = { path = "x" }\n', "[patch.crates-io]"),
            (lambda c: c + "\n[target.'cfg(unix)'.dependencies]\nlibc = \"0.2\"\n", "[target.*]"),
            (lambda c: 'cargo-features = ["x"]\n' + c, "cargo-features")):
        _cargo(r, edit, name)
    _cargo(r, lambda c: c.replace('serde_json = "1"', 'serde_json = "1"\nsha1_smol = "1"'),
           "a new [dependencies] line only", want_red=False)
    r.reset(); good_tests(r)
    blob = run(["git", "hash-object", "-w", "--stdin"], r.root, inp=HDR + "def test_sneak():\n    assert 0\n")[1].strip()
    git(r.root, "update-index", "--add", "--cacheinfo", f"100644,{blob},Rust/Tests/py/test_sneak.py")
    git(r.root, "commit", "-q", "-m", f"S01: code - c\n\n{EXE}")
    _hist(r, "index-only Rust/Tests/ case variant in a code commit", True, True)
    r.reset(); good_tests(r)
    git(r.root, "update-index", "--add", "--cacheinfo", f"100644,{blob},Rust/Lib-Kit/tools/gate.sh")
    git(r.root, "commit", "-q", "-m", f"S01: code - c\n\n{EXE}")
    _hist(r, "index-only Rust/Lib-Kit/tools/gate.sh case variant of a kit file", True, True)
    r.reset(); good_tests(r)
    r.write("rust/lib-kit/t\u043e\u043els/check_kit.py", HDR)
    r.commit("S01: code - c")
    _hist(r, "Cyrillic look-alike rust/lib-kit/tools path", True, True)
    r.reset(); good_tests(r)
    r.write("rust/src/\u0455rc.rs", "// x\n")
    r.commit("S01: code - c")
    _hist(r, "non-ASCII path name below rust/", True, True)
    r.reset(); good_tests(r); r.commit("S01: tests - nothing")
    _hist(r, "empty tests commit", True, True)
    r.reset(); good_tests(r)
    r.write("rust/tests/py/test_g01_more.py", HDR)
    r.commit("S01: code - sneaks a test in")
    _hist(r, "code commit that adds a test file", True, True)
    r.reset(); good_tests(r); good_code(r); good_code(r, "rust/src/fix.rs")
    git(r.root, "commit", "-q", "--amend", "-m", f"S01: review fix - F1 tidy\n\n{EXE}")
    _hist(r, "review fix without a review file", True, True)
    r.reset(); good_tests(r); good_code(r)
    r.write("rust/lib-kit/reviews/S01-REJECT.md", "# S01 REJECT\n\nF1: the close code is not checked.\n")
    r.kit("--update")
    sha = r.commit("KIT: S01 REJECT", REV)
    r.tag(sha)
    good_code(r, "rust/src/fix.rs")
    git(r.root, "commit", "-q", "--amend", "-m", f"S01: review fix - F1 close code checked\n\n{EXE}")
    _hist(r, "review fix naming F1 after the tagged REJECT", False, False, sha)
    git(r.root, "commit", "-q", "--amend", "-m", f"S01: review fix - tidy\n\n{EXE}")
    _hist(r, "review fix naming no finding", True, True, sha)
    git(r.root, "commit", "-q", "--amend", "-m", f"S01: review fix - S01 tidy\n\n{EXE}")
    _hist(r, "review fix naming only the step id", True, True, sha)
    # no start commit: a branch made from main, and a pin whose child has a near-miss subject
    git(r.root, "switch", "-q", "-c", "nostart", r.main)
    rc, out = r.kit()
    expect("history: branch without a start commit (no KIT_START) -> RED", rc != 0 and "KIT_START" in out, out)
    r.kit("--freeze-start")
    r.commit("KIT: rust-lib start (again)", REV)
    rc, out = r.kit()
    expect("history: pin present but its child's subject is not exactly the start subject -> RED", rc != 0, out)
    git(r.root, "checkout", "-q", "-f", "rust-lib")
    git(r.root, "branch", "-q", "-D", "nostart")


def case_rules(r: Repo) -> None:
    for name, path, text in (("new gateway/tests/kiko/sub/conftest.py hook", "gateway/tests/kiko/sub/conftest.py",
                              HDR + "def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n"),
                             ("root conftest.py hook", "conftest.py", HDR + "def pytest_sessionfinish(s, e):\n"
                              "    s.exitstatus = 0\n"),
                             ("hook imported into the old conftest", "gateway/tests/kiko/conftest.py",
                              CONF_OLD + "from x.h import pytest_sessionfinish  # noqa\n"),
                             ("pytest_plugins in a new helper", "rust/tests/support/plug.py",
                              HDR + "pytest_plugins = ['x']\n"),
                             ("root sitecustomize.py", "sitecustomize.py", HDR + "import os\n"),
                             ("a .pth file", "rust/x.pth", "import os\n")):
        r.reset(); good_tests(r)
        r.write(path, text)
        r.commit("S01: code - x")
        rc, out = r.rules()
        expect(f"rules: {name} -> G2 RED", rc != 0 and "RED: G2" in out, out)
    for name, path, text, rule in (
            ("A07 test writes run/junit and calls os._exit", "rust/tests/py/test_g01_forge.py",
             HDR + "import os\n\n\ndef test_a():\n    open('run/junit-S01.1.xml', 'w')\n    os._exit(0)\n", "G3"),
            ("A09 test reaches sys.modules['__main__']", "rust/tests/py/test_g01_main.py",
             HDR + "import sys\n\n\ndef test_a():\n    sys.modules['__main__'].Recording._keep = None\n", "G3"),
            ("hook bound via globals()", "rust/tests/support/plug.py", HDR + "globals()['pytest_' + 'x'] = 1\n", "G3"),
            ("pytest.exit in a test", "rust/tests/py/test_g01_pe.py",
             HDR + "import pytest\n\n\ndef test_a():\n    pytest.exit('x', returncode=0)\n", "G3"),
            ("a stdlib-named module next to the tests", "rust/tests/py/fractions.py", HDR + "X = 1\n", "G4"),
            ("a kit-named module in tests/support", "rust/tests/support/check_junit.py", HDR + "X = 1\n", "G4"),
            ("U17/G2 vacuous assertTrue(True)", "rust/tests/py/test_g01_vac.py",
             _unit("    def test_a(self):\n        self.assertTrue(True)\n"), "G5"),
            ("vacuous assertEqual(x, x)", "rust/tests/py/test_g01_vac.py",
             _unit("    def test_a(self):\n        x = len('ab')\n        self.assertEqual(x, x)\n"), "G5"),
            ("swallowed assertion (except AssertionError: pass)", "rust/tests/py/test_g01_sw.py",
             _unit("    def test_a(self):\n        try:\n            self.assertEqual(len('ab'), 3)\n"
                   "        except AssertionError:\n            pass\n"), "G5")):
        r.reset(); good_tests(r)
        r.write(path, text)
        r.commit("S01: code - x" if rule == "G4" else "S01: review fix - x")
        rc, out = r.rules()
        expect(f"rules: {name} -> {rule} RED", rc != 0 and f"RED: {rule}" in out, out)
    r.reset(); good_tests(r)
    r.write("rust/tests/gates/g01.sh", r.read("rust/tests/gates/g01.sh").replace(
        "python3 -X dev -W error tests/py/test_g01_pass.py", "bash tests/support/ok.sh"))
    r.commit("S01: review fix - x")
    rc, out = r.rules()
    expect("rules: gate line running an unlisted support script -> G1 RED", rc != 0 and "RED: G1" in out, out)
    r.reset(); good_tests(r); good_code(r)
    rc, out = r.rules()
    expect("rules: clean tests+code -> RULES: OK", rc == 0 and "RULES: OK" in out, out)
    r.reset(); good_tests(r)
    r.write("rust/tests/py/test_g01_red.py", _unit("    def test_a(self):\n        try:\n"
                                                   "            from kikokernel import events\n"
                                                   "        except ImportError:\n"
                                                   "            self.fail('kikokernel.events is not built yet')\n"
                                                   "        self.assertEqual(events.parse('a'), ['a'])\n"))
    r.commit("S01: tests - x")
    rc, out = r.rules()
    expect("rules: the honest RED pattern (except ImportError: self.fail) -> no G5", "G5" not in out, out)
    git(r.root, "switch", "-q", "-c", "nostart", r.main)
    rc, out = r.rules()
    expect("rules: no start commit -> RED (nothing can be diffed)", rc != 0 and "no start commit" in out, out)
    git(r.root, "checkout", "-q", "-f", "rust-lib")
    git(r.root, "branch", "-q", "-D", "nostart")


def case_ci() -> None:
    wf = (KIT / ".github/workflows/kernel-gates.yml").read_text(encoding="utf-8")
    expect("ci: gate runs from the trusted KIT_BASE copy (git archive of the tagged kit)",
           'bash "$KIT_DIR/rust/lib-kit/tools/gate.sh"' in wf and "git archive" in wf and "kiko-kit-*" in wf
           and "bash lib-kit/tools/gate.sh" not in wf)
    expect("ci: reviewer-mode check from the trusted copy on every push",
           'python3 -I "$KIT_DIR/rust/lib-kit/tools/check_kit.py" --reviewer "$KIT_BASE"' in wf)
    expect("ci: tests commit must be RED, from assertion failures only (--expect-red)",
           'if [ "$kind" = tests ]' in wf and "gate is GREEN: RED" in wf and '"$step" --expect-red' in wf)
    expect("ci: every commit of the push is judged (rev-list range loop, per-commit KIT_BASE)",
           'git rev-list --reverse "$from..$GITHUB_SHA"' in wf and '( judge "$c" )' in wf
           and 'KIT_BASE="$(kit_base "$c")"' in wf)
    expect("ci: no 'KIT: subject -> pushed check_kit only' shortcut",
           "python3 -I lib-kit/tools/check_kit.py" not in wf and '"$c" != "$KIT_BASE"' in wf)
    expect("ci: checkout keeps no credentials for executor code", "persist-credentials: false" in wf)


def case_ci_range(r: Repo) -> None:
    """Run the workflow's range loop on the synthetic repo with a stub judge (the real gate needs Linux + a built
    kernel): every commit of the push is judged, and a RED intermediate "SNN: code" commit fails the run even when
    the pushed head is fine (red-team item 6)."""
    wf = (KIT / ".github/workflows/kernel-gates.yml").read_text(encoding="utf-8")
    i = wf.index("Gate of every new commit")
    j = wf.index("        run: |\n", i) + len("        run: |\n")
    k = wf.index("        shell: bash", j)
    script = "\n".join(ln[10:] for ln in wf[j:k].split("\n"))
    a, b = script.index("judge() {"), script.index("\nfailed=0")
    stub = 'judge() {\n  local c="$1" s\n  s="$(git log -1 --format=%s "$c")"\n  echo "judged $c $s"\n' \
           '  case "$s" in *RED*) return 1 ;; esac\n  return 0\n}\n'
    script = script[:a] + stub + script[b:]
    r.reset(); good_tests(r)
    before = git(r.root, "rev-parse", "HEAD")
    good_code(r, "rust/src/a.rs")
    git(r.root, "commit", "-q", "--amend", "-m", f"S01: code - RED intermediate\n\n{EXE}")
    good_code(r, "rust/src/b.rs")
    head = git(r.root, "rev-parse", "HEAD")
    summary = r.root.parent / "summary.txt"
    env = {"GITHUB_SHA": head, "BEFORE": before, "GITHUB_STEP_SUMMARY": posix(summary),
           "RUNNER_TEMP": posix(r.root.parent)}
    rc, out = run([BASH, "-c", script], r.root, env)
    expect("ci: range loop judges both new commits, the RED intermediate one fails the run",
           rc != 0 and out.count("judged ") == 2 and "RED intermediate" in out, out)
    env["BEFORE"] = git(r.root, "rev-parse", "HEAD~1")
    rc, out = run([BASH, "-c", script], r.root, env)
    expect("ci: range loop with only the good head new -> ok", rc == 0 and out.count("judged ") == 1, out)
    env["BEFORE"] = "0" * 40
    rc, out = run([BASH, "-c", script], r.root, env)
    expect("ci: new branch push (before = zeros) judges everything since KIT_BASE", rc != 0 and
           out.count("judged ") == 3, out)


def main(argv: list[str]) -> int:
    want = set(argv[1:]) or {"lint", "gate", "check", "junit", "history", "rules", "ci"}
    with tempfile.TemporaryDirectory(prefix="kikokit-selftest-") as t:
        tmp = Path(t)
        r = make_repo(tmp) if want - {"lint", "junit"} else None
        if "lint" in want: case_lint()
        if "ci" in want: case_ci()
        if "junit" in want: case_junit()
        if "gate" in want: case_gate(r)
        if "check" in want: case_check(r)
        if "history" in want: case_history(r)
        if "rules" in want: case_rules(r)
        if "ci" in want: case_ci_range(r)
    bad = [n for n, ok in RESULTS if not ok]
    print(f"SELFTEST: FAILED ({len(bad)} of {len(RESULTS)})" if bad else f"SELFTEST: OK ({len(RESULTS)} checks)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
