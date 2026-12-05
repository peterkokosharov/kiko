#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Static check of a CI workflow file (STEPS.md S12.5, S21.4). KIT-OWNED; run by gate.sh.

What and why: a CI row that cannot fail proves nothing. A workflow passes this check only if no step can swallow a
failure or be skipped: no `continue-on-error`, no `|| true` / `|| :` / `|| exit 0`, no `if:` other than
`always()` / `failure()` (report and upload steps), no test filters (`--skip`, `--exclude`, `-k`, `--deselect`,
`--ignored`), no publish (`twine`, `pypi-publish`, `PYPI`, `repository-url`), and it runs `cargo test`.
Usage: python3 -I lib-kit/tools/check_ci.py FILE.yml [...]   Last line "CI: OK" or "CI: RED"; exit 0 / 1.
Standard library only (a line scan, no YAML parser; comments are ignored).
"""
import re
import sys
from pathlib import Path

BAD = [
    (r"continue-on-error", "continue-on-error"),
    (r"\|\|\s*(true|:|exit\s+0)\b|\|\|\s*:\s*$", "failure swallowed with || true / || :"),
    (r"(?i)twine|pypi-publish|\bPYPI|repository-url", "publish step or token"),
    (r"\s--skip\b|\s--exclude\b|\s-k\s|--deselect|--ignored|\bSKIP_", "test filter"),
    (r"set\s+\+e\b", "set +e"),
]
IF_OK = re.compile(r"^\s*(-\s*)?if:\s*(\$\{\{\s*)?(always|failure)\(\)(\s*\}\})?\s*$")


def check_text(text: str) -> list[str]:
    bad = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.split(" #", 1)[0] if not raw.lstrip().startswith("#") else ""
        for pat, why in BAD:
            if re.search(pat, line):
                bad.append(f"{i}: {why}: {raw.strip()[:90]}")
        if re.match(r"^\s*(-\s*)?if:", line) and not IF_OK.match(line):
            bad.append(f"{i}: 'if:' can skip a job or step: {raw.strip()[:90]}")
    if "cargo test" not in text:
        bad.append("no 'cargo test' in the workflow")
    return bad


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: check_ci.py FILE.yml [...]")
        return 2
    bad = []
    for name in argv[1:]:
        p = Path(name)
        bad += [f"{name}:{b}" for b in check_text(p.read_text(encoding="utf-8"))] if p.is_file() else \
            [f"{name}: missing"]
    for line in bad:
        print(f"RED: ci {line}")
    print("CI: RED" if bad else "CI: OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
