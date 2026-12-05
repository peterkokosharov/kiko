#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Run unittest test files the kit's way and write a JUnit XML file the kit chose. KIT-OWNED.

What and why: the kiko Python tests are stdlib unittest files (`python3 -X dev -W error tests/py/test_x.py`). Run as
a script, a file decides its own exit code: `raise SystemExit(0)` at import, an empty file, a module without a
single TestCase or an overwritten `unittest.main` all "pass". So tests/lib/check.sh (check lines) and
container/convict-gate (the base tests/py suite) never run a test file as a script; they run THIS file with the
interpreter options `-X dev -W error -I` and judge the XML it writes with lib-kit/tools/check_junit.py
(>= 1 passed, no failure, error, skip, expected failure or unexpected success). The XML is written only after the
last test ran, so a test that ends the process early leaves no file = RED.
Usage:  python3 -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml OUT FILE.py [FILE.py ...]
        python3 -X dev -W error -I lib-kit/tools/run_unittest.py --junitxml OUT --discover DIR
Each FILE's folder goes first on sys.path (as when it runs as a script, so `import kktest` works); the module is
loaded under its own name (never as __main__, so its `unittest.main()` line does not run). A module that defines
`load_tests` is refused (it can replace the test list). Exit 0 only if every test passed and at least one ran.
Known limit: code running inside this process can still rewrite the XML (lib-kit/HANDOFF.md, "What the checks do
NOT guarantee"). Standard library only.
"""
import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


class Recording(unittest.TextTestResult):
    """A TextTestResult that also keeps one outcome per test id, in order."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes: list[tuple[str, str, str]] = []

    def _keep(self, test, kind: str, detail: str = "") -> None:
        self.outcomes.append((test.id(), kind, detail[-2000:]))

    def addSuccess(self, test):
        super().addSuccess(test)
        self._keep(test, "pass")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._keep(test, "failure", self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._keep(test, "error", self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._keep(test, "skipped", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._keep(test, "failure", "expected failure (N18: never a pass)")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._keep(test, "failure", "unexpected success of an expectedFailure test (N18)")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            kind = "failure" if issubclass(err[0], test.failureException) else "error"
            self._keep(subtest, kind, self._exc_info_to_string(err, test))


def load_files(files: list[str]) -> tuple[unittest.TestSuite, list[tuple[str, str]]]:
    """Suite of the given test files, and load problems (name, reason) that become error test cases."""
    suite, problems = unittest.TestSuite(), []
    loader = unittest.TestLoader()
    for raw in files:
        path = Path(raw).resolve()
        if not path.is_file() or path.suffix != ".py":
            problems.append((raw, "not an existing .py file"))
            continue
        folder = str(path.parent)
        if folder not in sys.path:
            sys.path.insert(0, folder)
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
        suite.addTests(loader.loadTestsFromModule(module))
    return suite, problems


def write_xml(out: Path, outcomes: list[tuple[str, str, str]]) -> None:
    suites = ET.Element("testsuites")
    suite = ET.SubElement(suites, "testsuite", name="unittest")
    counts = {"failure": 0, "error": 0, "skipped": 0}
    for test_id, kind, detail in outcomes:
        cls, _, name = test_id.rpartition(".")
        case = ET.SubElement(suite, "testcase", classname=cls, name=name)
        if kind in counts:
            counts[kind] += 1
            ET.SubElement(case, kind, message=detail[:200]).text = detail
    suite.set("tests", str(len(outcomes)))
    suite.set("failures", str(counts["failure"]))
    suite.set("errors", str(counts["error"]))
    suite.set("skipped", str(counts["skipped"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suites).write(out, encoding="utf-8", xml_declaration=True)


def main(argv: list[str]) -> int:
    args = argv[1:]
    if len(args) < 3 or args[0] != "--junitxml":
        print("usage: run_unittest.py --junitxml OUT (FILE.py ... | --discover DIR)")
        return 2
    out, rest = Path(args[1]), args[2:]
    out.unlink(missing_ok=True)
    if rest[0] == "--discover":
        if len(rest) != 2 or not Path(rest[1]).is_dir():
            print("usage: run_unittest.py --junitxml OUT --discover DIR")
            return 2
        suite = unittest.TestLoader().discover(start_dir=rest[1], top_level_dir=rest[1])
        problems: list[tuple[str, str]] = []
    else:
        suite, problems = load_files(rest)
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=1, resultclass=Recording)
    result = runner.run(suite)
    outcomes = result.outcomes + [(f"load.{n}", "error", why) for n, why in problems]
    for name, why in problems:
        print(f"ERROR: {name}: {why}")
    write_xml(out, outcomes)
    passed = sum(1 for _, kind, _ in outcomes if kind == "pass")
    bad = len(outcomes) - passed
    print(f"RUN_UNITTEST: tests={len(outcomes)} passed={passed} not-passed={bad}")
    return 0 if passed >= 1 and bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
