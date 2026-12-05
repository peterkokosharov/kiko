# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Parent side of run_unittest.py: judge the child's signed records, write the JUnit XML, compare test ids. KIT-OWNED.

What and why (each part was a red-team break):
  judge()    the child's records (plan first, one result per planned test, end last, end counts = unittest's own
             lists) -> outcomes; a lost, forged or contradicting result is an error (2026-12-05, A07/A09).
  write_xml  the parent writes the XML itself. A <failure>/<error> carries type="<module>.<qualname>" of the
             exception CLASS the child saw; "builtins.AssertionError" only when the child checked
             `type(e) is AssertionError` before it signed the record (round 4, C31: a class whose NAME contains
             "AssertionError" made a tests commit look like an honest assertion RED; check_junit.py now reads this
             attribute, never the message text).
  unrun()    round 4 (D02/D03/D05/D06): a test hidden from the loader (a module-level test function or a plain
             Test* class whose __module__ was reassigned, a functools.partial or unittest.FunctionTestCase bound to a
             test* name) carried the real check while a visible test passed. So every test the FILE declares
             (AST: every def named test* at any level, every Test* class method named test*, every test* name bound
             to partial/partialmethod/FunctionTestCase/lambda, every FunctionTestCase(...) call) must appear among
             the ids that actually ran; a declared test that did not run = RED.
Standard library only.
"""
import ast
import hashlib
import os
import xml.etree.ElementTree as ET
from pathlib import Path

KINDS = ("failure", "error", "skipped", "xfail", "xpass")
ASSERT_TYPE = "builtins.AssertionError"
BINDERS = {"partial", "partialmethod", "FunctionTestCase"}


def _plan_checks(plan, loads, files, problems) -> None:
    ids = [i for i, _ in plan]
    if len(set(ids)) != len(ids):
        problems.append("duplicate test ids in the plan")
    if files is not None:
        problems += [f"test {i} comes from {f}, a file not named on the command line" for i, f in plan
                     if f not in files]
        problems += [f"{f}: no test planned from this file" for f in files if f not in {x for _, x in plan}
                     and f not in {n for n, _ in loads}]


def _outcome(test_id: str, f: str, got: list[dict]) -> tuple:
    kinds = [r["kind"] for r in got]
    if not got:
        return (test_id, f, "error", "no result for this test (the test process ended early or the result was lost)",
                "")
    if "pass" in kinds and len(kinds) > 1:
        return (test_id, f, "error", f"contradicting results {kinds}", "")
    worst = next((r for r in got if r["kind"] != "pass"), got[0])
    exc = worst.get("exc", "")
    if exc == ASSERT_TYPE and worst.get("exact") is not True:
        exc = "not-builtins:" + exc          # a look-alike class: same name, not the builtin object
    return (test_id, f, worst["kind"], worst.get("detail", ""), exc)


def judge(records: list[dict], bad: list[str], code: int, files: list[str] | None):
    """(planned outcomes [(id, file, kind, detail, exc)], load problems, stream problems) from the child's records."""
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
    _plan_checks(plan, loads, files, problems)
    res = [r for r in records if r.get("t") == "res"]
    by_owner: dict[str, list[dict]] = {}
    for r in res:
        by_owner.setdefault(r["owner"], []).append(r)
    outcomes = [_outcome(test_id, f, by_owner.pop(test_id, [])) for test_id, f in plan]
    for owner, got in by_owner.items():           # setUpClass/module errors (_ErrorHolder) or forged ids
        outcomes += [(owner, "?", "error", r.get("detail", "") or "result for a test that was not planned",
                      r.get("exc", "")) for r in got]
    if ends:
        e = ends[0]
        for k in KINDS:
            n = sum(1 for r in res if r["kind"] == k)
            if n != e.get(k):
                problems.append(f"{k}: {n} result records but unittest counted {e.get(k)} (results tampered?)")
        ids = {i for i, _ in plan}
        started = len({r["owner"] for r in res if r["owner"] in ids})
        if e.get("run") != started or e.get("run") != len(plan):
            problems.append(f"unittest ran {e.get('run')} tests, {len(plan)} planned, {started} with results")
    return outcomes, loads, problems


def _case_names(test_id: str) -> tuple[str, str]:
    if "::" in test_id:            # a pytest node id: path/test_x.py::Class::test_name[param]
        path, _, name = test_id.rpartition("::")
        parts = path.split("::")
        return ".".join([parts[0].removesuffix(".py").replace("/", ".").strip(".")] + parts[1:]), name
    cls, _, name = test_id.rpartition(".")
    return cls, name


def write_xml(out: Path, outcomes, loads, problems) -> str:
    suites = ET.Element("testsuites")
    suite = ET.SubElement(suites, "testsuite", name="unittest")
    rows = list(outcomes) + [(f"load.{n}", n, "error", why, "") for n, why in loads]
    if problems:
        rows.append(("kit.runner", "?", "error", "; ".join(problems), ""))
    counts = {"failure": 0, "error": 0, "skipped": 0}
    for test_id, f, kind, detail, exc in rows:
        cls, name = _case_names(test_id)
        case = ET.SubElement(suite, "testcase", classname=cls, name=name, file=f)
        tag = {"xfail": "failure", "xpass": "failure"}.get(kind, kind)
        if tag in counts:
            counts[tag] += 1
            el = ET.SubElement(case, tag, message=detail[:200])
            el.text = detail
            if exc and kind in ("failure", "error"):
                el.set("type", exc)
    for k, attr in (("failure", "failures"), ("error", "errors"), ("skipped", "skipped")):
        suite.set(attr, str(counts[k]))
    suite.set("tests", str(len(rows)))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + f".{os.getpid()}.tmp")
    ET.ElementTree(suites).write(tmp, encoding="utf-8", xml_declaration=True)
    data = tmp.read_bytes()
    os.replace(tmp, out)
    return hashlib.sha256(data).hexdigest()


# ---- unit shape: declared test ids vs the ids that ran --------------------------------------------------------
def _binder(value) -> str:
    """The kind of a value that makes a test* name a hidden test, or ''."""
    if isinstance(value, ast.Lambda):
        return "lambda"
    if isinstance(value, ast.Call):
        f = value.func
        name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
        if name in BINDERS:
            return name
    return ""


def declared(tree: ast.AST) -> tuple[list[tuple[str, int]], dict[str, set[str]]]:
    """(declared test ids with their line, class name -> base names) of one parsed test file."""
    out: list[tuple[str, int]] = []
    bases: dict[str, set[str]] = {}

    def walk(node, prefix: str, in_class: bool) -> None:
        for n in ast.iter_child_nodes(node):
            if isinstance(n, ast.ClassDef):
                bases[prefix + n.name] = {b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "")
                                          for b in n.bases}
                walk(n, prefix + n.name + ".", True)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if n.name.startswith("test"):
                    out.append((prefix + n.name, n.lineno))
                walk(n, prefix + n.name + ".<locals>.", False)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                for t in targets:
                    if isinstance(t, ast.Name) and t.id.startswith("test") and _binder(n.value):
                        out.append((prefix + t.id, n.lineno))
                walk(n, prefix, in_class)
            else:
                if isinstance(n, ast.Call) and _binder(n) == "FunctionTestCase":
                    out.append((f"{prefix}FunctionTestCase@line{n.lineno}", n.lineno))
                walk(n, prefix, in_class)

    walk(tree, "", False)
    return out, bases


def _descendants(cls: str, bases: dict[str, set[str]]) -> set[str]:
    found, todo = {cls}, [cls]
    while todo:
        c = todo.pop()
        simple = c.rsplit(".", 1)[-1]
        for k, bs in bases.items():
            if simple in bs and k not in found:
                found.add(k)
                todo.append(k)
    return found


def _ran_names(plan, rel: str, stem: str) -> set[str]:
    out = set()
    for test_id, f in plan:
        if f != rel:
            continue
        if "::" in test_id:
            out.add(test_id.split("::", 1)[1].split("[")[0].replace("::", "."))
        elif test_id.startswith(stem + "."):
            out.add(test_id[len(stem) + 1:])
    return out


def unrun(root: Path, specs: list[str], plan) -> list[str]:
    """RED lines for tests a named file declares (see module doc) that did not run. specs: FILE[::NAME] items."""
    bad, wanted = [], {}
    for spec in specs:
        path, _, name = spec.partition("::")
        wanted.setdefault(path, set()).add(name.split("::")[0].split("[")[0])
    for rel, names in wanted.items():
        try:
            tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            continue                       # the run itself reports a file that does not load
        decl, bases = declared(tree)
        ran = _ran_names(plan, rel, Path(rel).stem)
        for test_id, line in decl:
            if "" not in names and test_id.split(".")[0] not in names:
                continue                   # not selected by FILE::NAME
            cls, _, meth = test_id.rpartition(".")
            heirs = _descendants(cls, bases) if cls and "<locals>" not in cls else {cls}
            if any((f"{c}.{meth}" if c else meth) in ran for c in heirs):
                continue
            bad.append(f"{rel}:{line}: test {test_id} is declared in the file but did not run (hidden from the test "
                       f"loader: module-level function, non-TestCase class, __module__ reassigned, partial, "
                       f"FunctionTestCase, nested def?); every declared test must run")
    return bad
