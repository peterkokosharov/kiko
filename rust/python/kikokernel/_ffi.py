# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Low-level ctypes binding for libkiko_kernel.

What and why: this file declares the C ABI functions and turns status codes into Python exceptions.
It uses only the standard library so the gateway can load the kernel without extra packages.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

KK_OK = 0
KK_EINVAL = -1
KK_ESMALL = -8
KK_EPANIC = -99


class KernelError(Exception):
    """Error returned by the kernel ABI.

    `code` is the integer status code (negative for errors). `message` comes from kk_last_error().
    """

    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"kernel error {code}: {message}")


class Kernel:
    """Loaded kernel library with a small S01 API."""

    def __init__(self, lib: ctypes.CDLL):
        self._lib = lib
        self._bind()
        self._check_abi()

    def _bind(self) -> None:
        lib = self._lib
        lib.kk_abi_version.argtypes = []
        lib.kk_abi_version.restype = ctypes.c_uint32
        lib.kk_version.argtypes = []
        lib.kk_version.restype = ctypes.c_char_p
        lib.kk_last_error.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        lib.kk_last_error.restype = ctypes.c_int
        lib.kk_selftest.argtypes = [ctypes.c_int32]
        lib.kk_selftest.restype = ctypes.c_int

    def _check_abi(self) -> None:
        version = int(self._lib.kk_abi_version())
        if version != 1:
            raise KernelError(KK_EINVAL, f"unsupported ABI version {version}, expected 1")

    @property
    def abi_version(self) -> int:
        return int(self._lib.kk_abi_version())

    @property
    def version(self) -> str:
        raw = self._lib.kk_version()
        # ctypes returns bytes for c_char_p; decode as UTF-8.
        return raw.decode("utf-8") if raw else ""

    def _last_error(self) -> str:
        needed = ctypes.c_size_t(0)
        rc = int(self._lib.kk_last_error(None, 0, ctypes.byref(needed)))
        if rc == KK_OK:
            return ""
        if rc != KK_ESMALL:
            return ""
        size = needed.value
        buf = ctypes.create_string_buffer(size)
        rc2 = int(self._lib.kk_last_error(buf, ctypes.c_size_t(size), ctypes.byref(needed)))
        if rc2 != KK_OK:
            # Best effort: return whatever bytes were copied.
            return buf.raw[: needed.value].decode("utf-8", errors="replace")
        return buf.raw[: needed.value].decode("utf-8", errors="replace")

    def _raise(self, code: int) -> None:
        raise KernelError(code, self._last_error())

    def selftest(self, mode: int) -> None:
        rc = int(self._lib.kk_selftest(int(mode)))
        if rc != KK_OK:
            self._raise(rc)


def _default_lib_path() -> Path:
    env = os.environ.get("KIKO_KERNEL_LIB")
    if env:
        return Path(env)
    ext = "dylib" if sys.platform == "darwin" else "so"
    # Package is rust/python/kikokernel/_ffi.py; library is built under rust/target/release/.
    root = Path(__file__).resolve().parents[2]
    return root / "target" / "release" / f"libkiko_kernel.{ext}"


def load(path: str | None = None) -> Kernel:
    """Load libkiko_kernel and return a Kernel wrapper.

    Raises OSError if the shared library cannot be loaded.
    Raises KernelError if the ABI version is not supported.
    """
    lib_path = Path(path) if path else _default_lib_path()
    lib = ctypes.CDLL(str(lib_path))
    return Kernel(lib)
