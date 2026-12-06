#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Run unittest test files the kit's way and write a JUnit XML file the kit chose. KIT-OWNED.

What and why: run as a script, a test file decides its own exit code; red-teams (2026-12-05) then forged the JUnit
file and left with os._exit(0) (A07) and patched an in-process runner via sys.modules['__main__'] (A09). So:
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
  U17     a unittest file with a module-level `def test_*` or a non-TestCase `Test*` class is refused (round 3).
  timeout the child runs at most [runs] check_timeout_s of lib-kit/budgets.toml (--timeout S: a mutant run).
  box     (round 4) the child runs in a process box (kit_proc.py: POSIX process group, Windows job object); ONE shared
          deadline of PIPE_GRACE_S after the child exited covers pipes and box: a process left behind is RED, killed.
  records (round 4) every failure/error record carries the exception class (module.qualname) and whether it IS
          builtins.AssertionError (kit_records.py writes it as type="..."; check_junit.py's RED-KIND reads only that);
          every test the named files declare must have run (kit_records.unrun: hidden tests are RED).
  mutant  --mutant KIND@TARGET installs one kit-made null mutant in the child (kit_mutate.py, check_mutants.py).
Usage:  python3 -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml OUT [--timeout S] [--mutant KIND@TARGET]
            (FILE.py [FILE.py ...] | --discover DIR | --pytest FILE.py[::NAME] [...])
Run from rust/ of the tree under test (FILE and DIR relative to it). The last line of the parent's output is
"RUN_UNITTEST: tests=T passed=P not-passed=B sha256=<sha256 of OUT>"; tests/lib/check.sh hands that sha256 to
check_junit.py, so a file rewritten after the parent wrote it is RED. Each <testcase> carries file="<FILE>".
Exit 0 only if every planned test passed, at least one ran and the stream was clean.
Known limit (HANDOFF.md section 8): code inside the child can still tamper with its own results in memory. Stdlib only.
"""
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path

PINNED = {"kktest": "tests/py/kktest.py", "mock_upstream": "tests/mock_upstream.py", "kikokernel": "python/kikokernel"}
KIT_NAMES = {"run_unittest", "check_junit", "check_rules", "check_kit", "check_audit", "check_ci", "selftest_kit",
             "selftest_redteam", "check_mutants", "kit_mutate", "kit_proc", "kit_records", "pytest", "_pytest",
             "pluggy"}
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


def kit_module(name: str):
    """A sibling kit module (lib-kit/tools/NAME.py), loaded by path and never registered in sys.modules."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def _exc(exc_type) -> dict:
    """The exception CLASS identity for a record; exact = the class object IS builtins.AssertionError (round 4)."""
    return {"exc": f"{getattr(exc_type, '__module__', '?')}.{getattr(exc_type, '__qualname__', '?')}",
            "exact": exc_type is AssertionError}


def _result_class(unittest, send):
    """A fresh TextTestResult subclass that sends every outcome (signed) as it happens."""
    class _Result(unittest.TextTestResult):
        def _keep(self, test, owner, kind, detail="", err=None):
            rec = {"t": "res", "id": test.id(), "owner": owner.id(), "kind": kind, "detail": detail[-2000:]}
            send({**rec, **(_exc(err[0]) if err else {})})

        def addSuccess(self, test):
            super().addSuccess(test)
            self._keep(test, test, "pass")

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self._keep(test, test, "failure", self._exc_info_to_string(err, test), err)

        def addError(self, test, err):
            super().addError(test, err)
            self._keep(test, test, "error", self._exc_info_to_string(err, test), err)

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
                self._keep(subtest, test, kind, self._exc_info_to_string(err, test), err)
    return _Result


def _child_send(res_name: str, key_name: str):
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
    return send, res_fd


def child(res_name: str, key_name: str, rest: list[str]) -> int:
    send, res_fd = _child_send(res_name, key_name)     # blocks until the parent boxed us and sent the key
    root = Path.cwd()
    mutant = None
    if rest[0] == "--mutant":                          # check_mutants.py: a kit-made null mutant of a product function
        mutant = kit_module("kit_mutate").install(rest[1], root)
        rest = rest[2:]
    if rest[0] == "--pytest":
        code = child_pytest(send, rest[1:], root, mutant)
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
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1, resultclass=_result_class(unittest, send)).run(
        suite)
    send({"t": "end", "run": result.testsRun, "failure": len(result.failures), "error": len(result.errors),
          "skipped": len(result.skipped), "xfail": len(result.expectedFailures),
          "xpass": len(result.unexpectedSuccesses), "problems": [("modules", p) for p in _module_problems(root)],
          "mutant": mutant.report() if mutant else None})
    os.close(res_fd)
    return 0


def _pytest_kind(report) -> str | None:
    if report.when == "call":
        if hasattr(report, "wasxfail"):
            return "xpass" if report.passed else "xfail"
        return {"passed": "pass", "failed": "failure", "skipped": "skipped"}[report.outcome]
    if report.failed:
        return "error"
    if report.skipped:
        return "xfail" if hasattr(report, "wasxfail") else "skipped"
    return None


def child_pytest(send, rest: list[str], root: Path, mutant) -> int:
    """Run pytest in this (child) process; every outcome goes through send() (signed), nothing through files."""
    import pytest
    plan: list[list[str]] = []
    problems: list[tuple[str, str]] = []
    counts = {k: 0 for k in KINDS}
    started: set[str] = set()
    sent: list[bool] = []
    excs: dict[tuple[str, str], dict] = {}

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

        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_makereport(self, item, call):
            yield                              # after every plugin (unittest items set call.excinfo late)
            if call.excinfo is not None:       # the class object itself, not its name or message
                excs[(item.nodeid, call.when)] = _exc(call.excinfo.type)

        def pytest_runtest_logreport(self, report):
            kind = _pytest_kind(report)
            if kind is None:
                return
            started.add(report.nodeid)
            if kind != "pass":
                counts[kind] += 1
            detail = str(report.longrepr)[-2000:] if report.longrepr else ""
            send({"t": "res", "id": report.nodeid, "owner": report.nodeid, "kind": kind, "detail": detail,
                  **excs.get((report.nodeid, report.when), {})})

    args = ["-q", "-p", "no:cacheprovider", "--import-mode=append", "-c", str(KIT_RUST / "lib-kit" / "pytest.ini"),
            "--rootdir", "..", *rest]
    pytest.main(args, plugins=[_Records()])
    if not sent:
        send({"t": "plan", "tests": [], "problems": problems or [("collection", "pytest collected nothing")]})
    send({"t": "end", "run": len(started), **counts, "problems": [("modules", p) for p in _module_problems(root)],
          "mutant": mutant.report() if mutant else None})
    return 0


# ---- parent ---------------------------------------------------------------------------------------------------
def _relay(stream) -> None:
    out = sys.stdout.buffer             # bytes: a test name the console code page cannot encode must not kill us
    for line in iter(stream.readline, b""):
        out.write(b"> " + line.rstrip(b"\r\n") + b"\n")
        out.flush()


def _settle(box, readers, proc, late: list[str]) -> None:
    """One shared deadline (PIPE_GRACE_S) for the pipes AND every process of the box; then a leftover is RED."""
    import time
    deadline = time.monotonic() + PIPE_GRACE_S
    for t in readers:
        t.join(timeout=max(0.0, deadline - time.monotonic()))
    while box.alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if any(t.is_alive() for t in readers) or box.alive():
        box.kill()
        late.append(f"a process started by the tests was still running {PIPE_GRACE_S} s after the test process "
                    f"ended (background process left behind, with or without the runner's pipes)")
        for t in readers:
            t.join(timeout=1)
    box.close()
    if not readers[0].is_alive():
        proc.stdout.close()


def _start(cmd: list[str], kw: dict, env: dict, box, key: bytes, key_w: int, late: list[str]):
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                            **kw)
    boxed = box.attach(proc)           # before the key: the child runs no test code until it has read the key
    if boxed:
        box.kill()
        proc.kill()
        late.append(f"the test process could not be put in its process box ({boxed})")
    os.write(key_w, key.hex().encode())
    os.close(key_w)
    return proc


def _records(data: bytes, key: bytes) -> tuple[list[dict], list[str]]:
    records, bad = [], []
    for raw in data.split(b"\n"):
        if not raw:
            continue
        tag, _, payload = raw.partition(b" ")
        if not hmac.compare_digest(tag, _sign(key, payload)):
            bad.append("a result record without the run's key (written by test code?)")
            continue
        records.append(json.loads(payload))
    return records, sorted(set(bad))


def run_child(rest: list[str], opts: dict) -> tuple[int, list[dict], list[str]]:
    """Start the child in its process box, collect its signed records; (exit code, records, stream problems)."""
    key = secrets.token_bytes(32)
    res_r, res_w = os.pipe()
    key_r, key_w = os.pipe()
    kw, names = _inherit([res_w, key_r])
    box = kit_module("kit_proc").Box()
    kw.update(box.popen_kwargs())      # POSIX: own process group; Windows: own console group + a job object
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    extra = ["--mutant", opts["mutant"]] if opts.get("mutant") else []
    cmd = [sys.executable, "-I", "-X", "dev", "-W", "error", str(Path(__file__).resolve()), "--child", *names,
           *extra, *rest]
    late: list[str] = []
    proc = _start(cmd, kw, env, box, key, key_w, late)
    os.close(res_w)
    os.close(key_r)
    chunks: list[bytes] = []

    def _read() -> None:
        with os.fdopen(res_r, "rb") as f:
            while chunk := f.read(65536):
                chunks.append(chunk)

    readers = [threading.Thread(target=_relay, args=(proc.stdout,), daemon=True),
               threading.Thread(target=_read, daemon=True)]
    for t in readers:
        t.start()
    limit = opts.get("timeout") or _budget("check_timeout_s", 1200)
    try:
        code = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        box.kill()
        proc.kill()
        code = proc.wait()
        late.append(f"the test process ran longer than check_timeout_s = {limit} s (budgets.toml) and was killed")
    _settle(box, readers, proc, late)
    records, bad = _records(b"".join(chunks), key)
    return code, records, bad + late


def parent(out: Path, rest: list[str], opts: dict) -> int:
    out.unlink(missing_ok=True)
    code, records, bad = run_child(rest, opts)
    kr = kit_module("kit_records")
    specs = None if rest[0] == "--discover" else (rest[1:] if rest[0] == "--pytest" else rest)
    files = None if specs is None else [f.split("::")[0] for f in specs]
    outcomes, loads, problems = kr.judge(records, bad, code, files)
    if specs is not None:
        plans = [r for r in records if r.get("t") == "plan"]
        problems += kr.unrun(Path.cwd(), specs, plans[0]["tests"] if plans else [])
    sha = kr.write_xml(out, outcomes, loads, problems)
    for name, why in loads:
        print(f"ERROR: {name}: {why}")
    for p in problems:
        print(f"ERROR: runner: {p}")
    ends = [r for r in records if r.get("t") == "end"]
    if opts.get("mutant"):
        print("MUTANT: " + json.dumps(ends[-1].get("mutant") if ends else None, sort_keys=True))
    passed = sum(1 for o in outcomes if o[2] == "pass")
    nbad = len(outcomes) + len(loads) + (1 if problems else 0) - passed
    print(f"RUN_UNITTEST: tests={len(outcomes) + len(loads)} passed={passed} not-passed={nbad} sha256={sha}")
    return 0 if passed >= 1 and nbad == 0 else 1


def _options(rest: list[str]) -> tuple[dict, list[str]] | None:
    """Kit-internal options before the files: --timeout S (a mutant run), --mutant KIND@TARGET (check_mutants.py)."""
    opts: dict = {}
    while rest and rest[0] in ("--timeout", "--mutant"):
        if len(rest) < 2:
            return None
        if rest[0] == "--timeout":
            if not rest[1].isdigit() or int(rest[1]) < 1:
                return None
            opts["timeout"] = int(rest[1])
        else:
            opts["mutant"] = rest[1]
        rest = rest[2:]
    return (opts, rest) if rest else None


def main(argv: list[str]) -> int:
    args = argv[1:]
    if len(args) >= 4 and args[0] == "--child":
        return child(args[1], args[2], args[3:])
    usage = "usage: run_unittest.py --junitxml OUT [--timeout S] [--mutant KIND@TARGET] " \
            "(FILE.py ... | --discover DIR | --pytest FILE.py[::NAME] ...)"
    parsed = _options(args[2:]) if len(args) >= 3 and args[0] == "--junitxml" else None
    if parsed is None:
        print(usage)
        return 2
    opts, rest = parsed
    out = Path(args[1])
    if rest[0] == "--discover" and (len(rest) != 2 or not Path(rest[1]).is_dir()):
        print("usage: run_unittest.py --junitxml OUT --discover DIR")
        return 2
    if rest[0] == "--pytest" and len(rest) < 2:
        print("usage: run_unittest.py --junitxml OUT --pytest FILE.py[::NAME] ...")
        return 2
    return parent(out, rest, opts)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
