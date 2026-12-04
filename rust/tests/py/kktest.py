# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Shared helpers for the Python tests (standard library only). PART OF THE KIT: coders use it, never change it.

* ``lib_path()``: the built library: $KIKO_KERNEL_LIB, else target/release/libkiko_kernel.so (.dylib on macOS).
* ``raw()``: the library opened with plain ctypes (for ABI tests that must not depend on the wrapper).
* ``Mock``: starts tests/mock_upstream.py on a free port; ``with Mock() as m: m.url``; ``KEY`` is its only key.
* importing this module puts ``python/`` first on sys.path, so ``import kikokernel`` finds the wrapper.

Run all Python tests from the repo folder: ``python3 -m unittest discover -s tests/py -t tests/py``.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

KEY = "test-key-canary-0001"


def lib_path() -> Path:
    env = os.environ.get("KIKO_KERNEL_LIB")
    if env:
        return Path(env)
    ext = "dylib" if sys.platform == "darwin" else "so"
    return ROOT / "target" / "release" / f"libkiko_kernel.{ext}"


def raw() -> ctypes.CDLL:
    """The library via plain ctypes.CDLL (releases the GIL during calls)."""
    return ctypes.CDLL(str(lib_path()))


class Mock:
    """The mock upstream in a child process; stopped (killed) on exit of the with block."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen[str] | None = None
        self.url = ""

    def __enter__(self) -> Mock:
        self.proc = subprocess.Popen([sys.executable, "-u", str(ROOT / "tests" / "mock_upstream.py")],
                                     stdout=subprocess.PIPE, text=True)
        assert self.proc.stdout is not None
        line = self.proc.stdout.readline()  # "mock listening on 127.0.0.1:<port>"
        if "listening on" not in line:
            self.proc.kill()
            raise RuntimeError(f"mock did not start: {line!r}")
        self.url = "http://" + line.rsplit(" ", 1)[1].strip()
        return self

    def __exit__(self, *exc: object) -> None:
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait(timeout=5)

    def get(self, path: str, key: bool = True) -> bytes:
        """GET from the mock with plain urllib (for comparing against the kernel)."""
        req = urllib.request.Request(self.url + path, headers={"Authorization": f"Bearer {KEY}"} if key else {})
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - loopback test server
            return r.read()
