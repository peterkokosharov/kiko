#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Stage and build the PyPI distribution ``kiko-lite`` (sdist + wheel).

    python gateway/tools/kiko_lite_dist.py stage DIR            # copy the build tree into an empty DIR
    python gateway/tools/kiko_lite_dist.py build [--out DIR]    # stage in a temp folder, python -m build there

The packages stay where they are (gateway/kiko_lite, gateway/kiko_runtime_lib); the stage copies their
git-tracked files only (git ls-files, so stray local files are never packed) with the files of
gateway/kiko-lite-dist/ so the wheel holds exactly those two packages. ``build`` also writes SHA256SUMS
(sha256sum format) next to the sdist and wheel.
``build`` needs the dev tools ``build`` and ``hatchling`` in the interpreter (``pip install build hatchling``);
the tool itself is stdlib only. Default --out is <repo>/dist.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GW = Path(__file__).resolve().parents[1]
DIST = GW / "kiko-lite-dist"
PACKAGES = ("kiko_lite", "kiko_runtime_lib")
FILES = ("pyproject.toml", "README-PYPI.md", "LICENSE", "CHANGES.md")


def tracked(package: str) -> list[str]:
    """Files of ``package`` known to git, relative to the package; stray local files are never packed."""
    r = subprocess.run(["git", "-C", str(GW), "ls-files", "-z", "--", package], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"git ls-files failed: {r.stderr.strip()}")
    files = [f[len(package) + 1:] for f in r.stdout.split("\0") if f]
    if not files:
        raise SystemExit(f"no git-tracked files in {package}")
    return files


def stage(dest: Path) -> None:
    """Copy the packages and the packaging files into ``dest`` (must not exist or be empty)."""
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"{dest} is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    for name in PACKAGES:
        for rel in tracked(name):
            (dest / name / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(GW / name / rel, dest / name / rel)
    for name in FILES:
        shutil.copy2(DIST / name, dest / name)


def build(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kiko-lite-dist-") as td:
        src = Path(td) / "src"
        stage(src)
        r = subprocess.run([sys.executable, "-m", "build", "--no-isolation", str(src), "--outdir", str(out)])
        if r.returncode:
            raise SystemExit("python -m build failed (pip install build hatchling)")
    built = sorted(out.glob("kiko_lite-*"))
    sums = out / "SHA256SUMS"  # sha256sum format: "<hex>  <name>"
    sums.write_text("".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in built),
                    encoding="ascii", newline="\n")
    return [*built, sums]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stage").add_argument("dest", type=Path)
    sub.add_parser("build").add_argument("--out", type=Path, default=GW.parent / "dist")
    a = ap.parse_args(argv)
    if a.cmd == "stage":
        stage(a.dest)
    else:
        for p in build(a.out):
            print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
