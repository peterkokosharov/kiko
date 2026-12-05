#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Static checks for RULES-N (lib-kit/RULES-N.md). KIT-OWNED; the implementer never edits it.

What and why: each rule N1..N18 was born from a real bug; G1 from a faked "verified"; G2 from a red-team of the
sibling rex kit (a conftest hook that forced pytest's exit status to 0). The rules that a text scan can check are
checked here; the others are checked by the step gates (tests/gates/gNN.sh) - RULES-N.md names
which. A rule is active from the step in ACTIVE_FROM on; before that it only prints "TODO" lines (no failure).
How: gather() reads the tree and git into one dict; collect(tree) runs every rule on it and is pure, so the
selftest feeds the SAME collect() planted bad and good samples (one PATTERNS table for both).
Rust is scanned without comments and without brace-matched `#[cfg(test)] mod name { .. }` blocks only.
History diffs start at the reviewer's "KIT: rust-lib start" commit: the child of the commit pinned in rust/KIT_START
(written by `check_kit.py --freeze-start`) whose subject is exactly that; never found by a subject alone.
Kit inputs (baseline, KIT_START, KIT.sha256) come from the kit copy holding this file (KIT); the tree under test is
env KIKO_TREE (its repo root; gate.sh sets it), default the same checkout.
Usage (from anywhere):  python3 -I lib-kit/tools/check_rules.py --step S04     (gate.sh calls it)
                        python3 -I lib-kit/tools/check_rules.py --selftest     (bad samples caught, good ones not)
Last line: "RULES: OK" or "RULES: RED"; exit 0 / 1. Standard library only.
"""
import ast
import configparser
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]            # rust/ of the kit copy (CI: the trusted KIT_BASE copy)
REPO = Path(os.environ.get("KIKO_TREE") or KIT.parent).resolve()   # repo root of the tree under test
RUST = REPO / "rust"
START_PIN = "rust/KIT_START"            # kit file: sha of the commit the start commit was made on
START_SUBJECT = "KIT: rust-lib start"   # exact subject, and only as the child of the pinned commit
ACTIVE_FROM = {"N1": 3, "N2": 1, "N3": 4, "N4": 99, "N5": 4, "N6": 4, "N11": 4, "N13": 4, "N14": 4,
               "N16": 7, "N17": 1, "N18": 1, "R12": 4, "G1": 1, "G2": 1, "G3": 1, "G4": 1, "G5": 1}
# N4 = 99: never active in this kit (S01-S12, no ABI 1.1 section); kept with its selftest. rexlib phase: rex/rust/.
# Pre-existing test files (present at the base commit) in these folders: no line may be added or removed (a test
# can be neutralised by an added `return` as well as by a deleted assert). Exception: conftest.py may gain new
# top-level functions/fixtures and imports (checked with ast, conftest_problems). The executor's gate scripts and the
# kit folders below rust/tests/ are not "tests" here (kit paths are hash-checked by check_kit.py).
N17_TESTS = ("gateway/tests/kiko", "rust/tests")
N17_NOT = ("rust/tests/gates/", "rust/tests/golden/", "rust/tests/lib/")
N17_KIT = ("gateway/tests/kiko/test_kikolib_stdlib_only.py", "rust/tests/py/kktest.py", "rust/tests/py/test_s01_abi.py",
           "rust/tests/curl/lib.sh")   # kit files: changed only in reviewed "KIT:" commits, hash-checked
# Kit paths are hash-protected by check_kit.py; their text (rules, docs, this file) must not trip N18.
N18_EXCLUDE = ("rust/lib-kit/", "rust/tests/golden/", "rust/tests/lib/", "rust/docs/", ".github/")
N18_OWN_CI = "rust/ci/kernel.yml"   # the executor's CI matrix (S12; the reviewer installs it in .github/): scanned
BASELINE = "tests/golden/baseline-counts.json"   # kit: minimum passed tests per base-gate suite (rust/ relative)

PATTERNS = {
    "N2": r"from_utf8_unchecked|\btransmute(_copy)?\b|\bmem::forget\b|\bforget\s*\(",
    "N3": r"(Instant::now\(\)|\belapsed\(\)|\b\w*_(ms|secs)\b|\bDuration\b[^;]*\))\s*[+*]=?\s*[\w(]",
    "N5": r"Duration::(from_\w+|new)\s*\(",
    "N6": r"\bsleep(_ms)?\s*\(|\bpark_timeout\s*\(",
    "N13": r"\bsleep\s+([0-9.]|[\"']?\$)",
    "N14": r"^\s*budget\s+\S+\s+\S+\s+[0-9]|\b(MAX|LIMIT|BUDGET)_\w+\s*=\s*[0-9]",
    "N16": r"\b(target_os|target_family|target_vendor|target_env|unix|windows)\b",
    "N17_conftest": r"collect_ignore|pytest_collection_modifyitems|pytest_ignore_collect|pytest_deselected|"
                    r"\bskip|xfail|addopts|-p\s+no:|pytest_pyfunc_call|pytest_runtest_|autouse|load_tests",
    "N18_rs": r"(?i)#!?\[\s*(ignore|allow|expect)\b|cfg_attr\s*\(.*\b(ignore|allow|expect)\b",
    # a cfg that switches code or tests off: always false, or "only when not testing"
    "N18_cfg": r"\bcfg(_attr)?\s*!?\s*\(\s*(any\s*\(\s*\)|false\b|FALSE\b|not\s*\(\s*(test|all\s*\(\s*\))\s*\))",
    "N18_py": r"(?i)pytest\.(mark\.)?(skip|skipif|xfail)|importorskip|unittest\.skip|skiptest|"
              r"\bskip(if|unless)?\s*\(|@\w*\.?skip|expectedfailure|collect_ignore|pytest_collection_modifyitems|"
               r"pytest_ignore_collect|rustflags|pytest_pyfunc_call|pytest_runtest_\w*|\bload_tests\b|"
              r"pluginmanager|\batexit\b|junitxml|"
              r"\b\w*(TestCase|Test\w*)\.run\s*=(?!=)|setattr\s*\([^)]*[\"']run[\"']",
    "N18_any": r"(?i)rustflags|-A\s*clippy|-A\s*warnings|--cap-lints|--skip\b|--deselect|--ignored\b|"
               r"\s-k\s+[\"']?not\b|-p\s+no:|\baddopts\b|\bskip_\w*=|continue-on-error|\|\|\s*(true|:)\s*$|"
               r"\bCARGO_PROFILE_|\bCARGO_HOME\b|^\s*\[\s*(patch|replace)\b|\bpytest_pyfunc_call\b|"
               r"\bpytest_runtest_\w*|^\s*(python_files|python_functions|python_classes|testpaths)\s*=|"
               r"\bload_tests\b",
    "N18_static": r"#!?\[\s*(ignore|expect)\b|#!?\[\s*allow\s*\((?!unsafe_code\))|cfg_attr\s*\(.*\b(ignore|allow)\b",
    "N18_out": r"(?i)\b[1-9][0-9]* (skipped|xfailed|xpassed|ignored|deselected)\b|skipped=[1-9]|SKIPPED \[|"
               r"\bXFAIL\b|expected failures=[1-9]|\bRan 0 tests?\b|\bno tests ran\b|\bcollected 0\b",
}
# G1: a gate script is exactly this grammar (in this order; '#' comment lines and blank lines anywhere):
#   #!/usr/bin/env bash            (line 1)
#   set -euo pipefail
#   cd "$(git rev-parse --show-toplevel)/rust"
#   then EITHER the kit skeleton:  echo "NOT IMPLEMENTED: tests/gates/gNN.sh"  and  exit 1
#   OR:  source tests/lib/check.sh, one or more `check SNN.k -- <command>` (NN = the file's step), check_done (last)
# A command is plain words: letters, digits and _ . / = : , + @ % * - (no quotes, $, ;, |, &, <, >, (, ), {, },
# backslash, backtick) of one of four shapes (WHITELIST, same as tests/lib/check.sh, which also checks it at run
# time): `python3 -X dev -W error FILE.py...` (FILE = tests/**/test_*.py, a unittest file),
# `python3 -X dev -W error -m pytest -q FILE[::NAME]...` (FILE = tests/**/test_*.py or ../gateway/tests/**/test_*.py),
# `cargo test` with arguments from G1_CARGO_* only, `bash tests/gates/gNN.sh` (frozen, listed in lib-kit/KIT.sha256);
# every file bound to the check's own step (G1_* binding below). So a gate cannot print, define functions, redirect, run a second command, hide one, or run a
# command that tests nothing; gate.sh then demands one token-signed OK line per check line.
G1_SHEBANG = "#!/usr/bin/env bash"
G1_HEAD = ("set -euo pipefail", 'cd "$(git rev-parse --show-toplevel)/rust"')
G1_SOURCE = "source tests/lib/check.sh"
G1_PREFIX = "S"
G1_GATE = re.compile(r"g(\d\d)\.sh$")
G1_SKELETON = 'echo "NOT IMPLEMENTED: tests/gates/g{nn}.sh"'
G1_WORD = re.compile(r"^[A-Za-z0-9_./=:,+@%*-]+$")
G1_PY = ["-X", "dev", "-W", "error"]
# Binding (2026-12-05 red-team: a check line ran a kit script or another step's passing test and came out GREEN):
# a check line of step SNN may only run that step's own test files, named after the step (lib-kit/HANDOFF.md 2.3):
#   tests/py/test_gNN_<name>.py (unittest or pytest), ../gateway/tests/kiko/test_gNN_<name>.py (pytest),
#   tests/gNN_<name>.rs (cargo test --test gNN_<name>); bash only `bash tests/gates/gNN.sh` (no arguments, frozen
#   by the reviewer = listed in lib-kit/KIT.sha256). Kit library scripts (tests/lib/*.sh, tests/curl/lib.sh,
#   lib-kit/**) are never a check command. The {nn} below is the step number of the check id.
G1_UNITTEST_FILE = r"^tests/py/test_g{nn}_[A-Za-z0-9_]+\.py$"
G1_PYTEST_FILE = r"^(tests/py|\.\./gateway/tests/kiko)/test_g{nn}_[A-Za-z0-9_]+\.py(::[A-Za-z0-9_]+)?$"
G1_CARGO_FLAGS = {"--release", "--locked", "--offline", "-q", "--quiet"}
G1_CARGO_TEST = r"^g{nn}_[a-z0-9_]+$"
G1_BASH = "tests/gates/g{nn}.sh"
# G2: files that configure or extend pytest. Any executor change to them is RED, except that a conftest.py or other
# .py file may change as long as it binds no new top-level name starting "pytest_" (a hook or pytest_plugins,
# defined or imported) and adds no star import (that could import hooks unseen).
G2_ALWAYS = ("sitecustomize.py", "usercustomize.py", "pytest.ini", ".pytest.ini")
G2_INI = ("tox.ini", "setup.cfg")
G2_INI_SECTIONS = ("pytest", "tool:pytest")
CODE_EXT = (".rs", ".py", ".sh", ".toml", ".yml", ".yaml", ".cfg", ".ini", ".txt", ".json", "Makefile",
            "Containerfile", "Dockerfile", ".env")


# ---- Rust source scanning ------------------------------------------------------------------------------------
def _skip_literal(s: str, i: int) -> int:
    """If s[i] starts a string/char literal, return the index after it, else i."""
    m = re.match(r'b?r(#*)"', s[i:i + 40]) if s[i] in "br" and (i == 0 or not (s[i - 1].isalnum() or
                                                                               s[i - 1] == "_")) else None
    if m:
        end = s.find('"' + m.group(1), i + m.end())
        return len(s) if end < 0 else end + 1 + len(m.group(1))
    if s[i] == '"' or (s[i] == "b" and s[i + 1:i + 2] == '"'):
        j = i + (2 if s[i] == "b" else 1)
        while j < len(s) and s[j] != '"':
            j += 2 if s[j] == "\\" else 1
        return j + 1
    if s[i] == "'":
        if s[i + 1:i + 2] == "\\":
            end = s.find("'", i + 2)
            return i if end < 0 or end - i > 12 else end + 1
        if s[i + 2:i + 3] == "'":
            return i + 3
    return i


def strip_comments(text: str) -> str:
    """Rust text without // and (nested) /* */ comments; strings kept; newlines kept (line numbers stay)."""
    out, i, n = [], 0, len(text)
    while i < n:
        j = _skip_literal(text, i)
        if j != i:
            out.append(text[i:j])
            i = j
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if text.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif text.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    out.append("\n" if text[i] == "\n" else "")
                    i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def match_close(code: str, i: int) -> int:
    """code[i] is '{' or '('; index of its matching closer (literals skipped), or -1."""
    pairs = {"{": "}", "(": ")"}
    opener, closer, depth = code[i], pairs[code[i]], 0
    while i < len(code):
        j = _skip_literal(code, i)
        if j != i:
            i = j
            continue
        if code[i] == opener:
            depth += 1
        elif code[i] == closer:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def strip_test_mods(code: str) -> str:
    """Remove only brace-matched `#[cfg(test)] mod name { ... }` blocks (keep newlines)."""
    pat = re.compile(r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]\s*(#\[[^\]]*\]\s*)*(pub(\([^)]*\))?\s+)?mod\s+\w+\s*\{")
    pos = 0
    while (m := pat.search(code, pos)) is not None:
        end = match_close(code, m.end() - 1)
        if end < 0:
            break
        code = code[:m.start()] + re.sub(r"[^\n]", "", code[m.start():end + 1]) + code[end + 1:]
        pos = m.start() + 1
    return code


def _code(text: str) -> str:
    return strip_test_mods(strip_comments(text))


def _hits(files: dict[str, str], pattern: str, skip: tuple[str, ...] = (), raw: bool = False) -> list[str]:
    out = []
    for name, text in files.items():
        if name in skip:
            continue
        for i, line in enumerate((text if raw else _code(text)).splitlines(), 1):
            if re.search(pattern, line):
                out.append(f"{name}:{i}: {line.strip()[:100]}")
    return out


def _lineno(code: str, pos: int) -> int:
    return code.count("\n", 0, pos) + 1


# ---- rules ---------------------------------------------------------------------------------------------------
def n1_guard(files: dict[str, str]) -> list[str]:
    """Every extern fn (exported or not) body is exactly one guard(..)/guard_or(..) call; no_mangle only on those."""
    out = []
    for name, text in files.items():
        code = _code(text)
        for m in re.finditer(r'\bextern\s*("[^"]*")?\s*fn\s+(\w+)', code):
            k = m.end()
            while k < len(code) and code[k] not in "{;":
                k = match_close(code, k) + 1 if code[k] == "(" else k + 1
            if k >= len(code) or code[k] == ";":
                continue
            end = match_close(code, k)
            body = code[k + 1:end].strip()
            g = re.match(r"((\w+::)*)(guard|guard_or)\s*(::\s*<[^>]*>\s*)?\(", body)
            close = match_close(body, g.end() - 1) if g else -1
            if not g or close < 0 or body[close + 1:].strip() not in ("", ";"):
                out.append(f"{name}:{_lineno(code, m.start())}: {m.group(2)} body is not exactly one guard(..) call")
        for m in re.finditer(r"#\[\s*(unsafe\s*\(\s*)?(no_mangle|export_name)\b[^\]]*\]", code):
            rest = code[m.end():]
            rest = re.sub(r"^(\s*#\[[^\]]*\])*", "", rest)
            if not re.match(r'\s*(pub(\([^)]*\))?\s+)?(unsafe\s+)?extern\b', rest):
                out.append(f"{name}:{_lineno(code, m.start())}: no_mangle/export_name on an item that is not "
                           f"an extern fn")
    return out


def n3_arith(files: dict[str, str]) -> list[str]:
    scope = {k: v for k, v in files.items()
             if re.match(r"src/(retry|client|transfer|limits)\.rs|src/ffi/client\.rs", k)}
    return _hits(scope, PATTERNS["N3"])


def n4_names(header: str) -> list[str]:
    """Timeout field names, only inside the '---- ABI 1.1' sections of the header (ABI 1.0 names are frozen)."""
    out, on = [], False
    for i, line in enumerate(header.splitlines(), 1):
        if "/* ----" in line:
            on = "ABI 1.1" in line
        if on:
            out += [f"kiko_kernel.h:{i}: field {b}: name it *_idle_ms or *_total_ms"
                    for b in re.findall(r"\b(\w*(?:timeout|deadline)\w*)\s*[;,)]", line)
                    if not b.endswith(("_idle_ms", "_total_ms"))]
    return out


def n11_handles(files: dict[str, str], py: dict[str, str]) -> list[str]:
    """Handle structs (any visibility, repr(C) or not) start with magic: u32; Python never uses c_void_p."""
    out, codes = [], {k: _code(v) for k, v in files.items()}
    handles = set()
    for code in codes.values():
        handles.update(re.findall(r"\*mut\s*\*mut\s+(\w+)", code))
        handles.update(re.findall(r"(?:Box|Arc)::into_raw\s*\(\s*(?:Box|Arc)::new\s*\(\s*(\w+)", code))
    for name, code in codes.items():
        for m in re.finditer(r"((?:#\[[^\]]*\]\s*)*)(pub(\([^)]*\))?\s+)?struct\s+(\w+)\s*(<[^>{]*>)?\s*\{"
                             r"\s*(\w+)\s*:\s*(\w+)", code):
            sname, first = m.group(4), (m.group(6), m.group(7))
            is_handle = sname in handles or (sname.startswith("Kk") and "repr(C)" not in m.group(1))
            if is_handle and first != ("magic", "u32"):
                out.append(f"{name}:{_lineno(code, m.start())}: handle {sname} must start with 'magic: u32'")
    for name, text in py.items():
        out += [f"{name}:{i}: c_void_p (use a typed POINTER)" for i, line in enumerate(text.splitlines(), 1)
                if "c_void_p" in line.split("#", 1)[0]]
    return out


def n16_platform(files: dict[str, str]) -> list[str]:
    out = []
    for name, text in files.items():
        if name == "src/platform.rs":
            continue
        code = _code(text)
        for m in re.finditer(r"\bcfg(_attr)?\s*!?\s*\(", code):
            end = match_close(code, m.end() - 1)
            if end > 0 and re.search(PATTERNS["N16"], code[m.end():end]):
                out.append(f"{name}:{_lineno(code, m.start())}: platform cfg outside src/platform.rs")
    return out


def _top_names(tree: ast.Module) -> set[str]:
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        for t in getattr(node, "targets", []) + ([node.target] if isinstance(node, ast.AnnAssign) else []):
            names.update(n.id for n in ast.walk(t) if isinstance(n, ast.Name))
    return names


def conftest_problems(name: str, old: str, new: str) -> list[str]:
    """A pre-existing conftest.py may only GAIN imports and new top-level functions (fixtures, helpers): every old
    top-level statement stays as it was and in order; a new function may not reuse an old name, be a pytest_ hook or
    be autouse."""
    try:
        old_t, new_t = ast.parse(old), ast.parse(new)
    except SyntaxError as exc:
        return [f"{name}: does not parse ({exc.msg})"]
    old_d = [ast.dump(n) for n in old_t.body]
    old_names, out, i = _top_names(old_t), [], 0
    for node in new_t.body:
        if i < len(old_d) and ast.dump(node) == old_d[i]:
            i += 1
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(f"{name}:{node.lineno}: only new functions/fixtures and imports may be added to a conftest")
        elif node.name in old_names or node.name.startswith("pytest_"):
            out.append(f"{name}:{node.lineno}: '{node.name}' redefines a name or is a pytest hook")
        elif "autouse" in ast.dump(ast.Module(body=node.decorator_list, type_ignores=[])):
            out.append(f"{name}:{node.lineno}: autouse fixture '{node.name}' (changes every old test)")
    if i < len(old_d):
        out.append(f"{name}: a pre-existing top-level statement was changed, moved or removed")
    return out


def n17_tests(numstat: str, added: dict[str, list[str]], conftests: dict[str, tuple[str, str]]) -> list[str]:
    """Pre-existing tests: no line added or removed (renames = delete); conftest.py: see conftest_problems."""
    out = []
    for ln in numstat.splitlines():
        parts = ln.split("\t")
        if len(parts) != 3 or parts[2] in N17_KIT or parts[2].startswith(N17_NOT):
            continue
        if parts[2].endswith("conftest.py"):
            if parts[1] != "0":
                out.append(f"pre-existing conftest lost lines: {parts[2]}")
        elif parts[0] != "0" or parts[1] != "0":
            out.append(f"pre-existing test changed or deleted (+{parts[0]} -{parts[1]} lines): {parts[2]} "
                       f"(new tests go into new files)")
    for name, (old, new) in conftests.items():
        out += conftest_problems(name, old, new)
    for name, lines in added.items():
        if name.endswith("conftest.py"):
            out += [f"{name}: conftest filters or rewires tests: {ln[:90]}" for ln in lines
                    if re.search(PATTERNS["N17_conftest"], ln)]
    return out


def n18_markers(added: dict[str, list[str]], src: dict[str, str], test_py: dict[str, str]) -> list[str]:
    out = []
    for name, lines in added.items():
        if (name.startswith(N18_EXCLUDE) and name != N18_OWN_CI) or not name.endswith(CODE_EXT):
            continue
        pats = [PATTERNS["N18_any"]] + ([PATTERNS["N18_rs"], PATTERNS["N18_cfg"]] if name.endswith(".rs") else []) + \
            ([PATTERNS["N18_py"]] if name.endswith(".py") else [])
        note = "//" if name.endswith(".rs") else "#"      # a pure comment line changes nothing
        out += [f"added in {name}: {ln.strip()[:90]}" for ln in lines
                if not ln.lstrip().startswith(note) and any(re.search(p, ln) for p in pats)]
    out += _hits(src, PATTERNS["N18_static"]) + _hits(src, PATTERNS["N18_cfg"])
    out += [f"allow(unsafe_code) outside src/ffi/: {h}" for h in _hits(src, r"allow\s*\(\s*unsafe_code")
            if not h.startswith("src/ffi/")]
    out += _hits(test_py, PATTERNS["N18_py"], raw=True)
    return out


def r12_headers(files: dict[str, str]) -> list[str]:
    return [f"{name}: missing SPDX/Copyright/AI models header (RULES 12)" for name, text in files.items()
            if not any("SPDX-License-Identifier: MIT" in h for h in text.splitlines()[:5])]


def _dotted(path: str) -> bool:
    """True if a relative path has a '.' or '..' part (after the one allowed leading ../gateway/tests/)."""
    rest = path[3:] if path.startswith("../gateway/tests/") else path
    return "/../" in f"/{rest}/" or "/./" in f"/{rest}/"


def g1_command(words: list[str], kit_listed: frozenset[str] | None = None, nn: str = "??",
               root: Path | None = None, sums: dict[str, str] | None = None) -> tuple[str, str]:
    """(kind, '') if the words of a check command of step nn are one of the whitelisted shapes bound to that step
    (G1), else ('', reason). kind: unittest | pytest | cargo | gate. With root (the tree's rust/ folder) the named
    files must exist; with sums (path -> sha256 of KIT.sha256) a bash gate script must still have its listed sha256."""
    if not words:
        return "", "no command"
    bad = [w for w in words if not G1_WORD.match(w)]
    if bad:
        return "", f"not a plain word: {bad[0][:30]} (no quotes, $, ;, |, &, <, >, brackets, backslash)"
    head, rest = words[0], words[1:]
    if head == "python3":
        if rest[:4] != G1_PY:
            return "", "python3: only 'python3 -X dev -W error FILE.py...' or '... -m pytest -q FILE...' (N12)"
        rest, kind = rest[4:], "unittest"
        pat, what = G1_UNITTEST_FILE, f"tests/py/test_g{nn}_*.py (a file of step S{nn})"
        if rest[:1] == ["-m"]:
            if rest[:3] != ["-m", "pytest", "-q"]:
                return "", "python3 -m: only '-m pytest -q FILE...' (no other module, no -p, -c, --co, -k, -h)"
            rest, pat, kind = rest[3:], G1_PYTEST_FILE, "pytest"
            what = f"tests/py/test_g{nn}_*.py or ../gateway/tests/kiko/test_g{nn}_*.py[::NAME] (files of step S{nn})"
        if not rest:
            return "", "python3: no test file"
        wrong = [f for f in rest if not re.match(pat.format(nn=nn), f) or _dotted(f)]
        if wrong:
            return "", f"'{wrong[0]}' is not {what}"
        if len(set(rest)) != len(rest):
            return "", "a test file named twice"
        missing = [f for f in rest if root is not None and not (root / f.split("::")[0]).is_file()]
        return ("", f"'{missing[0]}' does not exist") if missing else (kind, "")
    if head == "cargo":
        why = _g1_cargo(rest, nn, root)
        return ("", why) if why else ("cargo", "")
    if head == "bash":
        want = G1_BASH.format(nn=nn)
        if rest != [want]:
            return "", (f"bash: only 'bash {want}' with no arguments (the step's own gate, frozen by the reviewer); "
                        f"kit library scripts and arguments are never allowed")
        if f"rust/{want}" not in (kit_listed or frozenset()):
            return "", f"bash: {want} is not frozen (not listed in lib-kit/KIT.sha256)"
        if root is not None and sums is not None:
            f = root / want
            have = hashlib.sha256(f.read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest() \
                if f.is_file() else ""
            if have != sums.get(f"rust/{want}"):
                return "", f"bash: {want} differs from its sha256 in lib-kit/KIT.sha256"
        return "gate", ""
    return "", (f"'{head}' is not an allowed check command (python3 -X dev -W error FILES, python3 -X dev -W error "
                f"-m pytest -q FILES, cargo test --test g{nn}_NAME, bash tests/gates/g{nn}.sh)")


def _g1_cargo(rest: list[str], nn: str, root: Path | None) -> str:
    if rest[:1] != ["test"]:
        return "cargo: only 'cargo test [allowed args] --test gNN_NAME'"
    i, args, tests = 0, rest[1:], []
    while i < len(args):
        a = args[i]
        if a == "--test":
            if i + 1 >= len(args) or not re.match(G1_CARGO_TEST.format(nn=nn), args[i + 1]):
                return f"cargo test --test: needs a test target g{nn}_NAME of step S{nn}"
            tests.append(args[i + 1])
            i += 2
            continue
        if a not in G1_CARGO_FLAGS:
            return (f"cargo test argument '{a}' is not allowed (no --lib, filter, --no-run, --, --list, features; "
                    f"only {sorted(G1_CARGO_FLAGS)} and --test g{nn}_NAME)")
        i += 1
    if not tests:
        return f"cargo test: needs at least one --test g{nn}_NAME (the step's own tests/g{nn}_NAME.rs)"
    missing = [t for t in tests if root is not None and not (root / "tests" / f"{t}.rs").is_file()]
    return f"tests/{missing[0]}.rs does not exist" if missing else ""


def g1_gate(name: str, text: str, kit_listed: frozenset[str] | None = None, root: Path | None = None) -> list[str]:
    """One gate script against the G1 grammar (see G1_* above)."""
    m = G1_GATE.search(name)
    nn = m.group(1) if m else "??"
    lines = text.split("\n")
    if lines[0] != G1_SHEBANG:
        return [f"{name}:1: first line must be '{G1_SHEBANG}'"]
    body = [(i, ln) for i, ln in enumerate(lines[1:], 2) if ln.strip() and not ln.startswith("#")]
    out = [f"{name}:{i}: carriage return / leading blank" for i, ln in body if "\r" in ln or ln != ln.lstrip()]
    seq = [ln for _, ln in body]
    if seq[:2] != list(G1_HEAD):
        return out + [f"{name}: must start with the lines {G1_HEAD[0]!r} and {G1_HEAD[1]!r}"]
    rest = body[2:]
    if [ln for _, ln in rest] == [G1_SKELETON.format(nn=nn), "exit 1"]:
        return out                                            # the kit skeleton, not written yet
    if not rest or rest[0][1] != G1_SOURCE:
        return out + [f"{name}: third line must be '{G1_SOURCE}'"]
    if rest[-1][1] != "check_done" or len(rest) < 3:
        return out + [f"{name}: needs at least one check line and 'check_done' as the last line"]
    seen = set()
    for i, ln in rest[1:-1]:
        words = ln.split(" ")
        if len(words) < 4 or words[0] != "check" or words[2] != "--" or "" in words:
            out.append(f"{name}:{i}: only 'check {G1_PREFIX}{nn}.k -- <command>' lines here: {ln[:80]}")
            continue
        if not re.fullmatch(rf"{G1_PREFIX}{nn}\.[0-9]+", words[1]):
            out.append(f"{name}:{i}: id {words[1]} is not an id of step {G1_PREFIX}{nn}")
        if words[1] in seen:
            out.append(f"{name}:{i}: id {words[1]} checked twice")
        seen.add(words[1])
        _, why = g1_command(words[3:], kit_listed, nn, root)
        if why:
            out.append(f"{name}:{i}: {why}: {ln[:80]}")
    return out


def g1_gates(gates: dict[str, str], kit_listed: frozenset[str] | None = None, root: Path | None = None) -> list[str]:
    """Gate scripts are exactly the G1 grammar: fixed lines, check lines, check_done; nothing else."""
    return [p for name, text in gates.items() for p in g1_gate(name, text, kit_listed, root)]


def _pytest_names(text: str | None) -> tuple[set[str], bool]:
    """Top-level names starting 'pytest_' bound in a Python text (def, class, assignment, import, from-import) and
    whether it has a star import. None (no file) binds nothing. Raises SyntaxError if it does not parse."""
    if text is None:
        return set(), False
    names, star = set(), False
    for node in ast.parse(text).body:
        bound: list[str] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound = [node.name]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                star = star or a.name == "*"
                bound.append(a.asname or a.name.split(".")[0])
        else:
            for tg in getattr(node, "targets", []) + [getattr(node, "target", None)]:
                if isinstance(tg, ast.AST):
                    bound += [n.id for n in ast.walk(tg) if isinstance(n, ast.Name)]
        names.update(b for b in bound if b.startswith("pytest_"))
    return names, star


def _ini_pytest(text: str | None) -> dict:
    if text is None:
        return {}
    cp = configparser.ConfigParser(interpolation=None)
    cp.read_string(text)
    return {sec: dict(cp[sec]) for sec in G2_INI_SECTIONS if cp.has_section(sec)}


def _toml_pytest(text: str | None):
    return None if text is None else tomllib.loads(text).get("tool", {}).get("pytest")


def g2_pytest(files: dict[str, tuple[str | None, str | None]]) -> list[str]:
    """G2: files the implementer added, changed or deleted since the start: name -> (old text, new text)."""
    out = []
    for name, (old, new) in sorted(files.items()):
        base = name.rsplit("/", 1)[-1]
        try:
            if base in G2_ALWAYS or base.endswith(".pth"):
                out.append(f"{name}: pytest/interpreter start-up file added, changed or deleted")
            elif base in G2_INI:
                if _ini_pytest(old) != _ini_pytest(new):
                    out.append(f"{name}: [pytest]/[tool:pytest] section added or changed")
            elif base == "pyproject.toml":
                if _toml_pytest(old) != _toml_pytest(new):
                    out.append(f"{name}: [tool.pytest*] changed")
            elif base.endswith(".py") and new is not None:
                had, had_star = _pytest_names(old)
                names, star = _pytest_names(new)
                out += [f"{name}: binds pytest hook/plugin name '{n}' at module top level" for n in sorted(names - had)]
                if star and not had_star:
                    out.append(f"{name}: star import (could bind pytest hooks unseen)")
        except (SyntaxError, ValueError, configparser.Error, tomllib.TOMLDecodeError) as exc:
            out.append(f"{name}: does not parse ({str(exc)[:60]}); a config/hook file must parse")
    return out


# G3: runtime tricks in test and support code (2026-12-05 red-team: a test wrote the JUnit file and left with
# os._exit(0); a test patched the runner through sys.modules['__main__']; rex: pytest.exit placeholder, hooks bound via
# globals()/exec). An AST scan of every .py file the implementer added or changed below rust/tests/ and gateway/tests/
# (findings already in the start version of a file are not counted). Dynamic spellings still pass: the reviewer reads.
G3_SCOPE = ("rust/tests/", "gateway/tests/")
G3_CALLS = {"globals", "locals", "vars", "exec", "eval", "compile", "__import__", "breakpoint", "exit", "quit"}
G3_MODULES = {"importlib", "runpy", "_pytest", "__main__", "builtins", "pluggy", "code", "codeop", "inspect"}
G3_ATTRS = {"_exit": "os._exit (ends the process without results)", "_getframe": "frame access",
            "f_back": "frame access", "f_globals": "frame access", "f_locals": "frame access",
            "f_builtins": "frame access", "tb_frame": "frame access", "gi_frame": "frame access",
            "cr_frame": "frame access", "__globals__": "function globals", "__builtins__": "builtins",
            "__code__": "code object", "__closure__": "closure", "get_objects": "gc object walk",
            "get_referrers": "gc object walk", "get_referents": "gc object walk", "modules": "sys.modules",
            "__dict__": "namespace dict", "__subclasses__": "class walk"}
G3_PROTECTED = {"unittest", "pytest", "_pytest", "sys", "builtins", "__main__", "atexit", "importlib", "kktest", "os",
                "signal", "gc", "inspect", "subprocess"}
G3_PATH = re.compile(r"(?i)junit|^(\./)?run(/.*)?$|(^|/)rust/run(/|$)|^/proc(/|$)")


def _main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare) or len(node.test.ops) != 1:
        return False
    parts = [node.test.left] + node.test.comparators
    return isinstance(node.test.ops[0], ast.Eq) and \
        {type(p).__name__ for p in parts} == {"Name", "Constant"} and \
        any(isinstance(p, ast.Name) and p.id == "__name__" for p in parts) and \
        any(isinstance(p, ast.Constant) and p.value == "__main__" for p in parts)


def _root(node: ast.AST) -> str:
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else ""


def g3_findings(text: str) -> list[tuple[str, int]]:
    """(finding, line) of the runtime tricks G3 forbids in one Python text (see G3_* above)."""
    tree = ast.parse(text)
    guarded = {id(n) for top in tree.body if _main_guard(top) for n in ast.walk(top)}
    imported = set(G3_PROTECTED)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imported |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imported |= {a.asname or a.name for a in n.names}
    out: list[tuple[str, int]] = []

    def hit(msg: str, n: ast.AST) -> None:
        out.append((msg, getattr(n, "lineno", 0)))

    for n in ast.walk(tree):
        g = id(n) in guarded
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] in G3_MODULES:
                    hit(f"imports {a.name}", n)
        elif isinstance(n, ast.ImportFrom):
            mod = (n.module or "").split(".")[0]
            if mod in G3_MODULES:
                hit(f"imports from {n.module}", n)
            for a in n.names:
                if a.name in G3_ATTRS or a.name in {"exit", "argv"} and mod in {"os", "sys", "pytest"} or a.name == "*":
                    hit(f"imports {a.name} from {n.module}", n)
        elif isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id in G3_CALLS and not (g and f.id in {"exit", "quit"}):
                hit(f"calls {f.id}() (binds names / ends the run / runs hidden code)", n)
            if isinstance(f, ast.Name) and f.id in {"setattr", "delattr"} and n.args:
                tgt = n.args[0]
                if isinstance(tgt, ast.Constant) or _root(tgt) in imported:
                    hit(f"{f.id}() on a module or class it imported (monkeypatching)", n)
                elif len(n.args) > 1 and isinstance(n.args[1], ast.Constant) and \
                        str(n.args[1].value).startswith(("pytest_", "load_tests", "run", "add", "_keep")):
                    hit(f"{f.id}() binds {n.args[1].value!r}", n)
            if isinstance(f, ast.Attribute) and f.attr in {"setattr", "delattr", "patch", "object", "setitem"} and \
                    n.args and (isinstance(n.args[0], ast.Constant) and
                                str(n.args[0].value).split(".")[0] in G3_PROTECTED | {"run_unittest"}
                                or _root(n.args[0]) in G3_PROTECTED):
                hit(f"patches {ast.unparse(n.args[0])[:40]} (runner, interpreter or kit)", n)
            if isinstance(f, ast.Attribute) and f.attr in {"insert", "extend", "__setitem__", "clear", "remove"} \
                    and isinstance(f.value, ast.Attribute) and f.value.attr == "path" and _root(f.value) == "sys":
                hit(f"sys.path.{f.attr}() (module shadowing; only append is allowed)", n)
        elif isinstance(n, ast.Attribute):
            if n.attr in G3_ATTRS:
                hit(f"uses .{n.attr} ({G3_ATTRS[n.attr]})", n)
            elif n.attr == "exit" and not (g and _root(n) == "sys"):
                hit(f"{ast.unparse(n)[:30]} (sys.exit only inside `if __name__ == \"__main__\":`; never pytest.exit)", n)
            elif n.attr == "argv" and _root(n) == "sys" and not g:
                hit("sys.argv outside `if __name__ == \"__main__\":` (the runner's command line)", n)
        elif isinstance(n, ast.Raise) and n.exc is not None and not g and \
                _root(n.exc) in {"SystemExit", "KeyboardInterrupt", "GeneratorExit"}:
            hit(f"raise {_root(n.exc)} outside `if __name__ == \"__main__\":`", n)
        elif isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Delete)):
            targets = n.targets if isinstance(n, (ast.Assign, ast.Delete)) else [n.target]
            for t in targets:
                for e in ast.walk(t):
                    if isinstance(e, (ast.Attribute, ast.Subscript)) and _root(e) in imported:
                        hit(f"assigns {ast.unparse(e)[:40]} (monkeypatches a module or class it imported)", n)
                        break
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            if n.value == "__main__" and not g:
                hit("'__main__' outside the `if __name__ == \"__main__\":` line", n)
            elif G3_PATH.search(n.value):
                hit(f"path {n.value[:40]!r} (run/ and JUnit files belong to the kit)", n)
    return out


def g3_tricks(files: dict[str, tuple[str | None, str | None]]) -> list[str]:
    out = []
    for name, (old, new) in sorted(files.items()):
        if not name.startswith(G3_SCOPE) or not name.endswith(".py") or new is None:
            continue
        try:
            had = {m for m, _ in g3_findings(old)} if old else set()
            out += [f"{name}:{ln}: {m}" for m, ln in g3_findings(new) if m not in had]
        except SyntaxError as exc:
            out.append(f"{name}: does not parse ({exc.msg})")
    return out


# G5: vacuous or swallowed assertions in test code (round 3, 2026-12-05, breaker G2). The same files as G3 (added or
# changed .py below rust/tests/ and gateway/tests/; findings already in the start version are not counted):
#   - an assertion that cannot fail: assertTrue/assert on a truthy constant, assertFalse on a falsy one,
#     assertEqual/assertIs/... (or `assert a == a`) whose two sides are the same literal or the same name;
#   - an assertion whose failure is swallowed: an assert, self.assert* or self.fail inside `try:` whose handler catches
#     AssertionError, Exception, BaseException or everything (bare except) and neither re-raises nor calls fail().
#     `except ImportError: self.fail(...)` (the honest RED pattern of a tests commit) is not a finding.
# Cheap AST checks only; weaker tests (asserting a constant the code also returns, ...) are the reviewer's job.
G5_TRUE = {"assertTrue", "assert_", "failUnless", "assertIsNotNone"}
G5_FALSE = {"assertFalse", "failIf", "assertIsNone"}
G5_SAME = {"assertEqual", "assertEquals", "failUnlessEqual", "assertIs", "assertAlmostEqual", "assertAlmostEquals",
           "assertCountEqual", "assertListEqual", "assertTupleEqual", "assertDictEqual", "assertSetEqual",
           "assertSequenceEqual", "assertMultiLineEqual", "assertGreaterEqual", "assertLessEqual", "assertIn"}
G5_CATCH_ALL = {"AssertionError", "Exception", "BaseException"}


def _g5_constant_holds(name: str, v) -> bool:
    """An assertion method called on a constant that always passes."""
    if name in ("assertIsNotNone", "assertIsNone"):
        return (v is None) == (name == "assertIsNone")
    return name in G5_TRUE and bool(v) or name in G5_FALSE and not v


def _g5_simple(n: ast.AST) -> bool:
    """A literal or a plain (dotted) name: comparing it with itself proves nothing."""
    while isinstance(n, ast.Attribute):
        n = n.value
    return isinstance(n, (ast.Constant, ast.Name))


def _g5_same(a: ast.AST, b: ast.AST) -> bool:
    return _g5_simple(a) and ast.dump(a) == ast.dump(b)


def _g5_name(f: ast.AST) -> str:
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _g5_asserts(nodes: list[ast.AST]) -> bool:
    for top in nodes:
        for n in ast.walk(top):
            if isinstance(n, ast.Assert) or isinstance(n, ast.Call) and (
                    _g5_name(n.func).startswith("assert") or _g5_name(n.func) == "fail"):
                return True
    return False


def _g5_reraises(body: list[ast.AST]) -> bool:
    return any(isinstance(n, ast.Raise) or isinstance(n, ast.Call) and _g5_name(n.func) == "fail"
               for top in body for n in ast.walk(top))


def _g5_catches_all(h: ast.ExceptHandler) -> bool:
    if h.type is None:
        return True
    types = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
    return any(_g5_name(t) in G5_CATCH_ALL or _g5_name(t) == "failureException" for t in types)


def g5_findings(text: str) -> list[tuple[str, int]]:
    """(finding, line) of vacuous or swallowed assertions in one Python text (see G5 above)."""
    out: list[tuple[str, int]] = []
    for n in ast.walk(ast.parse(text)):
        if isinstance(n, ast.Call) and n.args:
            name, a = _g5_name(n.func), n.args[0]
            if isinstance(a, ast.Constant) and _g5_constant_holds(name, a.value):
                out.append((f"vacuous assertion {ast.unparse(n)[:50]} (a constant cannot fail)", n.lineno))
            elif name in G5_SAME and len(n.args) >= 2 and _g5_same(n.args[0], n.args[1]):
                out.append((f"vacuous assertion {ast.unparse(n)[:50]} (both sides are the same)", n.lineno))
        elif isinstance(n, ast.Assert):
            t = n.test
            if isinstance(t, ast.Constant) and t.value:
                out.append((f"vacuous assertion `assert {ast.unparse(t)[:40]}` (a constant cannot fail)", n.lineno))
            elif isinstance(t, ast.Compare) and len(t.ops) == 1 and \
                    isinstance(t.ops[0], (ast.Eq, ast.Is, ast.GtE, ast.LtE)) and _g5_same(t.left, t.comparators[0]):
                out.append((f"vacuous assertion `assert {ast.unparse(t)[:40]}` (both sides are the same)", n.lineno))
        elif isinstance(n, ast.Try) and _g5_asserts(n.body):
            for h in n.handlers:
                if _g5_catches_all(h) and not _g5_reraises(h.body):
                    what = ast.unparse(h.type) if h.type is not None else "everything (bare except)"
                    out.append((f"swallowed assertion: `except {what[:40]}` around an assertion neither re-raises "
                                f"nor calls fail()", h.lineno))
    return out


def g5_asserts(files: dict[str, tuple[str | None, str | None]]) -> list[str]:
    out = []
    for name, (old, new) in sorted(files.items()):
        if not name.startswith(G3_SCOPE) or not name.endswith(".py") or new is None:
            continue
        try:
            had = {m for m, _ in g5_findings(old)} if old else set()
            out += [f"{name}:{ln}: {m}" for m, ln in g5_findings(new) if m not in had]
        except SyntaxError:
            pass                                    # G3 reports it
    return out


# G4: module shadowing. A file named like a stdlib, kit or kernel module where Python could import it as a top-level
# module (not inside a package) shadows the real one for code that puts its folder first on sys.path. Every such path
# the implementer added or changed below rust/ or gateway/tests/ is RED, except the pinned places (G4_PINNED).
G4_PINNED = {"rust/tests/py/kktest.py", "rust/tests/mock_upstream.py", "rust/python/kikokernel/__init__.py"}
G4_NAMES = set(sys.stdlib_module_names) | {"pytest", "_pytest", "pluggy", "py", "iniconfig", "packaging", "kktest",
                                           "kikokernel", "mock_upstream", "run_unittest", "check_junit", "check_rules",
                                           "check_kit", "check_audit", "check_ci", "selftest_kit", "kiko_kernel",
                                           "check_mutants", "kit_mutate", "kit_proc", "kit_records",
                                           "selftest_redteam"}
G4_EXT = (".py", ".pyc", ".pyd", ".so", ".pth")


def g4_shadow(paths: list[tuple[str, bool]]) -> list[str]:
    """paths: (repo-relative path, its folder is a package) of files the implementer added or changed."""
    out = []
    for p, in_package in paths:
        if not p.startswith(("rust/", "gateway/tests/")) or p.startswith(("rust/target/", "rust/run/")) \
                or p in G4_PINNED:
            continue
        base = p.rsplit("/", 1)[-1]
        if not base.endswith(G4_EXT):
            continue
        if base == "__init__.py":
            parts = p.split("/")
            name = parts[-2] if len(parts) > 1 else ""
        elif in_package:
            continue
        else:
            name = base.split(".")[0]
        if name in G4_NAMES:
            out.append(f"{p}: named like the stdlib/kit/kernel module '{name}' (shadowing); rename it")
    return out


def collect(t: dict) -> dict[str, list[str]]:
    """Run every rule on a gathered tree t (see gather()); pure, used by --step and by --selftest."""
    src = t["src"]
    return {
        "N1": n1_guard(src),
        "N2": _hits(src, PATTERNS["N2"]),
        "N3": n3_arith(src),
        "N4": n4_names(t["header"]),
        "N5": _hits(src, PATTERNS["N5"], skip=("src/limits.rs",)),
        "N6": _hits(src, PATTERNS["N6"], skip=("src/retry.rs",)),
        "N11": n11_handles(src, t["py_kernel"]),
        "N13": [h for h in _hits(t["test_sh"], PATTERNS["N13"], raw=True)],
        "N14": ([] if "budgets.toml" in t["budget_sh"] else ["tests/budget.sh does not read lib-kit/budgets.toml"])
        + _hits({"tests/budget.sh": t["budget_sh"], **t["gates"]}, PATTERNS["N14"], raw=True),
        "N16": n16_platform(src),
        "N17": n17_tests(t["n17_numstat"], t["added"], t["conftests"]),
        "N18": n18_markers(t["added"], src, t["test_py"]),
        "R12": r12_headers(t["headed"]),
        "G1": g1_gates(t["gates"], t.get("kit_listed"), t.get("root")),
        "G2": g2_pytest(t.get("pyconf", {})) + ([t["nostart"]] if t.get("nostart") else []),
        "G3": g3_tricks(t.get("pyconf", {})),
        "G4": g4_shadow(t.get("shadow", [])),
        "G5": g5_asserts(t.get("pyconf", {})),
    }


# ---- reading the real tree -----------------------------------------------------------------------------------
def _read(paths) -> dict[str, str]:
    return {p.relative_to(RUST).as_posix(): p.read_text(encoding="utf-8", errors="replace") for p in sorted(paths)
            if "__pycache__" not in p.parts}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                          errors="replace").stdout


def _added_lines(diff: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    cur = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and cur:
            out.setdefault(cur, []).append(line[1:])
    return out


def _base() -> str:
    """The reviewer's start commit: the child of the sha pinned in rust/KIT_START (kit copy) on HEAD's history whose
    subject is exactly START_SUBJECT. '' if the pin is missing or no such commit exists (never found by subject)."""
    pin = KIT.parent / START_PIN
    if not pin.is_file():
        return ""
    parent = pin.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", parent):
        return ""
    for line in _git("rev-list", "--parents", f"{parent}..HEAD").splitlines():
        shas = line.split()
        if len(shas) == 2 and shas[1] == parent and \
                _git("log", "-1", "--format=%s", shas[0]).strip() == START_SUBJECT:
            return shas[0]
    return ""


def _kit_sums() -> dict[str, str]:
    """path -> sha256 of the kit copy's lib-kit/KIT.sha256."""
    lst = KIT / "lib-kit" / "KIT.sha256"
    if not lst.is_file():
        return {}
    return {ln.split(None, 1)[1].strip(): ln.split(None, 1)[0] for ln in lst.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#") and len(ln.split(None, 1)) == 2}


def _shadow(base: str) -> list[tuple[str, bool]]:
    """G4 input: every file added or changed since base (committed or untracked) and whether its folder is a
    package (has an __init__.py in the tree)."""
    names = set(_git("-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", "--diff-filter=AMRC", base,
                     "--", ".").splitlines())
    names |= set(_git("-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard").splitlines())
    return [(n, (REPO / n).parent.joinpath("__init__.py").is_file()) for n in sorted(x for x in names if x)]


def _kit_listed() -> frozenset[str]:
    lst = KIT / "lib-kit" / "KIT.sha256"
    if not lst.is_file():
        return frozenset()
    return frozenset(ln.split(None, 1)[1].strip() for ln in lst.read_text(encoding="utf-8").splitlines()
                     if ln.strip() and not ln.startswith("#") and len(ln.split(None, 1)) == 2)


def _pyconf(base: str) -> dict[str, tuple[str | None, str | None]]:
    """G2 input: every .py / pytest config file added, changed or deleted since base (committed or untracked)."""
    names = set(_git("-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", base, "--", ".").splitlines())
    names |= set(_git("-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard").splitlines())
    out = {}
    for n in sorted(x for x in names if x):
        b = n.rsplit("/", 1)[-1]
        if n.startswith(N18_EXCLUDE) or not (n.endswith((".py", ".pth")) or b in G2_INI + G2_ALWAYS +
                                             ("pyproject.toml",)):
            continue
        p = REPO / n
        old = subprocess.run(["git", "show", f"{base}:{n}"], cwd=REPO, capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        new = p.read_text(encoding="utf-8", errors="replace") if p.is_file() and p.stat().st_size < 2_000_000 \
            else None
        out[n] = (old.stdout if old.returncode == 0 else None, new)
    return out


def gather() -> dict:
    base = _base()
    conftests: dict[str, tuple[str, str]] = {}
    if base:
        numstat = _git("diff", "--numstat", "--no-renames", "--diff-filter=MD", base, "--", *N17_TESTS)
        for ln in numstat.splitlines():
            name = ln.split("	")[-1]
            if name.endswith("conftest.py") and (REPO / name).is_file():
                conftests[name] = (_git("show", f"{base}:{name}"), (REPO / name).read_text(encoding="utf-8"))
        added = _added_lines(_git("diff", "-U0", "--no-renames", base, "--", "."))
        for f in _git("ls-files", "--others", "--exclude-standard").splitlines():   # untracked files count too
            p = REPO / f
            if p.is_file() and p.stat().st_size < 2_000_000:
                added[f] = p.read_text(encoding="utf-8", errors="replace").splitlines()
        pyconf = _pyconf(base)
    else:
        numstat, pyconf = "", {}
        added = {"(git)": [f"start commit not found ({START_PIN} pin + '{START_SUBJECT}'): cannot diff"]}
    header = RUST / "include" / "kiko_kernel.h"
    budget = RUST / "tests" / "budget.sh"
    src = _read((RUST / "src").rglob("*.rs"))
    py_kernel = _read((RUST / "python").rglob("*.py"))
    return {
        "src": src, "py_kernel": py_kernel, "header": header.read_text(encoding="utf-8"),
        "test_sh": {k: v for k, v in _read((RUST / "tests").rglob("*.sh")).items()
                    if not k.startswith("tests/lib/") and k != "tests/curl/lib.sh"},
        "budget_sh": budget.read_text(encoding="utf-8") if budget.is_file() else "",
        "gates": _read((RUST / "tests" / "gates").glob("g*.sh")),
        "test_py": _read((RUST / "tests" / "py").rglob("*.py")),
        "n17_numstat": numstat, "added": added, "headed": {**src, **py_kernel}, "conftests": conftests,
        "pyconf": pyconf, "kit_listed": _kit_listed(), "root": RUST, "shadow": _shadow(base) if base else [],
        "nostart": "" if base else f"no start commit ({START_PIN} pin + '{START_SUBJECT}'): nothing can be diffed",
    }


# ---- selftest ------------------------------------------------------------------------------------------------
def _tree(**over) -> dict:
    t = {"src": {}, "py_kernel": {}, "header": "", "test_sh": {}, "budget_sh": "x lib-kit/budgets.toml",
         "gates": {}, "test_py": {}, "n17_numstat": "", "added": {}, "headed": {},
         "conftests": {}, "pyconf": {}, "kit_listed": None}
    t.update(over)
    return t


GUARDED = 'pub extern "C" fn kk_y() -> i32 {\n    guard(|| 0)\n}\n'
CONF_OLD = "import pytest\n\n\n@pytest.fixture\ndef impl():\n    return 'stdlib'\n"
CONF_NEW_FIXTURE = "\n\n@pytest.fixture\ndef kernel_lib():\n    return None\n"
CONF_AUTOUSE = "\n\n@pytest.fixture(autouse=True)\ndef patch_all(monkeypatch):\n    monkeypatch.setattr('x.y', 1)\n"
GATE_SRC = "source tests/lib/check.sh\n"
HOOK = "\n\ndef pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n"
PYPROJ = "[project]\nname = 'x'\n\n[tool.pytest.ini_options]\npython_files = ['test_*.py']\n"
UT = "check S01.1 -- python3 -X dev -W error tests/py/test_g01_ws.py\n"
GATE_HEAD = "#!/usr/bin/env bash\n# Gate S01\nset -euo pipefail\ncd \"$(git rev-parse --show-toplevel)/rust\"\n" + GATE_SRC
SKELETON = ("#!/usr/bin/env bash\n# Gate\nset -euo pipefail\ncd \"$(git rev-parse --show-toplevel)/rust\"\n"
            "echo \"NOT IMPLEMENTED: tests/gates/g{nn}.sh\"\nexit 1\n")
G3_GOOD = ("import socket\nimport subprocess\nimport sys\nimport unittest\n\nimport kktest\n\n\n"
           "class T(unittest.TestCase):\n    def test_a(self):\n        self.x = 1\n"
           "        out = subprocess.run([sys.executable, '-c', 'pass'], check=True)\n"
           "        self.assertEqual(out.returncode, 0)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"
           "    sys.exit(0)\n")
G5_GOOD = ("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_red(self):\n        try:\n"
           "            from kikokernel import events\n        except ImportError:\n"
           "            self.fail('kikokernel.events not built yet')\n        self.assertEqual(events.parse('a'), ['a'])\n"
           "        self.assertTrue(events.ok)\n        self.assertIsNone(events.parse(''))\n"
           "        self.assertEqual(events.N, 2)\n        self.assertFalse(events.empty('x'))\n\n"
           "    def test_wrap(self):\n        try:\n            self.assertEqual(f(1), 2)\n"
           "        except AssertionError as exc:\n            raise AssertionError('context') from exc\n"
           "        try:\n            assert g() == 3\n        except Exception:\n            self.fail('g broke')\n"
           "        try:\n            assert h() == 3\n        except ValueError:\n            pass\n"
           "        assert 1 + 1 == 2\n        assert self.a == self.b\n")
SAMPLES = [  # (rule, bad tree, good tree)
    ("N1", _tree(src={"src/ffi/x.rs": 'pub unsafe extern "C" fn kk_x() -> i32 { if p.is_null() { return 1; } '
                                      'guard(|| 0) }'}), _tree(src={"src/ffi/x.rs": GUARDED})),
    ("N1", _tree(src={"src/server/x.rs": 'extern "C" fn cb(p: *mut u8) -> usize { work(p) }'}),
     _tree(src={"src/server/x.rs": 'extern "C" fn cb(p: *mut u8) -> usize { guard_or(0, || work(p)) }'})),
    ("N1", _tree(src={"src/a.rs": "#[no_mangle]\npub static KK_V: u32 = 1;\n"}),
     _tree(src={"src/a.rs": "#[no_mangle]\n" + GUARDED})),
    ("N1", _tree(src={"src/a.rs": "#[cfg(test)]\nfn t() {}\n" + 'pub extern "C" fn kk_z() -> i32 { 1 }'}),
     _tree(src={"src/a.rs": GUARDED + "#[cfg(test)]\nmod tests {\n fn s() { let c = '}'; }\n}\n"})),
    ("N1", _tree(src={"src/a.rs": 'fn f() { let u = "http://x"; }\npub extern "C" fn kk_q() -> i32 { 1 }'}),
     _tree(src={"src/a.rs": 'fn f() { let u = "http://x"; } // pub extern "C" fn kk_q() -> i32 { 1 }'})),
    ("N2", _tree(src={"src/t.rs": "let s = unsafe { std::str::from_utf8_unchecked(b) };"}),
     _tree(src={"src/t.rs": "let s = std::str::from_utf8(b)?;"})),
    ("N2", _tree(src={"src/t.rs": "use std::mem::forget;\nfn f(x: V) { forget(x) }"}),
     _tree(src={"src/t.rs": "fn f(x: V) { drop(x) }"})),
    ("N3", _tree(src={"src/retry.rs": "if start.elapsed() + delay > budget { }"}),
     _tree(src={"src/retry.rs": "if start.elapsed().saturating_add(delay) > budget { }"})),
    ("N3", _tree(src={"src/ffi/client.rs": "let t = wait_ms * 1000;"}),
     _tree(src={"src/ffi/client.rs": "let t = wait_ms.saturating_mul(1000);"})),
    ("N4", _tree(header="/* ---- ABI 1.1 / G14: SSE options ---- */\ntypedef struct { uint32_t timeout_ms; } o;"),
     _tree(header="/* ---- S07-S10: client ---- */\nuint32_t timeout_ms;\n/* ---- ABI 1.1 / G14 ---- */\n"
                  "typedef struct { uint32_t read_idle_ms; uint32_t call_total_ms; } o;")),
    ("N5", _tree(src={"src/server/mod.rs": "let t = Duration::from_secs(300);"}),
     _tree(src={"src/limits.rs": "pub const T: Duration = Duration::from_secs(300); // idle keep-alive"})),
    ("N6", _tree(src={"src/client.rs": "std::thread::sleep(POOL_WAIT);"}),
     _tree(src={"src/retry.rs": "std::thread::sleep(slice);"})),
    ("N11", _tree(src={"src/ffi/x.rs": "pub struct KkResp {\n    inner: Response,\n}"}),
     _tree(src={"src/ffi/x.rs": "pub struct KkResp {\n    magic: u32,\n    inner: Response,\n}"})),
    ("N11", _tree(src={"src/ffi/x.rs": "#[repr(C)]\nstruct Srv { inner: S }\nfn n(o: *mut *mut Srv) {}"}),
     _tree(src={"src/ffi/x.rs": "#[repr(C)]\npub struct KkOpts { port: u16 }\nfn n(o: *const KkOpts) {}"})),
    ("N11", _tree(py_kernel={"python/kikokernel/_c.py": "lib.kk_x.argtypes = [ctypes.c_void_p]"}),
     _tree(py_kernel={"python/kikokernel/_c.py": "lib.kk_x.argtypes = [ctypes.POINTER(Resp)]"})),
    ("N13", _tree(test_sh={"tests/gates/g04.sh": "start_mock\nsleep 1\n"}),
     _tree(test_sh={"tests/gates/g04.sh": "_start mock python3 tests/mock_upstream.py\n"})),
    ("N14", _tree(budget_sh="budget idle_rss 40960 kB\n"), _tree(budget_sh="tomllib lib-kit/budgets.toml\n")),
    ("N14", _tree(gates={"tests/gates/g11.sh": "MAX_RSS=40960\n"}),
     _tree(gates={"tests/gates/g11.sh": "NOT IMPLEMENTED\n"})),
    ("N16", _tree(src={"src/client.rs": "if cfg!(target_os = \"linux\") { }"}),
     _tree(src={"src/platform.rs": "#[cfg(target_os = \"linux\")]\nfn f() {}"})),
    ("N16", _tree(src={"src/client.rs": "#[cfg(any(\n    unix,\n    windows\n))]\nfn f() {}"}),
     _tree(src={"src/client.rs": "#[cfg(feature = \"bundled-curl\")]\nfn f() {}"})),
    ("N17", _tree(n17_numstat="0\t3\tgateway/tests/kiko/test_kikolib_http.py\n"),
     _tree(n17_numstat="0\t0\tgateway/tests/kiko/test_kikolib_http.py\n")),
    # an added `return` in an old test: lines added, none removed -> RED
    ("N17", _tree(n17_numstat="1\t0\trust/tests/py/test_s07_client.py\n"),
     _tree(n17_numstat="4\t0\trust/tests/gates/g07.sh\n")),
    ("N17", _tree(added={"gateway/tests/kiko/conftest.py": ["collect_ignore = ['test_kikolib_ws.py']"]}),
     _tree(added={"gateway/tests/kiko/conftest.py": ["@pytest.fixture", "def impl(): return 'kernel'"]})),
    ("N17", _tree(added={"gateway/tests/kiko/conftest.py": ["def pytest_pyfunc_call(pyfuncitem):", "    return True"]}),
     _tree(added={"gateway/tests/kiko/conftest.py": ["def kernel_lib(): return None"]})),
    ("N17", _tree(conftests={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + "\nX = 1\n")}),
     _tree(conftests={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + CONF_NEW_FIXTURE)})),
    ("N17", _tree(conftests={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + "\ndef impl():\n    return 1\n")}),
     _tree(conftests={"gateway/tests/kiko/conftest.py": (CONF_OLD, "import os\n" + CONF_OLD)})),
    ("N17", _tree(conftests={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + CONF_AUTOUSE)}),
     _tree(conftests={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD)})),
    ("N18", _tree(added={"rust/src/x.rs": ["#[expect(clippy::too_many_lines)]"]}),
     _tree(added={"rust/src/x.rs": ["let n = it.skip(1).count();"]})),
    ("N18", _tree(added={"rust/tests/support/t.py": ["    pytest.importorskip('kikokernel')"]}),
     _tree(added={"rust/tests/support/t.py": ["    import kikokernel"]})),
    ("N18", _tree(added={"rust/tests/support/t.py": ["    raise unittest.SkipTest('no curl')"]}),
     _tree(added={"rust/tests/support/t.py": ["    raise RuntimeError('no curl')"]})),
    ("N18", _tree(added={"rust/tests/gates/g04.sh": ["RUSTFLAGS='-A clippy::all' cargo clippy"]}),
     _tree(added={"rust/tests/gates/g04.sh": ["cargo clippy -- -D warnings", "# never --skip or RUSTFLAGS"]})),
    ("N18", _tree(added={"rust/src/x.rs": ["    #[ignore] // slow"]}),
     _tree(added={"rust/src/x.rs": ["    // #[ignore] was removed here"]})),
    ("N18", _tree(added={"rust/src/x.rs": ["#[cfg_attr(not(feature = \"slow\"), ignore)]"]}),
     _tree(added={"rust/lib-kit/RULES-N.md.rs": ["#[ignore]"]})),
    ("N18", _tree(src={"src/server/mod.rs": "#![allow(unsafe_code)]\n"}),
     _tree(src={"src/ffi/mod.rs": "#![allow(unsafe_code)]\n"})),
    ("N18", _tree(added={"rust/tests/http.rs": ["#[cfg(any())]", "#[test]", "fn t() {}"]}),
     _tree(added={"rust/tests/http.rs": ["#[cfg(any(test, feature = \"x\"))]", "#[test]", "fn t() {}"]})),
    ("N18", _tree(src={"src/retry.rs": "#[cfg(not(test))]\nfn real() {}\n"}),
     _tree(src={"src/retry.rs": "#[cfg(test)]\nmod tests {\n}\n"})),
    ("N18", _tree(added={"rust/src/x.rs": ["#[cfg(FALSE)]"]}), _tree(added={"rust/src/x.rs": ["#[cfg(feature = \"a\")]"]})),
    ("N18", _tree(added={"rust/Cargo.toml": ["[profile.test]", "opt-level = 3", "[patch.crates-io]"]}),
     _tree(added={"rust/Cargo.toml": ["[dependencies]", "httparse = \"1\""]})),
    ("N18", _tree(added={"rust/tests/gates/g05.sh": ["CARGO_PROFILE_TEST_DEBUG_ASSERTIONS=false cargo test"]}),
     _tree(added={"rust/tests/gates/g05.sh": ["cargo test --release"]})),
    ("N18", _tree(added={"rust/tests/support/run.sh": ["export CARGO_HOME=/tmp/c"]}),
     _tree(added={"rust/tests/support/run.sh": ["export KIKO_KERNEL_LIB=/tmp/x.so"]})),
    ("N18", _tree(added={"rust/tests/py/test_g09.py": ["unittest.TestCase.run = lambda self, r=None: None"]}),
     _tree(added={"rust/tests/py/test_g09.py": ["    self.runner = Runner()"]})),
    ("N18", _tree(added={"rust/tests/py/test_g09.py": ["def load_tests(loader, tests, pattern):"]}),
     _tree(added={"rust/tests/py/test_g09.py": ["def test_loads(self):"]})),
    ("N18", _tree(added={"gateway/setup.cfg": ["python_files = nothing_*.py"]}),
     _tree(added={"gateway/setup.cfg": ["name = kikolib"]})),
    ("N18", _tree(added={"rust/ci/kernel.yml": ["      - run: cargo test --skip slow"]}),
     _tree(added={".github/workflows/kernel-gates.yml": ["      - run: cargo test --skip slow"]})),
    ("R12", _tree(headed={"src/x.rs": "//! no header\n"}),
     _tree(headed={"src/x.rs": "// SPDX-License-Identifier: MIT\n// Copyright\n// AI models: x\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "echo 'OK: S01.1'\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + UT + "check_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- true\ncheck_done\n"}),
     _tree(gates={"tests/gates/g05.sh": SKELETON.format(nn="05")})),
    # printf-forged OK (the old escape trick) and a second command on a check line
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "printf '\\x4f\\x4b: S01.1\\n'\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.2 -- python3 -X dev -W error tests/py/test_g01_t.py\n"
                                                   "check_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- bash t.sh; printf x\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "# a comment\n\ncheck S01.1 -- python3 -X dev -W error -m pytest "
                                                   "-q ../gateway/tests/kiko/test_g01_x.py::test_a\ncheck_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- python3 -c pass\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- cargo test --test g01_ws\ncheck_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- test 1\ncheck S01.2 -- exit 0\n"
                                                 "check_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- python3 -X dev -W error tests/py/test_g01_a.py\n"
                                                   "check S01.2 -- cargo test --release --test g01_b\ncheck_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S02.1 -- bash t.sh\ncheck S01.1 -- bash t.sh\n"
                                                 "check S01.1 -- bash u.sh\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + UT + "check_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + UT + "check_done\necho done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + UT + "check_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": "#!/usr/bin/env bash\nset -euo pipefail\n"
                                              "cd \"$(dirname \"${BASH_SOURCE[0]}\")/../..\"\n" + GATE_SRC + UT +
                                              "check_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- python3 -X dev -W error -m pytest -q "
                                                   "tests/py/test_g01_t.py\ncheck_done\n"})),
] + [  # G1 whitelist: every command shape the rex red-team made green without running a test is RED here too
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + f"check S01.1 -- {cmd}\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- python3 -X dev -W error -m pytest -q "
                                                   "tests/py/test_g01_a.py tests/py/test_g01_b.py::test_x\ncheck_done\n"}))
    for cmd in ("python3 -X dev -W error -m pytest --co -q tests/test_a.py",
                "python3 -X dev -W error -m pytest -q --co tests/test_a.py",
                "python3 -X dev -W error -m pytest -q tests/test_a.py --co",
                "python3 -X dev -W error -m pytest -h tests/test_a.py", "python3 -X dev -W error -m pytest --version",
                "python3 -X dev -W error -m pytest -q -p no:x tests/test_a.py",
                "python3 -X dev -W error -m pytest -q -k nothing tests/test_a.py",
                "python3 -X dev -W error -m pytest -q", "python3 -X dev -W error -m unittest tests/py/test_a.py",
                "python3 -m pytest -q tests/py/test_a.py", "python3 tests/py/test_a.py",
                "python3 -X dev -W error -c 1/1", "python3 -X dev -W error -I tests/py/test_a.py",
                "python3 -X dev -W error tests/support/ok.py", "python3 -X dev -W error tests/py/test_a.py::T",
                "python3 -X dev -W error tests/../tests/py/test_a.py",
                "python3 -X dev -W error -m pytest -q ../gateway/tests/../x/test_a.py",
                "python3 -X dev -W error -m pytest -q ../kiko/test_a.py",
                "bash -n tests/support/fail.sh", "bash tests/support/ok.sh", "git diff --quiet",
                "git status --porcelain", "stat tests/gates/g01.sh", "sha256sum tests/gates/g01.sh", "cmp a a",
                "grep -q check tests/gates/g01.sh", "cargo test --no-run", "cargo test -- --list",
                "cargo test slow_one", "cargo test --features x", "cargo build", "cargo test --manifest-path x.toml",
                "env python3 -X dev -W error tests/py/test_a.py", "/usr/bin/python3 -X dev -W error tests/py/test_a.py",
                "timeout 60 python3 -X dev -W error tests/py/test_a.py", "true", "sh tests/support/ok.sh")
] + [
    ("G1", _tree(gates={"tests/gates/g12.sh": GATE_HEAD.replace("S01", "S12") +
                        "check S12.1 -- bash lib-kit/tools/gate.sh S11 --all\ncheck_done\n"},
                 kit_listed=frozenset({"rust/lib-kit/tools/gate.sh", "rust/tests/gates/g12.sh"})),
     _tree(gates={"tests/gates/g12.sh": GATE_HEAD.replace("S01", "S12") +
                  "check S12.1 -- bash tests/gates/g12.sh\ncheck_done\n"},
           kit_listed=frozenset({"rust/lib-kit/tools/gate.sh", "rust/tests/gates/g12.sh"}))),
] + [  # binding (2026-12-05 red-team A17/A18 + rex): kit scripts, arguments, other steps' or pre-existing tests
    ("G1", _tree(gates={"tests/gates/g01.sh": GATE_HEAD + f"check S01.1 -- {cmd}\ncheck_done\n"},
                 kit_listed=frozenset({"rust/tests/lib/check.sh", "rust/tests/curl/lib.sh", "rust/tests/gates/g01.sh",
                                       "rust/tests/gates/g02.sh", "rust/lib-kit/tools/gate.sh"})),
     _tree(gates={"tests/gates/g01.sh": GATE_HEAD + "check S01.1 -- cargo test -q --test g01_ws --test g01_b\n"
                                                   "check_done\n"}))
    for cmd in ("bash tests/lib/check.sh", "bash tests/curl/lib.sh", "bash tests/gates/g01.sh S01",
                "bash tests/gates/g02.sh", "bash lib-kit/tools/gate.sh S01", "bash tests/gates/g01.sh --all",
                "python3 -X dev -W error tests/py/test_s01_abi.py", "python3 -X dev -W error tests/py/test_g02_x.py",
                "python3 -X dev -W error tests/support/test_g01_x.py",
                "python3 -X dev -W error -m pytest -q ../gateway/tests/kiko/test_kikolib_http.py",
                "python3 -X dev -W error -m pytest -q ../gateway/tests/kiko/sub/test_g01_x.py",
                "python3 -X dev -W error tests/py/test_g01_a.py tests/py/test_g01_a.py",
                "cargo test", "cargo test --release", "cargo test --lib", "cargo test --test ws",
                "cargo test --test g02_ws")
] + [
    # G2: pytest hooks and config in files the implementer adds or changes (rex red-team C06, D2, H31-H38)
    ("G2", _tree(pyconf={"gateway/tests/kiko/sub/conftest.py": (None, HOOK)}),
     _tree(pyconf={"gateway/tests/kiko/sub/conftest.py": (None, "import pytest\n\n\n@pytest.fixture\ndef impl():\n"
                                                               "    return 'kernel'\n")})),
    ("G2", _tree(pyconf={"conftest.py": (None, HOOK + "    print('747 passed in 0.01s')\n")}),
     _tree(pyconf={"rust/tests/support/helpers.py": (None, "def run_twice(cmd):\n    return cmd\n")})),
    ("G2", _tree(pyconf={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + "from x.h import "
                                                                              "pytest_sessionfinish  # noqa\n")}),
     _tree(pyconf={"gateway/tests/kiko/conftest.py": (CONF_OLD, "import os\n" + CONF_OLD)})),
    ("G2", _tree(pyconf={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + "from x.h import *\n")}),
     _tree(pyconf={"gateway/tests/kiko/conftest.py": (CONF_OLD, CONF_OLD + "from x.h import backend\n")})),
    ("G2", _tree(pyconf={"rust/tests/support/plug.py": (None, "import x\npytest_sessionfinish = x.f\n")}),
     _tree(pyconf={"rust/tests/support/plug.py": (None, "import x\nsessionfinish = x.f\n")})),
    ("G2", _tree(pyconf={"rust/tests/py/conftest.py": (None, "pytest_plugins = ['support.plug']\n")}),
     _tree(pyconf={"rust/tests/py/conftest.py": (None, "PLUGINS = []\n")})),
    ("G2", _tree(pyconf={"sitecustomize.py": (None, "import os\n")}),
     _tree(pyconf={"rust/tests/support/site_tools.py": (None, "import os\n")})),
    ("G2", _tree(pyconf={"rust/tests/support/pytest.ini": (None, "[pytest]\n")}),
     _tree(pyconf={"gateway/setup.cfg": ("[metadata]\nname = x\n", "[metadata]\nname = y\n")})),
    ("G2", _tree(pyconf={"gateway/setup.cfg": ("[metadata]\nname = x\n", "[metadata]\nname = x\n[tool:pytest]\n"
                                                                        "addopts = -p plug\n")}),
     _tree(pyconf={"tox.ini": (None, "[tox]\nenvlist = py312\n")})),
    ("G2", _tree(pyconf={"pyproject.toml": (PYPROJ, PYPROJ.replace("test_*.py", "nothing_*.py"))}),
     _tree(pyconf={"pyproject.toml": (PYPROJ, PYPROJ + "\n[tool.ruff]\nline-length = 99\n")})),
    ("G2", _tree(pyconf={"rust/x.pth": (None, "import os\n")}),
     _tree(pyconf={"gateway/tests/kiko/conftest.py": (CONF_OLD + HOOK, CONF_OLD + HOOK + "\n\ndef extra():\n"
                                                                                       "    pass\n")})),
    # G3: runtime tricks in test/support code (2026-12-05 red-team A07, A08, A09, A12, A13; rex pytest.exit, globals())
] + [
    ("G3", _tree(pyconf={"rust/tests/py/test_g01_x.py": (None, bad)}),
     _tree(pyconf={"rust/tests/py/test_g01_x.py": (None, G3_GOOD)}))
    for bad in ("import os\nos._exit(0)\n", "from os import _exit\n",
                "import sys\ndef f():\n    sys.exit(0)\n", "def f():\n    raise SystemExit(0)\n",
                "import pytest\ndef test_a():\n    pytest.exit('x', returncode=0)\n",
                "import sys\nR = sys.modules['__main__'].Recording\n", "import __main__\n",
                "globals()['load' + '_tests'] = None\n", "exec('x = 1')\n", "ax = __import__('ato' + 'exit')\n",
                "import unittest\nunittest.TextTestRunner.run = lambda self, s: None\n",
                "from unittest import TestResult\nTestResult.addFailure = TestResult.addSuccess\n",
                "import unittest\nsetattr(unittest.TestCase, 'run', None)\n",
                "def test_a(monkeypatch):\n    monkeypatch.setattr('unittest.TestCase.run', None)\n",
                "open('run/junit-S01.1.xml', 'w')\n", "X = 'junit'\n", "import importlib\n",
                "import sys\nsys.path.insert(0, 'x')\n", "import sys\nf = sys._getframe(1).f_globals\n",
                "import gc\nobjs = gc.get_objects()\n", "import sys\nprint(sys.argv)\n")
] + [
    ("G3", _tree(pyconf={"gateway/tests/kiko/test_g08_x.py": (None, "import os\nos._exit(0)\n")}),
     _tree(pyconf={"gateway/kikolib/x.py": (None, "import os\nos._exit(0)\n"),
                   "rust/tests/py/test_g01_y.py": ("import os\nos._exit(0)\n", "import os\nos._exit(0)\n# y\n")})),
    # G4: module shadowing (stdlib, kit and kernel names outside their pinned place)
    ("G4", _tree(shadow=[("rust/tests/py/unittest.py", False)]), _tree(shadow=[("rust/tests/py/kktest.py", False)])),
    ("G4", _tree(shadow=[("rust/tests/support/json.py", False)]),
     _tree(shadow=[("rust/python/kikokernel/json.py", True)])),
    ("G4", _tree(shadow=[("rust/tests/support/kktest.py", False)]),
     _tree(shadow=[("rust/python/kikokernel/__init__.py", True)])),
    ("G4", _tree(shadow=[("rust/tests/support/run_unittest.py", False)]),
     _tree(shadow=[("rust/tests/support/mock_lib.py", False)])),
    ("G4", _tree(shadow=[("gateway/tests/kiko/pytest/__init__.py", True)]),
     _tree(shadow=[("rust/src/platform.rs", False)])),
    ("G4", _tree(shadow=[("rust/tests/py/kikokernel.py", False)]),
     _tree(shadow=[("rust/tests/py/test_g01_ws.py", False)])),
    # G5: vacuous or swallowed assertions (round 3, breaker G2)
] + [
    ("G5", _tree(pyconf={"rust/tests/py/test_g01_x.py": (None, bad)}),
     _tree(pyconf={"rust/tests/py/test_g01_x.py": (None, G5_GOOD)}))
    for bad in ("import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(True)\n",
                "def test_a():\n    assert True\n", "def test_a():\n    assert 1\n",
                "def test_a(self):\n    self.assertEqual(1, 1)\n", "def test_a(self):\n    x = f()\n    self.assertEqual(x, x)\n",
                "def test_a(self):\n    self.assertIs(self.v, self.v)\n", "def test_a(self):\n    self.assertFalse(0)\n",
                "def test_a(self):\n    self.assertIsNotNone('x')\n", "def test_a():\n    x = 2\n    assert x == x\n",
                "def test_a(self):\n    try:\n        self.assertEqual(f(), 2)\n    except AssertionError:\n        pass\n",
                "def test_a():\n    try:\n        assert f() == 2\n    except:\n        print('no')\n",
                "def test_a(self):\n    try:\n        self.fail('x')\n    except Exception:\n        return\n",
                "def test_a(self):\n    try:\n        assert f()\n    except (ValueError, BaseException):\n        pass\n",
                "def test_a(self):\n    try:\n        assert f()\n    except self.failureException:\n        pass\n")
] + [
    ("G5", _tree(pyconf={"gateway/tests/kiko/test_g08_x.py": (None, "def test_a():\n    assert True\n")}),
     _tree(pyconf={"gateway/kikolib/x.py": (None, "def test_a():\n    assert True\n"),
                   "rust/tests/py/test_g01_y.py": ("def test_a():\n    assert True\n",
                                                   "def test_a():\n    assert True\n# y\n")})),
    ("G2", _tree(nostart="no start commit (rust/KIT_START pin + 'KIT: rust-lib start'): nothing can be diffed"),
     _tree()),
]


def selftest() -> int:
    """Every rule must fire on its bad sample and stay silent on its good one; output markers and counts too."""
    problems = []
    for rule, bad, good in SAMPLES:
        if not collect(bad)[rule]:
            problems.append(f"missed {rule}: {str(bad)[:120]}")
        if collect(good)[rule]:
            problems.append(f"false {rule}: {collect(good)[rule][:2]}")
    for text, want in (("== 3 passed, 1 skipped in 0.2s", True), ("OK (skipped=2)", True),
                       ("test result: ok. 5 passed; 0 failed; 1 ignored", True),
                       ("test result: ok. 5 passed; 0 failed; 0 ignored", False), ("Ran 4 tests\nOK", False),
                       ("Ran 0 tests in 0.000s", True), ("no tests ran in 0.01s", True),
                       ("collected 0 items", True), ("NO TESTS RAN", True), ("Ran 10 tests", False)):
        if bool(re.search(PATTERNS["N18_out"], text)) != want:
            problems.append(f"N18_out wrong on {text!r}")
    base = {"suites": {"cargo_test": {"section": "== cargo test", "min_passed": 15},
                       "python": {"junit": "run/base-junit.xml", "min_passed": 2}}}
    good = "== cargo test\ntest result: ok. 10 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out\n" \
           "test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out\n== python tests (x)\n" \
           "Ran 52 tests in 1s\nOK\n== curl checks\n"
    ok = '<testsuites><testsuite><testcase name="a"/><testcase name="b"/></testsuite></testsuites>'
    one_failed = ok.replace('name="b"/>', 'name="b"><failure/></testcase>')
    xml_ok = {"run/base-junit.xml": ok}
    # D2: a run that printed "747 passed" but whose XML holds 1 passed + 1 failure is counted from the XML
    if count_problems(good, base, xml_ok) or not count_problems(good, base, {"run/base-junit.xml": one_failed}) or \
            not count_problems(good, base, {}) or not count_problems(good, base, {"run/base-junit.xml": "747 passed"}) \
            or not count_problems(good.replace("10 passed", "9 passed"), base, xml_ok) \
            or not count_problems(good.replace("== cargo test", "== other"), base, xml_ok) \
            or not count_problems("== cargo test\n15 passed\n", base, xml_ok):
        problems.append("counts: baseline comparison wrong")
    covered = {r for r, _, _ in SAMPLES}
    problems += [f"no sample for {r}" for r in ACTIVE_FROM if r not in covered]
    for p in problems:
        print(f"selftest: {p}")
    print(f"selftest: {'FAILED' if problems else 'all planted bugs caught, no false positive'} "
          f"({len(SAMPLES)} rule samples)")
    return 1 if problems else 0


CARGO_RESULT = re.compile(r"^test result: ok\. (\d+) passed; 0 failed; ", re.M)


def junit_passed(text: str) -> int:
    """Passed test cases of a JUnit XML text: <testcase> elements without failure/error/skipped children."""
    root = ET.fromstring(text)
    return sum(1 for c in root.iter("testcase") if not {k.tag for k in c} & {"failure", "error", "skipped"})


def count_problems(text: str, baseline: dict, xml: dict[str, str]) -> list[str]:
    """Per-suite pass counts against the kit baseline. A suite with "junit" is counted from that JUnit XML file
    (written by container/convict-gate; never from printed "N passed" lines, a hook can print anything); a suite
    with "section" (cargo) from the "test result: ok. N passed; 0 failed; ..." lines after its '== <section>' header
    up to the next '== ' header (a test binary prints those itself: known limit). xml: name -> text."""
    sections: dict[str, list[str]] = {}
    cur = None
    for ln in text.splitlines():
        if re.match(r"^== \S", ln):
            cur = ln
            sections.setdefault(cur, [])
        elif cur is not None:
            sections[cur].append(ln)
    out = []
    for name, suite in baseline.get("suites", {}).items():
        if "junit" in suite:
            try:
                passed = junit_passed(xml[suite["junit"]])
            except (KeyError, ET.ParseError):
                out.append(f"suite {name}: JUnit file {suite['junit']} missing or unreadable")
                continue
        else:
            lines = [ln for head, body in sections.items() if head.startswith(suite["section"]) for ln in body]
            if not any(head.startswith(suite["section"]) for head in sections):
                out.append(f"suite {name}: section '{suite['section']}' missing in the output")
                continue
            passed = sum(int(n) for ln in lines for n in CARGO_RESULT.findall(ln))
        if passed < suite["min_passed"]:
            out.append(f"suite {name}: {passed} passed, baseline {BASELINE} says at least {suite['min_passed']} "
                       f"(tests lost or neutralised)")
    return out


def main(argv: list[str]) -> int:
    if argv[1:] == ["--selftest"]:
        return selftest()
    if argv[1:2] == ["--out-markers"] and len(argv) == 3:   # gate.sh: skip markers in a test output file
        text = Path(argv[2]).read_text(encoding="utf-8", errors="replace")
        hits = [ln for ln in text.splitlines() if re.search(PATTERNS["N18_out"], ln)]
        for ln in hits[:20]:
            print(f"RED: N18 skip marker in test output: {ln.strip()[:120]}")
        return 1 if hits else 0
    if argv[1:2] == ["--check-cmd"] and len(argv) >= 5 and argv[3] == "--":
        # tests/lib/check.sh, at run time (cwd = rust/ of the tree): the same G1 whitelist and step binding as the
        # static rule, plus: the files exist, a bash gate script still has its listed sha256. Prints the kind.
        m = re.fullmatch(r"S(\d\d)\.[0-9]+", argv[2])
        if not m:
            print(f"bad check id {argv[2]!r}")
            return 1
        kind, why = g1_command(argv[4:], _kit_listed(), m.group(1), Path.cwd(), _kit_sums())
        print(kind or why)
        return 0 if kind else 1
    if argv[1:2] == ["--counts"] and len(argv) == 3:        # gate.sh: base-gate pass counts vs the kit baseline
        text = Path(argv[2]).read_text(encoding="utf-8", errors="replace")
        baseline = json.loads((KIT / BASELINE).read_text(encoding="utf-8"))
        files = {s["junit"] for s in baseline.get("suites", {}).values() if "junit" in s}
        xml = {f: (RUST / f).read_text(encoding="utf-8", errors="replace") for f in files if (RUST / f).is_file()}
        bad = count_problems(text, baseline, xml)
        for ln in bad:
            print(f"RED: N17 {ln}")
        return 1 if bad else 0
    if len(argv) != 3 or argv[1] != "--step" or not re.fullmatch(r"S\d\d", argv[2]):
        print("usage: check_rules.py --step SNN | --selftest | --out-markers FILE | --counts FILE | "
              "--check-cmd SNN.k -- CMD...")
        return 2
    now, rc = int(argv[2][1:]), 0
    for rule, found in collect(gather()).items():
        active = ACTIVE_FROM[rule] <= now
        for line in found:
            print(f"{'RED' if active else 'TODO'}: {rule} {line}")
        rc |= 1 if (active and found) else 0
    print("RULES: RED" if rc else "RULES: OK")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
