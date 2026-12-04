#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Stage and build the PyPI distribution ``kiko-lite`` (sdist + wheel).

    python gateway/tools/kiko_lite_dist.py stage DIR            # copy the build tree into an empty DIR
    python gateway/tools/kiko_lite_dist.py build [--out DIR]    # stage in a temp folder, python -m build there

The packages stay where they are (gateway/kiko_lite, gateway/kiko_runtime_lib); the stage copies them with the
files of gateway/kiko-lite-dist/ so the wheel holds exactly those two packages (no tests, no __pycache__).
``build`` needs the dev tools ``build`` and ``hatchling`` in the interpreter (``pip install build hatchling``);
the tool itself is stdlib only. Default --out is <repo>/dist.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GW = Path(__file__).resolve().parents[1]
DIST = GW / "kiko-lite-dist"
PACKAGES = ("kiko_lite", "kiko_runtime_lib")
FILES = ("pyproject.toml", "README-PYPI.md", "LICENSE", "CHANGES.md")


def stage(dest: Path) -> None:
    """Copy the packages and the packaging files into ``dest`` (must not exist or be empty)."""
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"{dest} is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    for name in PACKAGES:
        shutil.copytree(GW / name, dest / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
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
    return sorted(out.glob("kiko_lite-*"))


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
