#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Check docs/AUDIT-STATUS.md against the two audits (STEPS.md S01, S03). KIT-OWNED; run by gate.sh.

What and why: a status table is easy to fill with "fixed" words. Here every finding of bug-pickle.md and
deev-seek-v4.1.md must have exactly one row, and a "fixed" row must name a commit that really is in this branch
and a test that really exists in the tree, and that commit must itself touch that test file (a fix without its test
proves nothing). The reviewer pre-fills the table in a "KIT:" commit; the implementer flips rows.
Row format (one per finding; header and |---| rows are ignored):
    | C1 | fixed | <commit sha, 7-40 hex> | <test file>::<test name> |
    | L3 | open  | S03 | <why, which step> |
    | M11 | kit   | - | <why: the kit (rules, gates, CI) covers it> |
    | M7 | owner | - | <why: an owner decision, outside the steps> |
A commit cannot name its own sha, so cite the step's TESTS commit: the code commit flips `open | SNN | ...` to
`fixed | <sha of the SNN: tests commit> | <test file>::<test name>` (or `tests/gates/gNN.sh::SNN.k`); the tests
commit is already in the history and touches the test file.
<test file> is relative to rust/ or to the repo root; <test name> must be defined there (Rust `fn name`,
Python `def name`, shell `name()`), or be a check id `SNN.k` that the file runs with `check SNN.k --`.
Usage (from anywhere): python3 -I lib-kit/tools/check_audit.py --step SNN
From S03 on no high or medium finding may be open (kit and owner rows are not open). Last line "AUDIT: OK" or "AUDIT: RED"; exit 0 / 1. Stdlib only.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

# the tree under test: env KIKO_TREE (the repo root; gate.sh sets it when a trusted kit copy checks another
# checkout), default the checkout holding this file
REPO = Path(os.environ.get("KIKO_TREE") or Path(__file__).resolve().parents[3]).resolve()
RUST = REPO / "rust"
TABLE = RUST / "docs" / "AUDIT-STATUS.md"
# Finding ids and severity, read from the two audit files on 2026-12-05 (L1-L12 = the "Low / polish" bullets of
# bug-pickle.md in order; F severities from the summary table of deev-seek-v4.1.md).
SEVERITY = {**{f"C{i}": "high" for i in range(1, 11)}, **{f"M{i}": "medium" for i in range(1, 13)},
            **{f"L{i}": "low" for i in range(1, 13)}, "F1": "high", "F2": "high", "F3": "medium",
            **{f"F{i}": "medium" for i in range(4, 9)}, **{f"F{i}": "low" for i in range(9, 15)}}
STRICT_FROM = 3


def _git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True).returncode == 0


def _defined(path: Path, name: str) -> bool:
    text = path.read_text(encoding="utf-8", errors="replace")
    n = re.escape(name)
    if re.fullmatch(r"S\d\d\.\d+", name):
        return re.search(rf"^\s*check\s+{n}\s+--\s+\S", text, re.M) is not None
    return re.search(rf"\b(fn|def)\s+{n}\s*[(<]|^\s*(function\s+)?{n}\s*\(\)", text, re.M) is not None


def _row_errors(fid: str, status: str, ref: str, detail: str, step: int) -> list[str]:
    if status == "open":
        if not re.fullmatch(r"S\d\d", ref) or not detail:
            return [f"{fid}: open rows need '| open | SNN | why |'"]
        if SEVERITY[fid] in ("high", "medium") and step >= STRICT_FROM:
            return [f"{fid}: {SEVERITY[fid]} finding still open"]
        return []
    if status in ("kit", "owner"):
        return [] if ref == "-" and detail else [f"{fid}: {status} rows need '| {status} | - | why |'"]
    if status != "fixed":
        return [f"{fid}: status must be fixed, open, kit or owner, not '{status}'"]
    out = []
    if not re.fullmatch(r"[0-9a-f]{7,40}", ref) or not _git_ok("cat-file", "-e", f"{ref}^{{commit}}"):
        out.append(f"{fid}: commit '{ref}' does not exist")
    elif not _git_ok("merge-base", "--is-ancestor", ref, "HEAD"):
        out.append(f"{fid}: commit '{ref}' is not in this branch")
    file_, _, name = detail.partition("::")
    path = next((p for p in (RUST / file_, REPO / file_) if file_ and p.is_file()), None)
    if path is None or not name:
        out.append(f"{fid}: test '{detail}' (file::name) not found")
    elif not _defined(path, name):
        out.append(f"{fid}: test '{name}' is not defined in {file_}")
    elif not out and path.resolve().relative_to(REPO.resolve()).as_posix() not in _touched(ref):
        out.append(f"{fid}: commit {ref} does not touch {file_} (cite the step's 'SNN: tests' commit that added "
                   f"the test, or tests/gates/gNN.sh::SNN.k with the commit that wrote that check line)")
    return out


def _touched(ref: str) -> set[str]:
    out = subprocess.run(["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", ref], cwd=REPO,
                         capture_output=True, text=True)
    return set(out.stdout.split())


def check(step: int) -> list[str]:
    if not TABLE.is_file():
        return [f"{TABLE.relative_to(RUST).as_posix()} missing"]
    seen: dict[str, int] = {}
    bad = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|") or len(cells) < 4 or cells[0] not in SEVERITY:
            if line.lstrip().startswith("|") and re.fullmatch(r"[CMLF]\d+", cells[0]):
                bad.append(f"unknown finding id {cells[0]}")
            continue
        fid = cells[0]
        seen[fid] = seen.get(fid, 0) + 1
        bad += _row_errors(fid, cells[1].lower(), cells[2], " | ".join(cells[3:]).strip(), step)
    bad += [f"{fid}: no row" for fid in SEVERITY if fid not in seen]
    bad += [f"{fid}: {n} rows (exactly one allowed)" for fid, n in seen.items() if n > 1]
    return bad


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] != "--step" or not re.fullmatch(r"S\d\d", argv[2]):
        print("usage: check_audit.py --step SNN")
        return 2
    bad = check(int(argv[2][1:]))
    for line in bad:
        print(f"RED: audit {line}")
    print("AUDIT: RED" if bad else f"AUDIT: OK ({len(SEVERITY)} findings)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
