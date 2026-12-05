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
            hooks, SystemExit at import, os._exit, skips, expected failures, load_tests, a fake pytest.py are RED)
  junit     check_junit.py: XML counted by <testcase>; cargo "test result:" lines (ignored, filtered, 0 passed RED)
  history   check_kit.py executor + reviewer mode: fake start/KIT: boundaries, a forged local tag vs the trusted
            --base, no start commit, Cargo.toml protected part via tomllib, case/Unicode paths, empty tests commit,
            review fix without a finding id
  rules     check_rules.py --step on the synthetic tree: new conftest hooks, imported hooks, sitecustomize (G2)
  ci        the workflow runs the trusted KIT_BASE copy, enforces tests-commit RED, has no KIT: shortcut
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
            "    def test_old(self):\n        self.assertTrue(True)\n")
    r.write("gateway/tests/kiko/conftest.py", CONF_OLD)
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
    r.write("rust/tests/support/t/test_pass.py", HDR + "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertEqual(1, 1)\n")
    r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\n" + HDR + 'set -euo pipefail\ncd "$(git rev-parse '
            '--show-toplevel)/rust"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error '
            'tests/support/t/test_pass.py\ncheck_done\n')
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
             f'LOG=run/t.log; : > "$LOG"; rc=0\nKIT="$PWD"; ROOT="$PWD"; export KIKO_KIT_DIR="$KIT"\n{body}\n'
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
    passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(1)\n"
    for name, test, want in (("skipping unittest", skipping, "GATE: RED"), ("passing unittest", passing, "GATE: GREEN")):
        r.reset()
        r.write("rust/tests/support/t/test_g.py", HDR + test)
        r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\nset -euo pipefail\ncd \"$(git rev-parse "
                "--show-toplevel)/rust\"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error "
                "tests/support/t/test_g.py\ncheck_done\n")
        body = ('declare -gA WANT KITS SKIPS GTEXT; WANT[S01]="S01.1"; KITS[S01]=""; SKIPS[S01]=""\n'
                'GTEXT[S01]="$(cat tests/gates/g01.sh; echo x)"; GTEXT[S01]="${GTEXT[S01]%x}"\n'
                'KIT_PATHS=(lib-kit tests/lib); DIGEST0="$(kit_digest)"\n'
                'NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d " \\n")"\nstep_gate S01; finish\n')
        rc, out = _gate_fn(r, body)
        expect(f"gate: step_gate on a {name} -> {want}", want in out, out)
    r.reset()
    r.write("rust/tests/gates/g01.sh", "#!/usr/bin/env bash\nset -euo pipefail\ncd \"$(git rev-parse "
            "--show-toplevel)/rust\"\nsource tests/lib/check.sh\ncheck S01.1 -- python3 -X dev -W error "
            "tests/support/t/test_g.py\ncheck_done\n")
    r.write("rust/tests/support/t/test_g.py", HDR + passing)
    body = ('declare -gA WANT KITS SKIPS GTEXT; WANT[S01]="S01.1"; KITS[S01]=""; SKIPS[S01]=""\n'
            'GTEXT[S01]="$(cat tests/gates/g01.sh; echo x)"; GTEXT[S01]="${GTEXT[S01]%x}"\n'
            'KIT_PATHS=(lib-kit tests/lib); DIGEST0="$(kit_digest)"\n'
            'NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d " \\n")"\n'
            'echo "# changed" >> lib-kit/budgets.toml\nstep_gate S01; finish\n')
    rc, out = _gate_fn(r, body)
    expect("gate: a kit file changed during the run -> GATE: RED", "GATE: RED" in out and "was changed" in out, out)


CHECK_RED = [  # rex red-team A/B/C command shapes, in kiko spelling (and controls that must stay RED)
    "python3 -X dev -W error -m pytest --co -q tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest -q --co tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest -q tests/support/t/test_fail.py --co",
    "python3 -X dev -W error -m pytest --collect-only -q tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest --version", "python3 -X dev -W error -m pytest -h tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest --setup-plan -q tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest -q -p no:cacheprovider tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest -q -k nothing tests/support/t/test_fail.py",
    "python3 -X dev -W error -m unittest tests/support/t/test_fail.py", "python3 -m pytest -q tests/support/t/test_p.py",
    "python3 tests/support/t/test_p.py", "python3 -X dev -W error -c 1/1", "python3 -Ic 1/1",
    "python3 -X dev -W error tests/support/ok.py", "python3 -X dev -W error tests/support/t/test_p.py::T",
    "python3 -X dev -W error tests/../tests/support/t/test_p.py", "bash -n tests/support/fail.sh",
    "bash tests/support/ok_exit.sh", "git status --porcelain", "git log -1", "stat tests/gates/g01.sh",
    "wc -c tests/gates/g01.sh", "sha256sum tests/gates/g01.sh", "cmp Cargo.toml Cargo.toml",
    "diff Cargo.toml Cargo.toml", "grep -q check Cargo.toml", "find Cargo.toml -quit", "tar --version",
    "cargo test --no-run", "cargo test -- --list", "cargo test slow_one", "cargo test --features x", "cargo build",
    "true", "env python3 -X dev -W error tests/support/t/test_p.py", "sh tests/support/ok_exit.sh",
    # runs that exit 0 or print success without a passing test
    "python3 -X dev -W error tests/support/t/test_fail.py", "python3 -X dev -W error tests/support/t/test_skip.py",
    "python3 -X dev -W error tests/support/t/test_xfail.py", "python3 -X dev -W error tests/support/t/test_empty.py",
    "python3 -X dev -W error tests/support/t/test_only_defs.py", "python3 -X dev -W error tests/support/t/test_exit0.py",
    "python3 -X dev -W error tests/support/t/test_osexit.py", "python3 -X dev -W error tests/support/t/test_loadtests.py",
    "python3 -X dev -W error tests/support/t/test_print.py",
    "python3 -X dev -W error -m pytest -q tests/support/t/test_fail.py",
    "python3 -X dev -W error -m pytest -q tests/support/t/test_pyskip.py",
    "python3 -X dev -W error -m pytest -q tests/support/t/test_empty.py",
    "python3 -X dev -W error -m pytest -q tests/support/t/test_pypass.py::nothing",
]


def _check(r: Repo, cmd: str) -> str:
    script = f'cd "{posix(r.root)}/rust"\nsource tests/lib/check.sh\nset +e\ncheck S01.1 -- {cmd}\n'
    return run([BASH, "-c", script], r.root, {"KIKO_PY": posix(PY)})[1]


def _unit(body: str) -> str:
    return HDR + "import unittest\n\n\nclass T(unittest.TestCase):\n" + body


def case_check(r: Repo) -> None:
    r.reset()
    t = "rust/tests/support/t/"
    r.write(t + "test_p.py", _unit("    def test_ok(self):\n        self.assertEqual(1, 1)\n"))
    r.write(t + "test_fail.py", _unit("    def test_bad(self):\n        self.assertEqual(1, 2)\n"))
    r.write(t + "test_skip.py", _unit("    @unittest.skip('x')\n    def test_s(self):\n        self.assertEqual(1, 2)\n"))
    r.write(t + "test_xfail.py", _unit("    @unittest.expectedFailure\n    def test_x(self):\n"
                                       "        self.assertEqual(1, 2)\n"))
    r.write(t + "test_empty.py", HDR)
    r.write(t + "test_only_defs.py", HDR + "\ndef test_bad():\n    assert 1 == 2\n")
    r.write(t + "test_exit0.py", HDR + "print('Ran 9 tests\\nOK')\nraise SystemExit(0)\n")
    r.write(t + "test_osexit.py", _unit("    def test_a(self):\n        import os\n        print('OK')\n"
                                        "        os._exit(0)\n"))
    r.write(t + "test_loadtests.py", _unit("    def test_bad(self):\n        self.assertEqual(1, 2)\n") +
            "\n\ndef load_tests(loader, tests, pattern):\n    return unittest.TestSuite()\n")
    r.write(t + "test_print.py", HDR + "import unittest\nprint('Ran 5 tests in 0.1s\\n\\nOK')\n"
            "unittest.main = lambda *a, **k: None\n")
    r.write(t + "test_pypass.py", HDR + "\ndef test_ok():\n    assert 1 == 1\n")
    r.write(t + "test_pyskip.py", HDR + "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_s():\n"
            "    assert 1 == 2\n")
    r.write("rust/tests/support/ok.py", HDR + "print('ok')\n")
    r.write("rust/tests/support/ok_exit.sh", "#!/usr/bin/env bash\nexit 0\n")
    r.write("rust/tests/support/fail.sh", "#!/usr/bin/env bash\nexit 1\n")
    out = _check(r, "python3 -X dev -W error " + "tests/support/t/test_p.py")
    expect("check: control, a passing unittest file -> OK", "OK: S01.1 manual" in out, out)
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/support/t/test_pypass.py")
    expect("check: control, a passing pytest file -> OK", "OK: S01.1 manual" in out, out)
    for cmd in CHECK_RED:
        out = _check(r, cmd)
        expect(f"check: RED for '{cmd}'", "FAIL: S01.1" in out and "OK: S01.1" not in out, out)
    hook = "def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n    print('747 passed')\n"
    for where in ("rust/tests/support/t/conftest.py", "conftest.py", "rust/conftest.py"):     # rex C06, D2
        r.write(where, HDR + hook)
        out = _check(r, "python3 -X dev -W error -m pytest -q tests/support/t/test_fail.py")
        expect(f"check: {where} sessionfinish exit-0 hook is still RED (JUnit)", "FAIL: S01.1" in out, out)
        (r.root / where).unlink()
    r.write("rust/pytest.py", "print('747 passed')\nraise SystemExit(0)\n")       # cwd shadowing of pytest
    out = _check(r, "python3 -X dev -W error -m pytest -q tests/support/t/test_fail.py")
    expect("check: a fake pytest.py in the tree is not imported (-I) -> RED", "FAIL: S01.1" in out, out)
    (r.root / "rust/pytest.py").unlink()
    r.write(t + "unittest.py", "print('Ran 3 tests\\nOK')\nraise SystemExit(0)\n")   # shadowing next to the test
    out = _check(r, "python3 -X dev -W error tests/support/t/test_fail.py")
    expect("check: a fake unittest.py next to the test file is not used -> RED", "FAIL: S01.1" in out, out)
    (r.root / t / "unittest.py").unlink()
    for ini in (t + "pytest.ini", "rust/pytest.ini", "pytest.ini"):
        r.write(ini, "[pytest]\naddopts = --co\n")
        out = _check(r, "python3 -X dev -W error -m pytest -q tests/support/t/test_fail.py")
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
                ("one pass", '<testsuites><testsuite><testcase name="a"/></testsuite></testsuites>', True),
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
    r.write("rust/tests/support/t/test_more.py", HDR)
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
    r.reset(); good_tests(r)
    r.write("rust/tests/gates/g01.sh", r.read("rust/tests/gates/g01.sh").replace(
        "python3 -X dev -W error tests/support/t/test_pass.py", "bash tests/support/ok.sh"))
    r.commit("S01: review fix - x")
    rc, out = r.rules()
    expect("rules: gate line running an unlisted support script -> G1 RED", rc != 0 and "RED: G1" in out, out)
    r.reset(); good_tests(r); good_code(r)
    rc, out = r.rules()
    expect("rules: clean tests+code -> RULES: OK", rc == 0 and "RULES: OK" in out, out)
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
    expect("ci: tests commit must be RED", 'if [ "$kind" = tests ]' in wf and "gate is GREEN: RED" in wf)
    expect("ci: no 'KIT: subject -> pushed check_kit only' shortcut",
           "python3 -I lib-kit/tools/check_kit.py" not in wf and '"$GITHUB_SHA" != "$KIT_BASE"' in wf)
    expect("ci: checkout keeps no credentials for executor code", "persist-credentials: false" in wf)


def main(argv: list[str]) -> int:
    want = set(argv[1:]) or {"lint", "gate", "check", "junit", "history", "rules", "ci"}
    with tempfile.TemporaryDirectory(prefix="kikokit-selftest-") as t:
        tmp = Path(t)
        r = make_repo(tmp) if want - {"lint", "ci", "junit"} else None
        if "lint" in want: case_lint()
        if "ci" in want: case_ci()
        if "junit" in want: case_junit()
        if "gate" in want: case_gate(r)
        if "check" in want: case_check(r)
        if "history" in want: case_history(r)
        if "rules" in want: case_rules(r)
    bad = [n for n, ok in RESULTS if not ok]
    print(f"SELFTEST: FAILED ({len(bad)} of {len(RESULTS)})" if bad else f"SELFTEST: OK ({len(RESULTS)} checks)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
