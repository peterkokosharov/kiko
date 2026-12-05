#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""The mutation gate: a GREEN Python check must turn RED on every kit-made null mutant of what it covers. KIT-OWNED.

What and why: round 4 of the red-team (2026-12-05, a Haiku, ~140 attempts) made 52 checks GREEN on a stub product
with tests that cannot fail: tautologies (assertTrue(1 == 1), f(2) == f(2), "or True", a helper returning True),
assertions swallowed (dead raise in an except, assertRaises/pytest.raises/contextlib.suppress around the real assert,
an assertion in a thread or an unread future) and hidden tests. Blacklisting spellings never ends. So
tests/lib/check.sh calls this script after a Python check passed on the real product: for every TARGET of the check
and every mutant kind (none, empty, raise; lib-kit/tools/kit_mutate.py) it runs the same files again through
run_unittest.py with that mutant installed in the child; a mutant "survives" when every named test still passes
(or the target was never called). Any survivor = the check is RED ("vacuous test: survives mutant ...").
Which product functions a check covers (the targets) = the union of
  declared  lib-kit/mutants.toml [targets] "SNN.k" = ["module:func", "module:Class.method", "c:kk_symbol"] (kit-owned,
            written by the reviewer: the implementer cannot choose an easy target)
  inferred  what the check's test files name statically (AST): an attribute or from-import of a product module
            (a module that resolves to a .py file below rust/python or gateway, never below tests/) that is a
            function or Class.method of that module; a string constant equal to a function name of an imported
            product module (hasattr/getattr); an attribute or string equal to a function symbol of the kit header
            include/kiko_kernel.h (a C function reached through ctypes: "c:kk_x").
A Python check with no target at all is RED unless lib-kit/mutants.toml [exempt] names it with a reason.
Cost: 3 extra runs of the check's files per target; each mutant run is limited to max([runs] mutant_timeout_min_s,
[runs] mutant_timeout_factor x the real run's seconds); a mutant run that times out counts as killed.
Usage (from rust/ of the tree under test; check.sh does this):
  python3 -I lib-kit/tools/check_mutants.py --py PYTHON --id SNN.k --real-s SECONDS [--pytest] FILE[::NAME] ...
  python3 -I lib-kit/tools/check_mutants.py --targets --id SNN.k FILE ...     (print the targets only)
Exit 0 = every mutant killed (or the check is exempt); 1 = RED (prints "RED: ..." and "RED-KIND: other").
Known limits (lib-kit/HANDOFF.md section 8): null mutants prove that a test depends on the target's result, not that
it checks the RIGHT value (a test that only rejects a zero result passes); a vacuous test next to an honest test in
the same check is not caught (the rule is per check); cargo and nested-gate checks are not mutated. Stdlib only.
"""
import ast
import json
import re
import secrets
import subprocess
import sys
import time
import tomllib
from pathlib import Path

KIT_RUST = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
HEADER_SYM = re.compile(r"\b(kk_\w+)\s*\(")


def _kit_mutate():
    import importlib.util
    spec = importlib.util.spec_from_file_location("kit_mutate", TOOLS / "kit_mutate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


KM = _kit_mutate()


def _toml(name: str) -> dict:
    try:
        with open(KIT_RUST / "lib-kit" / name, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def c_symbols() -> set[str]:
    try:
        text = (KIT_RUST / "include" / "kiko_kernel.h").read_text(encoding="utf-8")
    except OSError:
        return set()
    return set(HEADER_SYM.findall(text))


# ---- inference -------------------------------------------------------------------------------------------------
def _module_defs(path: Path) -> tuple[set[str], dict[str, set[str]]]:
    """(top-level function names incl. re-exported names, class -> method names) of a product module."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return set(), {}
    funcs, classes = set(), {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs.add(n.name)
        elif isinstance(n, ast.ImportFrom):
            funcs.update(a.asname or a.name for a in n.names)
        elif isinstance(n, ast.ClassDef):
            classes[n.name] = {m.name for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return funcs, classes


def _aliases(tree: ast.AST, root: Path) -> tuple[dict[str, str], set[tuple[str, str]]]:
    """(local alias -> product module, (module, name) imported with from-import) of a test file."""
    alias: dict[str, str] = {}
    direct: set[tuple[str, str]] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                top = a.name if a.asname else a.name.split(".")[0]
                if KM.product_file(top, root):
                    alias[a.asname or top] = top
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for a in n.names:
                if KM.product_file(f"{n.module}.{a.name}", root):
                    alias[a.asname or a.name] = f"{n.module}.{a.name}"
                elif KM.product_file(n.module, root):
                    direct.add((n.module, a.name))
    return alias, direct


def _chain(node) -> list[str]:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return [node.id] + parts[::-1]
    return []


def _resolve(mod: str, rest: list[str], root: Path) -> str | None:
    """'module:qual' for an attribute chain below a product module, or None."""
    while rest and KM.product_file(f"{mod}.{rest[0]}", root):
        mod, rest = f"{mod}.{rest[0]}", rest[1:]
    if not rest:
        return None
    funcs, classes = _module_defs(KM.product_file(mod, root))
    if rest[0] in funcs:
        return f"{mod}:{rest[0]}"
    if rest[0] in classes and len(rest) > 1 and rest[1] in classes[rest[0]]:
        return f"{mod}:{rest[0]}.{rest[1]}"
    return None


def infer(files: list[str], root: Path) -> set[str]:
    """The targets the test files name (module doc, "inferred")."""
    out, syms = set(), c_symbols()
    for f in files:
        try:
            tree = ast.parse((root / f).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            continue
        alias, direct = _aliases(tree, root)
        for mod, name in direct:
            t = _resolve(mod, [name], root)
            out.update([t] if t else [])
        mods = set(alias.values()) | {m for m, _ in direct}
        names = {n: m for m in mods for n in _module_defs(KM.product_file(m, root))[0]}
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute):
                c = _chain(n)
                if c and c[0] in alias:
                    t = _resolve(alias[c[0]], c[1:], root)
                    out.update([t] if t else [])
                if n.attr in syms:
                    out.add(f"c:{n.attr}")
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                if n.value in syms:
                    out.add(f"c:{n.value}")
                elif n.value in names:
                    out.add(f"{names[n.value]}:{n.value}")
    return out


def targets(check_id: str, files: list[str], root: Path) -> list[str]:
    declared = _toml("mutants.toml").get("targets", {}).get(check_id, [])
    return sorted(set(declared) | infer([f.split("::")[0] for f in files], root))


# ---- runs ------------------------------------------------------------------------------------------------------
def _budget(name: str, default: int) -> int:
    try:
        return int(_toml("budgets.toml").get("runs", {}).get(name, default))
    except (TypeError, ValueError):
        return default


def run_mutant(py: str, spec: str, files: list[str], pytest_mode: bool, timeout: int) -> tuple[int, dict | None, str]:
    """(runner exit code, the child's signed mutant report as the parent printed it, last lines)."""
    junit = Path("run") / f"mutant-{secrets.token_hex(6)}.xml"
    cmd = [py, "-X", "dev", "-W", "error", "-I", str(TOOLS / "run_unittest.py"), "--junitxml", str(junit),
           "--timeout", str(timeout), "--mutant", spec, *(["--pytest"] if pytest_mode else []), *files]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True)
    junit.unlink(missing_ok=True)
    lines = p.stdout.decode("utf-8", "replace").splitlines()
    report = None
    for ln in lines:                 # parent lines only: the child's output is relayed with "> " in front
        if ln.startswith("MUTANT: "):
            report = json.loads(ln[len("MUTANT: "):])
    return p.returncode, report, "\n".join(lines[-3:])


def _verdict(spec: str, rc: int, report: dict | None) -> str:
    """'' = killed or not applicable; else the reason the mutant survived (RED)."""
    if report is None:
        return "" if rc != 0 else f"mutant {spec}: no mutant report from the runner"
    if report.get("problems"):
        return f"mutant {spec}: {'; '.join(report['problems'])}"
    if rc != 0:
        return ""
    if not report.get("calls"):
        return f"vacuous test: survives mutant {spec} (the named tests never call {spec.split('@', 1)[1]})"
    if not report.get("applicable"):
        return ""
    return f"vacuous test: survives mutant {spec} (every named test still passes with {spec.split('@', 1)[1]} " \
           f"nulled: {'returning None' if spec.startswith('none') else 'returning the zero value of its type' if spec.startswith('empty') else 'raising KitMutantError'})"


def gate(py: str, check_id: str, files: list[str], pytest_mode: bool, real_s: int) -> int:
    t0 = time.monotonic()
    root = Path.cwd()
    tgts = targets(check_id, files, root)
    exempt = _toml("mutants.toml").get("exempt", {})
    if not tgts:
        if check_id in exempt:
            print(f"MUTANTS: {check_id} exempt (lib-kit/mutants.toml: {exempt[check_id]})")
            return 0
        print(f"RED: mutation: {check_id} covers no product function (no target declared in lib-kit/mutants.toml "
              f"and none named by its test files): nothing proves the tests test the product")
        print("RED-KIND: other")
        return 1
    timeout = max(_budget("mutant_timeout_min_s", 60), _budget("mutant_timeout_factor", 3) * max(real_s, 1))
    bad, n = [], 0
    for t in tgts:
        for kind in KM.KINDS:
            spec = f"{kind}@{t}"
            rc, report, _ = run_mutant(py, spec, files, pytest_mode, timeout)
            n += 1
            why = _verdict(spec, rc, report)
            if why:
                bad.append(why)
                break                      # one survivor makes the check RED; skip the rest of this target
    took = time.monotonic() - t0
    for why in bad:
        print(f"RED: mutation: {check_id} {why}")
    if bad:
        print("RED-KIND: other")
        return 1
    print(f"MUTANTS: {check_id} OK: {n} null mutant(s) of {len(tgts)} target(s) killed in {took:.1f} s "
          f"({', '.join(tgts)})")
    return 0


def main(argv: list[str]) -> int:
    args = argv[1:]
    opts, files, pytest_mode = {}, [], False
    while args:
        a = args.pop(0)
        if a in ("--py", "--id", "--real-s") and args:
            opts[a] = args.pop(0)
        elif a == "--pytest":
            pytest_mode = True
        elif a == "--targets":
            opts[a] = "1"
        else:
            files.append(a)
    if "--id" not in opts or not files or ("--targets" not in opts and "--py" not in opts):
        print("usage: check_mutants.py --py PYTHON --id SNN.k --real-s S [--pytest] FILE[::NAME] ... | "
              "--targets --id SNN.k FILE ...")
        return 2
    if "--targets" in opts:
        print("\n".join(targets(opts["--id"], files, Path.cwd())))
        return 0
    real_s = int(opts.get("--real-s", "1")) if opts.get("--real-s", "1").isdigit() else 1
    return gate(opts["--py"], opts["--id"], files, pytest_mode, real_s)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
