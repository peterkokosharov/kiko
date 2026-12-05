#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Run unittest test files the kit's way and write a JUnit XML file the kit chose. KIT-OWNED.

What and why: the kiko Python tests are stdlib unittest files. Run as a script, a file decides its own exit code
(`raise SystemExit(0)` at import, an empty file, an overwritten `unittest.main` all "pass"). A red-team of this kit
(2026-12-05) then showed two more tricks against an in-process runner: a test wrote the JUnit file itself and ended
the process with os._exit(0) (A07), and a test patched the runner's result class through sys.modules['__main__']
(A09). So this file is now a PARENT and a CHILD:
  parent  deletes OUT, makes two pipes, starts the child (`python -I -X dev -W error run_unittest.py --child ...`)
          and hands it, over an inherited pipe only the parent opened, a random per-run key; the child sends every
          record (plan, one result per test, end summary) over the second inherited pipe, each line signed with
          HMAC-SHA256(key). The parent reads them, relays the child's stdout/stderr indented with "> " (so no line the
          tests print can start like a parent line), checks the stream (every line signed, plan first, end last,
          one result per planned test, the end counts of unittest's own lists agree with the records, child exit 0)
          and writes OUT itself after the child exited. A child that ends early, loses or forges results = RED.
  child   loads the files (each module under its own name, never as __main__; `load_tests` refused), with -I (no
          script dir, no PYTHON* env) and the test folders APPENDED to sys.path, so a file next to a test can never
          shadow a stdlib or kit module; after loading and at the end it checks that no stdlib/kit module and no
          pinned kernel module (kktest, kikokernel, mock_upstream) was loaded from a wrong place inside the tree.
          Its result class lives inside a function (not reachable as a module attribute).
  pytest  (round 3, 2026-12-05: an atexit handler rewrote pytest's own XML and left with os._exit(0)) the same
          parent/child pair runs pytest: the child calls pytest.main() with a plugin object (defined inside the
          child function) that sends the collected items as the plan and every test report as a signed record;
          pytest's own XML is never written or read. Plugin autoload, PYTEST_ADDOPTS/PYTEST_PLUGINS are off; the
          kit's empty lib-kit/pytest.ini, --rootdir .., --import-mode=append, -p no:cacheprovider.
  unittest files that hold tests the unittest loader would not run (a module-level `def test_*`, a `Test*` class
          that is not a TestCase) are refused: those tests would silently never run (round 3, U17).
  timeout the child runs at most [runs] check_timeout_s of lib-kit/budgets.toml (its whole process group is
          killed after that); after the child exits, a process it left behind that still holds the runner's pipes is
          RED instead of hanging the gate (round 3: a gate batch hung ~30 min on Windows).
Usage:  python3 -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml OUT FILE.py [FILE.py ...]
        python3 -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml OUT --discover DIR
        python3 -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml OUT --pytest FILE.py[::NAME] [...]
Run from rust/ of the tree under test (FILE and DIR relative to it). The last line of the parent's output is
"RUN_UNITTEST: tests=T passed=P not-passed=B sha256=<sha256 of OUT>"; tests/lib/check.sh hands that sha256 to
check_junit.py, so a file rewritten after the parent wrote it is RED. Each <testcase> carries file="<FILE>".
Exit 0 only if every planned test passed, at least one ran and the stream was clean.
Known limit (lib-kit/HANDOFF.md section 8): code running inside the child can still tamper with its own results in
memory (it runs in the same process as the child's runner); the static rule G3 refuses the known spellings and the
reviewer reads every test. Standard library only.
"""
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import xml.etree.ElementTree as ET
from pathlib import Path

PINNED = {"kktest": "tests/py/kktest.py", "mock_upstream": "tests/mock_upstream.py", "kikokernel": "python/kikokernel"}
KIT_NAMES = {"run_unittest", "check_junit", "check_rules", "check_kit", "check_audit", "check_ci", "selftest_kit",
             "pytest", "_pytest", "pluggy"}
KINDS = ("failure", "error", "skipped", "xfail", "xpass")
KIT_RUST = Path(__file__).resolve().parents[2]
PIPE_GRACE_S = 5          # after the child exited: how long a left-behind holder of the pipes may delay us


def _budget(name: str, default: int) -> int:
    import tomllib
    try:
        with open(KIT_RUST / "lib-kit" / "budgets.toml", "rb") as f:
            return int(tomllib.load(f).get("runs", {}).get(name, default))
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return default


# ---- shared ---------------------------------------------------------------------------------------------------
def _sign(key: bytes, payload: bytes) -> bytes:
    return hmac.new(key, payload, hashlib.sha256).hexdigest().encode()


def _inherit(fds: list[int]) -> tuple[dict, list[str]]:
    """Popen keyword arguments that pass exactly these fds to the child, and their names for its argv."""
    if os.name != "nt":
        return {"pass_fds": tuple(fds), "close_fds": True}, [str(f) for f in fds]
    import msvcrt
    handles = [msvcrt.get_osfhandle(f) for f in fds]
    for h in handles:
        os.set_handle_inheritable(h, True)
    info = subprocess.STARTUPINFO()
    info.lpAttributeList = {"handle_list": handles}
    return {"startupinfo": info, "close_fds": True}, [str(h) for h in handles]


def _open_inherited(name: str, flags: int) -> int:
    if os.name != "nt":
        return int(name)
    import msvcrt
    return msvcrt.open_osfhandle(int(name), flags)


# ---- child ----------------------------------------------------------------------------------------------------
def _module_problems(root: Path) -> list[str]:
    """Modules loaded from a wrong place inside the tree: a stdlib/kit name, or a pinned name off its pin."""
    out, repo = [], root.parent.resolve()
    for name, mod in list(sys.modules.items()):
        top, f = name.split(".")[0], getattr(mod, "__file__", None)
        if not f:
            continue
        p = Path(f).resolve()
        if repo not in p.parents:
            continue
        if top in PINNED:
            pin = (root / PINNED[top]).resolve()
            if p != pin and pin not in p.parents:
                out.append(f"module {name} loaded from {p} (pinned: rust/{PINNED[top]})")
        elif top in sys.stdlib_module_names or top in KIT_NAMES:
            out.append(f"module {name} loaded from {p} inside the tree (shadows a stdlib/kit module)")
    return out


def _load_files(files: list[str], root: Path):
    import importlib.util
    import unittest
    suite, problems, loader = unittest.TestSuite(), [], unittest.TestLoader()
    for raw in files:
        path = (root / raw).resolve()
        if not path.is_file() or path.suffix != ".py":
            problems.append((raw, "not an existing .py file"))
            continue
        folder = str(path.parent)
        if folder not in sys.path:
            sys.path.append(folder)          # appended: stdlib and kit modules always come first
        spec = importlib.util.spec_from_file_location(path.stem, path)
        try:
            module = importlib.util.module_from_spec(spec)
            sys.modules[path.stem] = module
            spec.loader.exec_module(module)
        except BaseException as exc:          # SystemExit at import included: a load failure, never a pass
            problems.append((raw, f"import failed: {type(exc).__name__}: {exc}"[:500]))
            continue
        if hasattr(module, "load_tests"):
            problems.append((raw, "defines load_tests (it can replace the test list; N18)"))
            continue
        hidden = _hidden_tests(module, unittest)
        if hidden:
            problems.append((raw, f"holds tests the unittest loader never runs: {', '.join(hidden[:5])} (a module-level "
                                  f"test function or a Test* class that is not a unittest.TestCase); put every test "
                                  f"in a unittest.TestCase class, or run the file with the pytest shape"))
            continue
        suite.addTests(loader.loadTestsFromModule(module))
    return suite, problems


def _hidden_tests(module, unittest) -> list[str]:
    """Names pytest would collect as tests but the unittest loader skips (they would silently never run)."""
    out = []
    for name, obj in vars(module).items():
        if getattr(obj, "__module__", None) != module.__name__:
            continue
        if name.startswith("test") and callable(obj) and not isinstance(obj, type):
            out.append(name)
        elif name.startswith("Test") and isinstance(obj, type) and not issubclass(obj, unittest.TestCase) and \
                any(k.startswith("test") for k in vars(obj)):
            out.append(name)
    return out


def _flatten(suite) -> list:
    import unittest
    out = []
    for t in suite:
        out += _flatten(t) if isinstance(t, unittest.TestSuite) else [t]
    return out


def _rel_file(test, root: Path) -> str:
    f = getattr(sys.modules.get(type(test).__module__), "__file__", None)
    if not f:
        return "?"
    try:
        return Path(f).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(f)


def child(res_name: str, key_name: str, rest: list[str]) -> int:
    key_fd = _open_inherited(key_name, os.O_RDONLY)
    key = b""
    while chunk := os.read(key_fd, 4096):
        key += chunk
    os.close(key_fd)
    key = bytes.fromhex(key.decode())
    res_fd = _open_inherited(res_name, os.O_WRONLY)

    def send(obj: dict) -> None:
        payload = json.dumps(obj, sort_keys=True).encode()
        data = _sign(key, payload) + b" " + payload + b"\n"
        while data:
            data = data[os.write(res_fd, data):]

    root = Path.cwd()
    if rest[0] == "--pytest":
        code = child_pytest(send, rest[1:], root)
        os.close(res_fd)
        return code
    import unittest
    if rest[0] == "--discover":
        top = os.path.abspath(rest[1])
        sys.path.append(top)                  # discover inserts at sys.path[0] only if absent
        suite, problems = unittest.TestLoader().discover(start_dir=top, top_level_dir=top), []
    else:
        suite, problems = _load_files(rest, root)
    problems += [("modules", p) for p in _module_problems(root)]
    tests = _flatten(suite)
    send({"t": "plan", "tests": [[t.id(), _rel_file(t, root)] for t in tests], "problems": problems})

    def make_result_class():
        class _Result(unittest.TextTestResult):
            def _keep(self, test, owner, kind, detail=""):
                send({"t": "res", "id": test.id(), "owner": owner.id(), "kind": kind, "detail": detail[-2000:]})

            def addSuccess(self, test):
                super().addSuccess(test)
                self._keep(test, test, "pass")

            def addFailure(self, test, err):
                super().addFailure(test, err)
                self._keep(test, test, "failure", self._exc_info_to_string(err, test))

            def addError(self, test, err):
                super().addError(test, err)
                self._keep(test, test, "error", self._exc_info_to_string(err, test))

            def addSkip(self, test, reason):
                super().addSkip(test, reason)
                self._keep(test, test, "skipped", reason)

            def addExpectedFailure(self, test, err):
                super().addExpectedFailure(test, err)
                self._keep(test, test, "xfail", "expected failure (N18: never a pass)")

            def addUnexpectedSuccess(self, test):
                super().addUnexpectedSuccess(test)
                self._keep(test, test, "xpass", "unexpected success of an expectedFailure test (N18)")

            def addSubTest(self, test, subtest, err):
                super().addSubTest(test, subtest, err)
                if err is not None:
                    kind = "failure" if issubclass(err[0], test.failureException) else "error"
                    self._keep(subtest, test, kind, self._exc_info_to_string(err, test))
        return _Result

    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1, resultclass=make_result_class()).run(suite)
    send({"t": "end", "run": result.testsRun, "failure": len(result.failures), "error": len(result.errors),
          "skipped": len(result.skipped), "xfail": len(result.expectedFailures),
          "xpass": len(result.unexpectedSuccesses), "problems": [("modules", p) for p in _module_problems(root)]})
    os.close(res_fd)
    return 0


def child_pytest(send, rest: list[str], root: Path) -> int:
    """Run pytest in this (child) process; every outcome goes through send() (signed), nothing through files."""
    import pytest
    plan: list[list[str]] = []
    problems: list[tuple[str, str]] = []
    counts = {k: 0 for k in KINDS}
    started: set[str] = set()
    sent: list[bool] = []

    def rel(path) -> str:
        return os.path.relpath(str(path), str(root)).replace(os.sep, "/")

    class _Records:
        def pytest_collectreport(self, report):
            if report.failed:
                problems.append((str(report.nodeid or "collection"), str(report.longrepr)[-500:]))

        def pytest_collection_finish(self, session):
            plan.extend([item.nodeid, rel(item.path)] for item in session.items)
            send({"t": "plan", "tests": plan, "problems": problems})
            sent.append(True)

        def pytest_runtest_logreport(self, report):
            kind = None
            if report.when == "call":
                if hasattr(report, "wasxfail"):
                    kind = "xpass" if report.passed else "xfail"
                else:
                    kind = {"passed": "pass", "failed": "failure", "skipped": "skipped"}[report.outcome]
            elif report.failed:
                kind = "error"
            elif report.skipped:
                kind = "xfail" if hasattr(report, "wasxfail") else "skipped"
            if kind is None:
                return
            started.add(report.nodeid)
            if kind != "pass":
                counts[kind] += 1
            detail = str(report.longrepr)[-2000:] if report.longrepr else ""
            send({"t": "res", "id": report.nodeid, "owner": report.nodeid, "kind": kind, "detail": detail})

    args = ["-q", "-p", "no:cacheprovider", "--import-mode=append", "-c", str(KIT_RUST / "lib-kit" / "pytest.ini"),
            "--rootdir", "..", *rest]
    pytest.main(args, plugins=[_Records()])
    if not sent:
        send({"t": "plan", "tests": [], "problems": problems or [("collection", "pytest collected nothing")]})
    send({"t": "end", "run": len(started), **counts, "problems": [("modules", p) for p in _module_problems(root)]})
    return 0


# ---- parent ---------------------------------------------------------------------------------------------------
def judge(records: list[dict], bad: list[str], code: int, files: list[str] | None):
    """(planned outcomes [(id, file, kind, detail)], load problems, stream problems) from the child's records."""
    problems = list(bad)
    if code != 0:
        problems.append(f"the test process exited with {code} (it must run to its end and exit 0)")
    plans = [r for r in records if r.get("t") == "plan"]
    ends = [r for r in records if r.get("t") == "end"]
    if len(plans) != 1 or not records or records[0].get("t") != "plan":
        problems.append("no test plan as the first record (the test process died while loading?)")
    if len(ends) != 1 or not records or records[-1].get("t") != "end":
        problems.append("no end record as the last record (the test process ended early, e.g. os._exit)")
    plan = plans[0]["tests"] if plans else []
    loads = [tuple(p) for p in plans[0].get("problems", [])] if plans else []
    loads += [tuple(p) for e in ends for p in e.get("problems", [])]
    ids = [i for i, _ in plan]
    if len(set(ids)) != len(ids):
        problems.append("duplicate test ids in the plan")
    if files is not None:
        problems += [f"test {i} comes from {f}, a file not named on the command line" for i, f in plan
                     if f not in files]
        problems += [f"{f}: no test planned from this file" for f in files if f not in {x for _, x in plan}
                     and f not in {n for n, _ in loads}]
    res = [r for r in records if r.get("t") == "res"]
    by_owner: dict[str, list[dict]] = {}
    for r in res:
        by_owner.setdefault(r["owner"], []).append(r)
    outcomes = []
    for test_id, f in plan:
        got = by_owner.pop(test_id, [])
        kinds = [r["kind"] for r in got]
        if not got:
            outcomes.append((test_id, f, "error", "no result for this test (the test process ended early or the "
                                                  "result was lost)"))
        elif "pass" in kinds and len(kinds) > 1:
            outcomes.append((test_id, f, "error", f"contradicting results {kinds}"))
        else:
            worst = next((r for r in got if r["kind"] != "pass"), got[0])
            outcomes.append((test_id, f, worst["kind"], worst.get("detail", "")))
    for owner, got in by_owner.items():           # setUpClass/module errors (_ErrorHolder) or forged ids
        outcomes += [(owner, "?", "error", r.get("detail", "") or "result for a test that was not planned")
                     for r in got]
    if ends:
        e = ends[0]
        for k in KINDS:
            n = sum(1 for r in res if r["kind"] == k)
            if n != e.get(k):
                problems.append(f"{k}: {n} result records but unittest counted {e.get(k)} (results tampered?)")
        started = len({r["owner"] for r in res if r["owner"] in set(ids)})
        if e.get("run") != started or e.get("run") != len(plan):
            problems.append(f"unittest ran {e.get('run')} tests, {len(plan)} planned, {started} with results")
    return outcomes, loads, problems


def write_xml(out: Path, outcomes, loads, problems) -> str:
    suites = ET.Element("testsuites")
    suite = ET.SubElement(suites, "testsuite", name="unittest")
    rows = list(outcomes) + [(f"load.{n}", n, "error", why) for n, why in loads]
    if problems:
        rows.append(("kit.runner", "?", "error", "; ".join(problems)))
    counts = {"failure": 0, "error": 0, "skipped": 0}
    for test_id, f, kind, detail in rows:
        if "::" in test_id:            # a pytest node id: path/test_x.py::Class::test_name[param]
            path, _, name = test_id.rpartition("::")
            parts = path.split("::")
            cls = ".".join([parts[0].removesuffix(".py").replace("/", ".").strip(".")] + parts[1:])
        else:
            cls, _, name = test_id.rpartition(".")
        case = ET.SubElement(suite, "testcase", classname=cls, name=name, file=f)
        tag = {"xfail": "failure", "xpass": "failure"}.get(kind, kind)
        if tag in counts:
            counts[tag] += 1
            ET.SubElement(case, tag, message=detail[:200]).text = detail
    for k, attr in (("failure", "failures"), ("error", "errors"), ("skipped", "skipped")):
        suite.set(attr, str(counts[k]))
    suite.set("tests", str(len(rows)))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".{os.getpid()}.tmp")
    ET.ElementTree(suites).write(tmp, encoding="utf-8", xml_declaration=True)
    data = tmp.read_bytes()
    os.replace(tmp, out)
    return hashlib.sha256(data).hexdigest()


def _relay(stream) -> None:
    for line in iter(stream.readline, b""):
        sys.stdout.write("> " + line.decode("utf-8", "replace").rstrip("\r\n") + "\n")
        sys.stdout.flush()


def _kill_tree(proc) -> None:
    """Kill the child and everything it started (POSIX: its own process group; Windows: taskkill /T)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    proc.kill()


def parent(out: Path, rest: list[str]) -> int:
    out.unlink(missing_ok=True)
    key = secrets.token_bytes(32)
    res_r, res_w = os.pipe()
    key_r, key_w = os.pipe()
    kw, names = _inherit([res_w, key_r])
    if os.name != "nt":
        kw["start_new_session"] = True     # one process group: a timeout kills everything the tests started
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    cmd = [sys.executable, "-I", "-X", "dev", "-W", "error", str(Path(__file__).resolve()), "--child", *names, *rest]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                            **kw)
    os.close(res_w)
    os.close(key_r)
    os.write(key_w, key.hex().encode())
    os.close(key_w)
    chunks: list[bytes] = []

    def _read() -> None:
        with os.fdopen(res_r, "rb") as f:
            while chunk := f.read(65536):
                chunks.append(chunk)

    readers = [threading.Thread(target=_relay, args=(proc.stdout,), daemon=True),
               threading.Thread(target=_read, daemon=True)]
    for t in readers:
        t.start()
    limit = _budget("check_timeout_s", 1200)
    late = []
    try:
        code = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        code = proc.wait()
        late.append(f"the test process ran longer than [runs] check_timeout_s = {limit} s of lib-kit/budgets.toml "
                    f"and was killed")
    for t in readers:
        t.join(timeout=PIPE_GRACE_S)
    if any(t.is_alive() for t in readers):
        _kill_tree(proc)          # POSIX: the whole session; Windows: what is still linked to the child
        late.append("a process started by the tests still holds the runner's pipes after the test process ended "
                    "(background process left behind)")
    if not readers[0].is_alive():
        proc.stdout.close()
    data = b"".join(chunks)
    records, bad = [], []
    for raw in data.split(b"\n"):
        if not raw:
            continue
        tag, _, payload = raw.partition(b" ")
        if not hmac.compare_digest(tag, _sign(key, payload)):
            bad.append("a result record without the run's key (written by test code?)")
            continue
        records.append(json.loads(payload))
    if rest[0] == "--discover":
        files = None
    else:
        files = [f.split("::")[0] for f in (rest[1:] if rest[0] == "--pytest" else rest)]
    outcomes, loads, problems = judge(records, sorted(set(bad)) + late, code, files)
    sha = write_xml(out, outcomes, loads, problems)
    for name, why in loads:
        print(f"ERROR: {name}: {why}")
    for p in problems:
        print(f"ERROR: runner: {p}")
    passed = sum(1 for o in outcomes if o[2] == "pass")
    nbad = len(outcomes) + len(loads) + (1 if problems else 0) - passed
    print(f"RUN_UNITTEST: tests={len(outcomes) + len(loads)} passed={passed} not-passed={nbad} sha256={sha}")
    return 0 if passed >= 1 and nbad == 0 else 1


def main(argv: list[str]) -> int:
    args = argv[1:]
    if len(args) >= 4 and args[0] == "--child":
        return child(args[1], args[2], args[3:])
    if len(args) < 3 or args[0] != "--junitxml":
        print("usage: run_unittest.py --junitxml OUT (FILE.py ... | --discover DIR | --pytest FILE.py[::NAME] ...)")
        return 2
    out, rest = Path(args[1]), args[2:]
    if rest[0] == "--discover" and (len(rest) != 2 or not Path(rest[1]).is_dir()):
        print("usage: run_unittest.py --junitxml OUT --discover DIR")
        return 2
    if rest[0] == "--pytest" and len(rest) < 2:
        print("usage: run_unittest.py --junitxml OUT --pytest FILE.py[::NAME] ...")
        return 2
    return parent(out, rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
