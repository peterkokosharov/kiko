#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Judge a test run from its JUnit XML file, not from what the run printed. KIT-OWNED.

What and why: a red-team of the sibling rex kit showed that a conftest/plugin hook can set the exit status to 0 and
print "747 passed"; a second red-team (2026-12-05) showed that a test can write the XML file itself and leave
(os._exit), and that `pytest.exit()` leaves a placeholder <testcase/> without a name that a plain count takes for a
pass. So every Python test run of the kit writes its XML to a fresh, randomly named file in run/ chosen by
tests/lib/check.sh (container/convict-gate: run/base-junit.xml), and this script counts the <testcase> elements and
their <failure>/<error>/<skipped> children itself. A run passes only if: the file exists, parses and was written by
this run (--fresh: not older than the stamp file made before the run, not empty; --sha256: exactly the bytes
run_unittest.py's parent reported); every test case has a real name (test*, optional [params]) and a class name;
the test cases are exactly the expected ones (--collected: the node ids a separate `pytest --co` run listed for the
check line's files; --file: every case comes from a file the check line named and every named file has a case);
at least --min-passed cases passed; no failure, no error and at most --allow-skipped skipped (an expected failure is
a failure, a pytest xfail a skip).
Usage: python3 -I lib-kit/tools/check_junit.py FILE [--min-passed N] [--allow-skipped N] [--kind unittest|pytest]
           [--file F ...] [--fresh STAMP] [--sha256 HEX] [--collected FILE]
       python3 -I lib-kit/tools/check_junit.py --cargo OUTPUT   (a `cargo test` output: the "test result:" lines must
       sum to >= 1 passed and show 0 failed, 0 ignored, 0 filtered out; a run without such a line is RED)
Prints "JUNIT: tests=T passed=P failed=F errors=E skipped=S" (and "RED: ..." lines); exit 0 / 1. On a RED it also
prints "RED-KIND: assert" when the run is a clean assertion failure (valid fresh file, exactly the expected cases,
>= 1 failure, every failure of type="builtins.AssertionError" as run_unittest.py wrote it, no error, no skip), else "RED-KIND: other"; for --cargo
"RED-KIND: assert" (test binaries ran and a test failed), "build" (the named test target did not compile) or
"other". gate.sh --expect-red (a "SNN: tests" commit) accepts only assert/build REDs (item 7 of the 2026-12-05
red-team: a tests commit RED from an ImportError proves nothing).
Standard library only. Known limit: code running inside the same pytest process can still rewrite this file
(lib-kit/HANDOFF.md section 8); a cargo test binary prints its own "test result:" line (same section).
"""
import argparse
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NAME = re.compile(r"^test\w*(\[.*\])?$")
ASSERT_TYPE = "builtins.AssertionError"


def counts(text: str) -> dict[str, int]:
    """Counts of a JUnit XML text: tests, failed, errors, skipped, passed (by <testcase>, never by attributes)."""
    root = ET.fromstring(text)
    cases = list(root.iter("testcase"))
    out = {"tests": len(cases), "failed": 0, "errors": 0, "skipped": 0}
    for case in cases:
        tags = {child.tag for child in case}
        if "failure" in tags:
            out["failed"] += 1
        elif "error" in tags:
            out["errors"] += 1
        elif "skipped" in tags:
            out["skipped"] += 1
    # a suite-level error (collection error) has no <testcase>; pytest records it in the suite attributes
    for suite in root.iter("testsuite"):
        out["errors"] = max(out["errors"], int(suite.get("errors", "0") or 0))
        out["failed"] = max(out["failed"], int(suite.get("failures", "0") or 0))
    out["passed"] = out["tests"] - out["failed"] - out["errors"] - out["skipped"]
    return out


def judge(c: dict[str, int], min_passed: int, allow_skipped: int) -> list[str]:
    bad = []
    if c["failed"] or c["errors"]:
        bad.append(f"{c['failed']} failed, {c['errors']} errors")
    if c["skipped"] > allow_skipped:
        bad.append(f"{c['skipped']} skipped (allowed {allow_skipped}); a skip is never a pass (N15/N18)")
    if c["passed"] < min_passed:
        bad.append(f"{c['passed']} passed test cases, at least {min_passed} needed (a check must run a test)")
    return bad


def names(root: ET.Element) -> list[str]:
    """Test cases without a real name or class name (pytest.exit placeholder, forged rows)."""
    return [f"test case without a real name: classname={c.get('classname')!r} name={c.get('name')!r}"
            for c in root.iter("testcase") if not c.get("classname") or not NAME.match(c.get("name") or "")]


def pytest_module(f: str) -> str:
    """Dotted module of a check-line file as pytest names it with --rootdir .. (seen from rust/)."""
    rel = f[3:] if f.startswith("../") else "rust/" + f
    return rel[:-3].replace("/", ".")


def collected_ids(text: str) -> list[tuple[str, str, str, str]]:
    """(file relative to the repo root, classname, name, first part after the file) of every node id a `pytest --co -q` run printed."""
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not re.match(r"^[\w./-]+\.py::\S+$", ln):
            continue
        parts = ln.split("::")
        mod = parts[0][:-3].replace("/", ".")
        out.append((parts[0], ".".join([mod] + parts[1:-1]), parts[-1], parts[1]))
    return out


def binding(root: ET.Element, kind: str, files: list[str], collected: str | None) -> list[str]:
    """The test cases are exactly the ones the check line named (see module doc)."""
    cases = [(c.get("classname") or "", c.get("name") or "", c.get("file")) for c in root.iter("testcase")]
    bad = []
    if kind == "unittest":
        for cls, name, f in cases:
            if f not in files:
                bad.append(f"test case {cls}.{name} comes from {f!r}, not from a file the check line named")
        bad += [f"{f}: no test case from this file" for f in files if f not in {c[2] for c in cases}]
    if kind == "pytest":
        if collected is None:
            return ["no --collected list for a pytest run"]
        ids = collected_ids(collected)
        want_files = {(f[3:] if f.startswith("../") else "rust/" + f).split("::")[0] for f in files}
        bad += [f"collected {p}::{n} from a file the check line did not name" for p, _, n, _ in ids
                if p not in want_files]
        bad += [f"{f}: nothing collected from this file" for f in want_files if f not in {i[0] for i in ids}]
        named: dict[str, set[str]] = {}
        for f in files:
            path, _, test = f.partition("::")
            named.setdefault((path[3:] if path.startswith("../") else "rust/" + path), set()).add(test)
        for p, _, n, first in ids:
            tests = named.get(p, {""})
            if "" not in tests and first.split("[")[0] not in tests:
                bad.append(f"collected {p}::{n}, but the check line names only {sorted(tests)}")
        want = sorted((c, n) for _, c, n, _ in ids)
        have = sorted((c, n) for c, n, _ in cases)
        if want != have:
            missing = sorted(set(want) - set(have))[:5]
            extra = sorted(set(have) - set(want))[:5]
            bad.append(f"test cases differ from the collected ones (missing {missing}, extra {extra})")
    return bad


def red_kind(root: ET.Element | None, problems: list[str]) -> str:
    """'assert' if the only problems are failing tests whose failures are assertions; else 'other'."""
    if root is None or [p for p in problems if not p.startswith("junit ")]:
        return "other"
    cases = list(root.iter("testcase"))
    fails = [c.find("failure") for c in cases if c.find("failure") is not None]
    if not fails or any(c.find("error") is not None or c.find("skipped") is not None for c in cases):
        return "other"
    # round 4 (C31): the exception CLASS the child saw (type="builtins.AssertionError" only when the child checked
    # `type(e) is AssertionError`), never the message text or a class name that merely contains "AssertionError"
    if any(f.get("type") != ASSERT_TYPE for f in fails):
        return "other"
    return "assert"


CARGO_RESULT = re.compile(r"^test result: (\w+)\. (\d+) passed; (\d+) failed; (\d+) ignored; (\d+) measured; "
                          r"(\d+) filtered out", re.M)


def cargo(text: str) -> list[str]:
    """Problems of a `cargo test` output (empty = passed at least one test, nothing failed, ignored or filtered)."""
    rows = CARGO_RESULT.findall(text)
    if not rows:
        return ["no 'test result:' line (no test binary ran)"]
    passed = sum(int(r[1]) for r in rows)
    bad = [f"'test result: {r[0]}. {r[1]} passed; {r[2]} failed; {r[3]} ignored; ... {r[5]} filtered out'"
           for r in rows if r[0] != "ok" or int(r[2]) or int(r[3]) or int(r[5])]
    if passed < 1:
        bad.append("0 tests passed (a check must run a test)")
    return bad


def cargo_kind(text: str) -> str:
    rows = CARGO_RESULT.findall(text)
    if rows and any(int(r[2]) for r in rows) and not any(int(r[3]) or int(r[5]) for r in rows):
        return "assert"
    if not rows and re.search(r"^error(\[E\d+\])?: |could not compile", text, re.M):
        return "build"
    return "other"


def parse(argv: list[str]):
    p = argparse.ArgumentParser(prog="check_junit.py", add_help=False)
    p.add_argument("file", nargs="?")
    p.add_argument("--cargo")
    p.add_argument("--min-passed", type=int, default=1)
    p.add_argument("--allow-skipped", type=int, default=0)
    p.add_argument("--kind", choices=("unittest", "pytest"))
    p.add_argument("--file", dest="files", action="append", default=[])
    p.add_argument("--fresh")
    p.add_argument("--sha256")
    p.add_argument("--collected")
    a, extra = p.parse_known_args(argv)
    if extra or (a.cargo is None) == (a.file is None) or a.min_passed < 0 or a.allow_skipped < 0:
        raise SystemExit(2)
    return a


def main(argv: list[str]) -> int:
    try:
        a = parse(argv[1:])
    except SystemExit:
        print("usage: check_junit.py FILE [--min-passed N] [--allow-skipped N] [--kind unittest|pytest] [--file F ...]"
              " [--fresh STAMP] [--sha256 HEX] [--collected FILE] | --cargo OUTPUT")
        return 2
    if a.cargo is not None:
        try:
            text = Path(a.cargo).read_text(encoding="utf-8", errors="replace")
            bad = cargo(text)
        except OSError as exc:
            text, bad = "", [f"output unreadable ({exc})"]
        for line in bad:
            print(f"RED: cargo {line}")
        if bad:
            print(f"RED-KIND: {cargo_kind(text)}")
        print("CARGO: RED" if bad else "CARGO: OK")
        return 1 if bad else 0
    path = Path(a.file)
    bad: list[str] = []
    try:
        data = path.read_bytes()
        root = ET.fromstring(data.decode("utf-8", errors="replace"))
        c = counts(data.decode("utf-8", errors="replace"))
    except (OSError, ET.ParseError) as exc:
        print(f"RED: junit file {path} missing or unreadable ({exc})")
        print("RED-KIND: other")
        print("JUNIT: none")
        return 1
    if a.fresh is not None:
        try:
            stamp = Path(a.fresh).stat().st_mtime
            if path.stat().st_mtime < stamp or not data:
                bad.append(f"file {path} was not written by this run (older than {a.fresh} or empty)")
        except OSError as exc:
            bad.append(f"stamp {a.fresh} unreadable ({exc})")
    if a.sha256 is not None and hashlib.sha256(data).hexdigest() != a.sha256:
        bad.append(f"file {path} is not the file the runner wrote (sha256 differs: rewritten after the run)")
    bad += names(root)
    if a.kind:
        try:
            collected = Path(a.collected).read_text(encoding="utf-8", errors="replace") if a.collected else None
        except OSError as exc:
            collected, bad = None, bad + [f"collected list unreadable ({exc})"]
        bad += binding(root, a.kind, a.files, collected)
    bad += [f"junit {p}" for p in judge(c, a.min_passed, a.allow_skipped)]
    for line in bad:
        print(f"RED: {line}")
    if bad:
        print(f"RED-KIND: {red_kind(root, bad)}")
    print(f"JUNIT: tests={c['tests']} passed={c['passed']} failed={c['failed']} errors={c['errors']} "
          f"skipped={c['skipped']}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
