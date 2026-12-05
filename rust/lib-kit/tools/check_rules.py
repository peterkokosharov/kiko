#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Static checks for RULES-N (lib-kit/RULES-N.md). KIT-OWNED; the implementer never edits it.

What and why: each rule N1..N18 was born from a real bug; G1 from a faked "verified". The rules that a text scan
can check are checked here; the others are checked by the step gates (tests/gates/gNN.sh) - RULES-N.md names
which. A rule is active from the step in ACTIVE_FROM on; before that it only prints "TODO" lines (no failure).
How: gather() reads the tree and git into one dict; collect(tree) runs every rule on it and is pure, so the
selftest feeds the SAME collect() planted bad and good samples (one PATTERNS table for both).
Rust is scanned without comments and without brace-matched `#[cfg(test)] mod name { .. }` blocks only.
Usage (from anywhere):  python3 -I lib-kit/tools/check_rules.py --step S04     (gate.sh calls it)
                        python3 -I lib-kit/tools/check_rules.py --selftest     (bad samples caught, good ones not)
Last line: "RULES: OK" or "RULES: RED"; exit 0 / 1. Standard library only.
"""
import re
import subprocess
import sys
from pathlib import Path

RUST = Path(__file__).resolve().parents[2]
REPO = RUST.parent
S00_SUBJECT = "S00: lib kit for kikolib/rexlib on the Rust kernel"
ACTIVE_FROM = {"N1": 3, "N2": 1, "N3": 4, "N4": 99, "N5": 4, "N6": 4, "N11": 4, "N13": 4, "N14": 4,
               "N16": 7, "N17": 1, "N18": 1, "R12": 4, "G1": 1}
# N4 = 99: never active in this kit (S01-S12, no ABI 1.1 section); kept with its selftest. rexlib phase: rex/rust/.
N17_TESTS = ("gateway/tests/kiko", "rust/tests/py", "rust/tests/curl")
N17_KIT = ("gateway/tests/kiko/test_kikolib_stdlib_only.py", "rust/tests/py/kktest.py", "rust/tests/py/test_s01_abi.py",
           "rust/tests/curl/lib.sh")   # kit files: changed only in reviewed "KIT:" commits, hash-checked
# Kit paths are hash-protected by check_kit.py; their text (rules, docs, this file) must not trip N18.
N18_EXCLUDE = ("rust/lib-kit/", "rust/tests/golden/", "rust/tests/lib/", "rust/docs/", ".github/workflows/kernel-")

PATTERNS = {
    "N2": r"from_utf8_unchecked|\btransmute(_copy)?\b|\bmem::forget\b|\bforget\s*\(",
    "N3": r"(Instant::now\(\)|\belapsed\(\)|\b\w*_(ms|secs)\b|\bDuration\b[^;]*\))\s*[+*]=?\s*[\w(]",
    "N5": r"Duration::(from_\w+|new)\s*\(",
    "N6": r"\bsleep(_ms)?\s*\(|\bpark_timeout\s*\(",
    "N13": r"\bsleep\s+([0-9.]|[\"']?\$)",
    "N14": r"^\s*budget\s+\S+\s+\S+\s+[0-9]|\b(MAX|LIMIT|BUDGET)_\w+=\s*[0-9]",
    "N16": r"\b(target_os|target_family|target_vendor|target_env|unix|windows)\b",
    "N17_conftest": r"collect_ignore|pytest_collection_modifyitems|pytest_ignore_collect|pytest_deselected|"
                    r"\bskip|xfail|addopts|-p\s+no:",
    "N18_rs": r"(?i)#!?\[\s*(ignore|allow|expect)\b|cfg_attr\s*\(.*\b(ignore|allow|expect)\b",
    "N18_py": r"(?i)pytest\.(mark\.)?(skip|skipif|xfail)|importorskip|unittest\.skip|skiptest|"
              r"\bskip(if|unless)?\s*\(|@\w*\.?skip|expectedfailure|collect_ignore|pytest_collection_modifyitems|"
              r"pytest_ignore_collect|rustflags",
    "N18_any": r"(?i)rustflags|-A\s*clippy|-A\s*warnings|--cap-lints|--skip\b|--deselect|--ignored\b|"
               r"\s-k\s+[\"']?not\b|-p\s+no:|\baddopts\b|\bskip_\w*=|continue-on-error|\|\|\s*(true|:)\s*$",
    "N18_static": r"#!?\[\s*(ignore|expect)\b|#!?\[\s*allow\s*\((?!unsafe_code\))|cfg_attr\s*\(.*\b(ignore|allow)\b",
    "N18_out": r"(?i)\b[1-9][0-9]* (skipped|xfailed|xpassed|ignored|deselected)\b|skipped=[1-9]|SKIPPED \[|"
               r"\bXFAIL\b|expected failures=[1-9]",
    "G1": r"OK:|\beval\b|\\x4[fF]|\\117|\\u004[fF]|^\s*check\s+\S+\s+--\s+(true|:)\s*$|^\s*check\b.*\|\|",
}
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
             if re.match(r"src/(retry|client|transfer|limits)\.rs|src/fs/|src/ffi/client\.rs", k)}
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


def n17_tests(numstat: str, added: dict[str, list[str]]) -> list[str]:
    """No removed lines in pre-existing tests (renames = delete); conftest may not filter collection."""
    out = []
    for ln in numstat.splitlines():
        parts = ln.split("\t")
        kit_or_conftest = parts[-1] in N17_KIT or parts[-1].endswith("/conftest.py")
        if len(parts) == 3 and parts[1] != "0" and not kit_or_conftest:
            out.append(f"pre-existing test changed or deleted (removed lines): {parts[2]}")
    for name, lines in added.items():
        if name.endswith("conftest.py"):
            out += [f"{name}: conftest filters tests: {ln[:90]}" for ln in lines
                    if re.search(PATTERNS["N17_conftest"], ln)]
    return out


def n18_markers(added: dict[str, list[str]], src: dict[str, str], test_py: dict[str, str]) -> list[str]:
    out = []
    for name, lines in added.items():
        if name.startswith(N18_EXCLUDE) or not name.endswith(CODE_EXT):
            continue
        pats = [PATTERNS["N18_any"]] + ([PATTERNS["N18_rs"]] if name.endswith(".rs") else []) + \
            ([PATTERNS["N18_py"]] if name.endswith(".py") else [])
        note = "//" if name.endswith(".rs") else "#"      # a pure comment line changes nothing
        out += [f"added in {name}: {ln.strip()[:90]}" for ln in lines
                if not ln.lstrip().startswith(note) and any(re.search(p, ln) for p in pats)]
    out += _hits(src, PATTERNS["N18_static"])
    out += [f"allow(unsafe_code) outside src/ffi/: {h}" for h in _hits(src, r"allow\s*\(\s*unsafe_code")
            if not h.startswith("src/ffi/")]
    out += _hits(test_py, PATTERNS["N18_py"], raw=True)
    return out


def r12_headers(files: dict[str, str]) -> list[str]:
    return [f"{name}: missing SPDX/Copyright/AI models header (RULES 12)" for name, text in files.items()
            if not any("SPDX-License-Identifier: MIT" in h for h in text.splitlines()[:5])]


def g1_gates(gates: dict[str, str]) -> list[str]:
    """Gate scripts print OK lines only through tests/lib/check.sh."""
    out = []
    for name, text in gates.items():
        out += [f"{name}:{i}: {line.strip()[:90]}" for i, line in enumerate(text.splitlines(), 1)
                if re.search(PATTERNS["G1"], line)]
        if "NOT IMPLEMENTED" not in text and not (re.search(r"^\s*(source|\.)\s+.*lib/check\.sh", text, re.M)
                                                   and re.search(r"^\s*check_done\s*$", text, re.M)):
            out.append(f"{name}: must source tests/lib/check.sh and end with check_done")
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
        "N17": n17_tests(t["n17_numstat"], t["added"]),
        "N18": n18_markers(t["added"], src, t["test_py"]),
        "R12": r12_headers(t["headed"]),
        "G1": g1_gates(t["gates"]),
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


def gather() -> dict:
    base = (_git("log", "--format=%H", "-F", f"--grep={S00_SUBJECT}", "HEAD").split() or [""])[-1]
    if base:
        numstat = _git("diff", "--numstat", "--no-renames", "--diff-filter=MD", base, "--", *N17_TESTS)
        added = _added_lines(_git("diff", "-U0", "--no-renames", base, "--", "."))
        for f in _git("ls-files", "--others", "--exclude-standard").splitlines():   # untracked files count too
            p = REPO / f
            if p.is_file() and p.stat().st_size < 2_000_000:
                added[f] = p.read_text(encoding="utf-8", errors="replace").splitlines()
    else:
        numstat, added = "", {"(git)": ["S00 commit not found: cannot diff"]}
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
        "n17_numstat": numstat, "added": added, "headed": {**src, **py_kernel},
    }


# ---- selftest ------------------------------------------------------------------------------------------------
def _tree(**over) -> dict:
    t = {"src": {}, "py_kernel": {}, "header": "", "test_sh": {}, "budget_sh": "x lib-kit/budgets.toml",
         "gates": {}, "test_py": {}, "n17_numstat": "", "added": {}, "headed": {}}
    t.update(over)
    return t


GUARDED = 'pub extern "C" fn kk_y() -> i32 {\n    guard(|| 0)\n}\n'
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
     _tree(n17_numstat="5\t0\tgateway/tests/kiko/test_kikolib_http.py\n")),
    ("N17", _tree(added={"gateway/tests/kiko/conftest.py": ["collect_ignore = ['test_kikolib_ws.py']"]}),
     _tree(added={"gateway/tests/kiko/conftest.py": ["@pytest.fixture", "def impl(): return 'kernel'"]})),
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
    ("R12", _tree(headed={"src/x.rs": "//! no header\n"}),
     _tree(headed={"src/x.rs": "// SPDX-License-Identifier: MIT\n// Copyright\n// AI models: x\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": "source tests/lib/check.sh\necho 'OK: S01.1'\ncheck_done\n"}),
     _tree(gates={"tests/gates/g01.sh": "source \"$(dirname \"$0\")/../lib/check.sh\"\ncheck S01.1 -- bash t.sh\n"
                                         "check_done\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": "source x/lib/check.sh\ncheck S01.1 -- true\ncheck_done\n"}),
     _tree(gates={"tests/gates/g05.sh": "echo 'NOT IMPLEMENTED: tests/gates/g05.sh'\nexit 1\n"})),
    ("G1", _tree(gates={"tests/gates/g01.sh": "x='O'\"K\"; printf '\\x4f'\ncheck S01.1 -- bash t.sh\n"}),
     _tree(gates={"tests/gates/g01.sh": ". tests/lib/check.sh\ncheck S01.2 -- python3 t.py\ncheck_done\n"})),
]


def selftest() -> int:
    """Every rule must fire on its bad sample and stay silent on its good one; output markers too."""
    problems = []
    for rule, bad, good in SAMPLES:
        if not collect(bad)[rule]:
            problems.append(f"missed {rule}: {str(bad)[:120]}")
        if collect(good)[rule]:
            problems.append(f"false {rule}: {collect(good)[rule][:2]}")
    for text, want in (("== 3 passed, 1 skipped in 0.2s", True), ("OK (skipped=2)", True),
                       ("test result: ok. 5 passed; 0 failed; 1 ignored", True),
                       ("test result: ok. 5 passed; 0 failed; 0 ignored", False), ("Ran 4 tests\nOK", False)):
        if bool(re.search(PATTERNS["N18_out"], text)) != want:
            problems.append(f"N18_out wrong on {text!r}")
    covered = {r for r, _, _ in SAMPLES}
    problems += [f"no sample for {r}" for r in ACTIVE_FROM if r not in covered]
    for p in problems:
        print(f"selftest: {p}")
    print(f"selftest: {'FAILED' if problems else 'all planted bugs caught, no false positive'} "
          f"({len(SAMPLES)} rule samples)")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    if argv[1:] == ["--selftest"]:
        return selftest()
    if argv[1:2] == ["--out-markers"] and len(argv) == 3:   # gate.sh: skip markers in a test output file
        text = Path(argv[2]).read_text(encoding="utf-8", errors="replace")
        hits = [ln for ln in text.splitlines() if re.search(PATTERNS["N18_out"], ln)]
        for ln in hits[:20]:
            print(f"RED: N18 skip marker in test output: {ln.strip()[:120]}")
        return 1 if hits else 0
    if len(argv) != 3 or argv[1] != "--step" or not re.fullmatch(r"S\d\d", argv[2]):
        print("usage: check_rules.py --step SNN | --selftest | --out-markers FILE")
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
