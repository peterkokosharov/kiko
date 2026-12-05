#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Static checks for RULES-N (lib-kit/RULES-N.md). KIT-OWNED; the implementer never edits it.

What and why: each rule N1..N18 was born from a real bug. The rules that a text scan can check are checked
here; the others are checked by the step gates (tests/gates/gNN.sh) - RULES-N.md names which. A rule is active
from the step in ACTIVE_FROM on; before that it only prints "TODO" lines (no failure).
Usage (from rust/):  python3 -I lib-kit/tools/check_rules.py --step S02     (gate.sh calls it)
                     python3 -I lib-kit/tools/check_rules.py --selftest     (planted bad samples must be caught)
Last line: "RULES: OK" or "RULES: RED"; exit 0 / 1. Standard library only.
"""
import re
import subprocess
import sys
from pathlib import Path

RUST = Path(__file__).resolve().parents[2]
REPO = RUST.parent
ACTIVE_FROM = {"N1": 1, "N2": 1, "N3": 2, "N4": 12, "N5": 2, "N6": 2, "N11": 2, "N13": 2, "N14": 2,
               "N16": 5, "N17": 6, "N18": 1, "R12": 2}
S00_SUBJECT = "S00: lib kit for kikolib/rexlib on the Rust kernel"


def _code(text: str) -> str:
    """Rust source without its #[cfg(test)] part and without // comments (tests may sleep, unwrap...)."""
    text = text.split("#[cfg(test)]", 1)[0]
    return "\n".join(line.split("//", 1)[0] for line in text.splitlines())


def _rs(sub: str = "src") -> dict[str, str]:
    return {p.relative_to(RUST).as_posix(): p.read_text(encoding="utf-8") for p in (RUST / sub).rglob("*.rs")}


def _hits(files: dict[str, str], pattern: str, skip: tuple[str, ...] = ()) -> list[str]:
    out = []
    for name, text in files.items():
        if name in skip:
            continue
        for i, line in enumerate(_code(text).splitlines(), 1):
            if re.search(pattern, line):
                out.append(f"{name}:{i}: {line.strip()[:100]}")
    return out


def n1_guard(files: dict[str, str]) -> list[str]:
    """Every exported extern "C" fn body starts with guard(..) / guard_or(..)."""
    out = []
    for name, text in files.items():
        code = _code(text)
        for m in re.finditer(r'pub\s+(unsafe\s+)?extern\s+"C"\s+fn\s+(\w+)[^{]*\{', code):
            first = code[m.end():].lstrip()
            if not re.match(r"(guard|guard_or)\s*\(", first):
                out.append(f"{name}: {m.group(2)} does not start with guard(..)")
    return out


def n3_arith(files: dict[str, str]) -> list[str]:
    scope = {k: v for k, v in files.items() if re.match(r"src/(retry|client|transfer)\.rs|src/fs/", k)}
    pat = r"(Instant::now\(\)|\belapsed\(\)|\b\w*_ms\b|\bDuration\b[^;]*\))\s*[+*]\s*\w"
    return _hits(scope, pat)


def n4_names() -> list[str]:
    head = (RUST / "include" / "kiko_kernel.h").read_text(encoding="utf-8")
    bad = re.findall(r"\b(\w*timeout\w*)\s*;", head)
    return [f"header field {b}: name it *_idle_ms or *_total_ms" for b in bad
            if not b.endswith(("_idle_ms", "_total_ms"))]


def n11_handles(files: dict[str, str]) -> list[str]:
    out = []
    for name, text in files.items():
        for m in re.finditer(r"(#\[repr\(C\)\]\s*)?pub struct (Kk\w+)\s*\{\s*(\w+)\s*:\s*(\w+)", text):
            if not m.group(1) and (m.group(3), m.group(4)) != ("magic", "u32"):
                out.append(f"{name}: handle {m.group(2)} must start with 'magic: u32'")
    py = RUST / "python" / "kikokernel"
    for p in sorted(py.glob("*.py")):
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "c_void_p" in line:
                out.append(f"python/kikokernel/{p.name}:{i}: c_void_p (use a typed POINTER)")
    return out


def n13_sleep() -> list[str]:
    out = []
    for p in sorted((RUST / "tests").rglob("*.sh")):
        if p.name == "lib.sh":
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\bsleep\s+[0-9]", line.split("#", 1)[0]):
                out.append(f"{p.relative_to(RUST).as_posix()}:{i}: sleep (wait for 'listening on' or a file)")
    return out


def n14_budget() -> list[str]:
    p = RUST / "tests" / "budget.sh"
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    out = [] if "budgets.toml" in text else ["tests/budget.sh does not read lib-kit/budgets.toml"]
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"^\s*budget\s+\S+\s+\S+\s+[0-9]", line) or re.search(r"\b(MAX|LIMIT)_\w+=\s*[0-9]", line):
            out.append(f"tests/budget.sh:{i}: numeric limit in the script")
    return out


def _s00() -> str:
    out = subprocess.run(["git", "log", "--format=%H", "-F", f"--grep={S00_SUBJECT}", "HEAD"], cwd=RUST,
                         capture_output=True, text=True)
    hashes = out.stdout.split()
    return hashes[-1] if hashes else ""


def n17_n18_diff() -> tuple[list[str], list[str]]:
    """N17: lines removed from pre-existing Python tests. N18: skip/xfail/ignore/allow added since S00."""
    base = _s00()
    if not base:
        return ["S00 commit not found"], []
    tests = ["gateway/tests/kiko"]
    numstat = subprocess.run(["git", "diff", "--numstat", "--diff-filter=MD", base, "--", *tests], cwd=REPO,
                             capture_output=True, text=True).stdout
    n17 = [f"pre-existing test changed (removed lines): {ln.split()[2]}" for ln in numstat.splitlines()
           if ln.split()[1] not in ("0", "-") and "/conftest.py" not in ln]
    diff = subprocess.run(["git", "diff", "-U0", base, "--", "."], cwd=REPO, capture_output=True, text=True).stdout
    pat = r"^\+.*(#\[ignore|#\[allow\(|pytest\.mark\.(skip|xfail)|unittest\.skip|skipTest|expectedFailure)"
    n18 = [f"added: {ln[:100]}" for ln in diff.splitlines() if re.search(pat, ln)]
    return n17, n18


def r12_headers() -> list[str]:
    out = []
    for p in list((RUST / "src").rglob("*.rs")) + list((RUST / "python").rglob("*.py")):
        head = p.read_text(encoding="utf-8").replace("#!", "\n#!", 1).splitlines()[:4]
        if not any("SPDX-License-Identifier: MIT" in h for h in head):
            out.append(f"{p.relative_to(RUST).as_posix()}: missing SPDX/Copyright/AI models header (RULES 12)")
    return out


def collect() -> dict[str, list[str]]:
    src = _rs()
    ffi = {k: v for k, v in src.items() if k.startswith("src/ffi/")}
    n17, n18 = n17_n18_diff()
    n18 += _hits(src, r"#\[ignore|#\[allow\((clippy|dead_code|unused|warnings)")
    return {
        "N1": n1_guard(ffi),
        "N2": _hits(src, r"from_utf8_unchecked|\btransmute\b|mem::forget"),
        "N3": n3_arith(src),
        "N4": n4_names(),
        "N5": _hits(src, r"Duration::from_", skip=("src/limits.rs",)),
        "N6": _hits(src, r"\bsleep\s*\(", skip=("src/retry.rs",)),
        "N11": n11_handles(ffi),
        "N13": n13_sleep(),
        "N14": n14_budget(),
        "N16": _hits(src, r"cfg\(\s*(not\()?\s*target_os", skip=("src/platform.rs",)),
        "N17": n17,
        "N18": n18,
        "R12": r12_headers(),
    }


def selftest() -> int:
    """Planted samples of the historical bugs must be caught."""
    bad = {
        "N1": n1_guard({"x.rs": 'pub unsafe extern "C" fn kk_x() -> i32 { if true { 1 } else { 0 } }'}),
        "N2": _hits({"x.rs": "let s = unsafe { std::str::from_utf8_unchecked(b) };"}, r"from_utf8_unchecked"),
        "N3": n3_arith({"src/retry.rs": "if start.elapsed() + delay > budget { }"}),
        "N5": _hits({"src/server/mod.rs": "let t = Duration::from_secs(300);"}, r"Duration::from_"),
        "N6": _hits({"src/client.rs": "std::thread::sleep(Duration::from_millis(5));"}, r"\bsleep\s*\("),
        "N11": n11_handles({"src/ffi/x.rs": "pub struct KkResp {\n    inner: Response,\n}"}),
    }
    missed = [k for k, v in bad.items() if not v]
    good = n1_guard({"x.rs": 'pub extern "C" fn kk_y() -> i32 {\n    guard(|| 0)\n}'})
    print("selftest:", "missed " + ", ".join(missed) if missed else "all planted bugs caught",
          "| false positive on a good export" if good else "")
    return 1 if missed or good else 0


def main(argv: list[str]) -> int:
    if argv[1:] == ["--selftest"]:
        return selftest()
    if len(argv) != 3 or argv[1] != "--step" or not re.fullmatch(r"S\d\d", argv[2]):
        print("usage: check_rules.py --step SNN | --selftest")
        return 2
    now, rc = int(argv[2][1:]), 0
    for rule, found in collect().items():
        active = ACTIVE_FROM[rule] <= now
        for line in found:
            print(f"{'RED' if active else 'TODO'}: {rule} {line}")
        rc |= 1 if (active and found) else 0
    print("RULES: RED" if rc else "RULES: OK")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
