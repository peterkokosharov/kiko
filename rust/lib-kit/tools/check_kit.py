#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Check that the kit files are unchanged. KIT-OWNED; the implementer never edits it.

What and why: the implementer once measured against limits it had set itself (S14). The kit files (plan, rules,
budgets, gate runner, ABI header, mock, golden files) are therefore listed with their sha256 in
lib-kit/KIT.sha256, and every gate runs this script first. Two checks:
  1. every listed file has the listed sha256 (CRLF is read as LF, so a Windows checkout gives the same hash);
  2. every commit after the S00 kit commit that touches a kit path has a subject starting with "KIT:"
     (only Opus makes such commits; the implementer never does).
Usage (from the rust/ folder or anywhere):  python3 -I lib-kit/tools/check_kit.py
Opus only, after a reviewed kit change:     python3 -I lib-kit/tools/check_kit.py --update
Last line: "KIT: OK" or "KIT: CHANGED"; exit 0 / 1. Standard library only.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

RUST = Path(__file__).resolve().parents[2]          # the rust/ folder
LIST = RUST / "lib-kit" / "KIT.sha256"
S00_SUBJECT = "S00: lib kit for kikolib/rexlib on the Rust kernel"
CARGO_PROTECTED = ("[lints", "[profile.release")    # protected parts of Cargo.toml (RULES 17)


def _text(path: Path) -> bytes:
    """File bytes with CRLF read as LF; for Cargo.toml only the protected sections."""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if path.name != "Cargo.toml":
        return data
    keep, on = [], False
    for line in data.decode("utf-8").split("\n"):
        if line.startswith("["):
            on = line.startswith(CARGO_PROTECTED)
        if on:
            keep.append(line)
    return "\n".join(keep).encode("utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(_text(path)).hexdigest()


def _read_list() -> list[tuple[str, str]]:
    rows = []
    for line in LIST.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split(None, 1)
            rows.append((digest, name.strip()))
    return rows


def _check_hashes(rows: list[tuple[str, str]]) -> list[str]:
    bad = []
    for digest, name in rows:
        path = RUST / name
        if not path.is_file():
            bad.append(f"missing {name}")
        elif _sha(path) != digest:
            bad.append(f"changed {name}")
    return bad


def _git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=RUST, capture_output=True, text=True, check=True)
    return out.stdout


def _check_history(rows: list[tuple[str, str]]) -> list[str]:
    """Commits after the S00 commit that touch a kit path must be "KIT:" commits."""
    try:
        s00 = _git("log", "--format=%H", "-F", f"--grep={S00_SUBJECT}", "HEAD").split()
    except (OSError, subprocess.CalledProcessError) as exc:
        return [f"git not usable: {exc}"]
    if not s00:
        return ["S00 kit commit not found in history (run inside the kiko git checkout)"]
    # Cargo.toml is shared (the implementer adds features and crates); its protected part is hash-checked only.
    paths = [name for _, name in rows if name != "Cargo.toml"] + ["lib-kit/KIT.sha256"]
    log = _git("log", "--format=%h %s", f"{s00[-1]}..HEAD", "--", *paths)
    return [f"non-KIT commit touches kit files: {line}" for line in log.splitlines()
            if line and not line.split(" ", 1)[1].startswith("KIT:")]


def _update(rows: list[tuple[str, str]]) -> None:
    head = [ln for ln in LIST.read_text(encoding="utf-8").splitlines() if ln.startswith("#")]
    body = [f"{_sha(RUST / name)}  {name}" for _, name in rows]
    LIST.write_text("\n".join(head + body) + "\n", encoding="utf-8", newline="\n")
    print(f"KIT: list rewritten ({len(body)} files); commit it with a subject starting 'KIT:'")


def main(argv: list[str]) -> int:
    rows = _read_list()
    if argv[1:] == ["--update"]:
        _update(rows)
        return 0
    bad = _check_hashes(rows) + _check_history(rows)
    for line in bad:
        print(f"RED: kit {line}")
    print("KIT: CHANGED" if bad else f"KIT: OK ({len(rows)} files)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
