# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Low-level ctypes binding for libkiko_kernel.

What and why: this file declares the C ABI functions and turns status codes into Python exceptions.
It uses only the standard library so the gateway can load the kernel without extra packages.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
from pathlib import Path

KK_OK = 0
KK_MORE = 2
KK_EINVAL = -1
KK_TIMEOUT = -4
KK_ESMALL = -8
KK_EPANIC = -99

KK_LOG_ERROR = 1
KK_LOG_WARN = 2
KK_LOG_INFO = 3
KK_LOG_DEBUG = 4

_LEVEL_BY_NAME = {
    "error": KK_LOG_ERROR,
    "warn": KK_LOG_WARN,
    "warning": KK_LOG_WARN,
    "info": KK_LOG_INFO,
    "debug": KK_LOG_DEBUG,
}
_LEVEL_TO_LOGGING = {
    KK_LOG_ERROR: logging.ERROR,
    KK_LOG_WARN: logging.WARNING,
    KK_LOG_INFO: logging.INFO,
    KK_LOG_DEBUG: logging.DEBUG,
}


class KernelError(Exception):
    """Error returned by the kernel ABI.

    `code` is the integer status code (negative for errors). `message` comes from kk_last_error().
    """

    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"kernel error {code}: {message}")


class _KkStr(ctypes.Structure):
    _fields_ = [("ptr", ctypes.c_void_p), ("len", ctypes.c_size_t)]


class _KkEvent(ctypes.Structure):
    _fields_ = [
        ("level", ctypes.c_int32),
        ("ts_ms", ctypes.c_uint64),
        ("target", _KkStr),
        ("msg", _KkStr),
        ("dropped", ctypes.c_uint64),
    ]


def _decode_kk_str(s: _KkStr) -> str:
    if not s.ptr or s.len == 0:
        return ""
    # ctypes gives c_char_p as bytes pointer; slice exact length.
    return ctypes.string_at(s.ptr, s.len).decode("utf-8", errors="replace")


class KernelEvent:
    """One kernel log event."""

    def __init__(self, level: int, ts_ms: int, target: str, msg: str, dropped: int):
        self.level = level
        self.ts_ms = ts_ms
        self.target = target
        self.msg = msg
        self.dropped = dropped

    def __repr__(self) -> str:
        return f"KernelEvent(level={self.level}, target={self.target!r}, msg={self.msg!r}, dropped={self.dropped})"


class Kernel:
    """Loaded kernel library with a small Python API."""

    def __init__(self, lib: ctypes.CDLL):
        self._lib = lib
        self._pump_thread: threading.Thread | None = None
        self._pump_stop = threading.Event()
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

        lib.kk_set_log_level.argtypes = [ctypes.c_int32]
        lib.kk_set_log_level.restype = ctypes.c_int
        lib.kk_events_next.argtypes = [ctypes.c_int32, ctypes.POINTER(_KkEvent)]
        lib.kk_events_next.restype = ctypes.c_int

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

    def set_log_level(self, level: str | int) -> None:
        if isinstance(level, str):
            key = level.lower().strip()
            if key not in _LEVEL_BY_NAME:
                raise ValueError(f"unknown log level: {level!r}")
            level_num = _LEVEL_BY_NAME[key]
        else:
            level_num = int(level)
        rc = int(self._lib.kk_set_log_level(level_num))
        if rc != KK_OK:
            self._raise(rc)

    def next_event(self, timeout_ms: int = 0) -> KernelEvent | None:
        ev = _KkEvent()
        rc = int(self._lib.kk_events_next(int(timeout_ms), ctypes.byref(ev)))
        if rc == KK_TIMEOUT:
            return None
        if rc != KK_MORE:
            self._raise(rc)
        return KernelEvent(
            level=int(ev.level),
            ts_ms=int(ev.ts_ms),
            target=_decode_kk_str(ev.target),
            msg=_decode_kk_str(ev.msg),
            dropped=int(ev.dropped),
        )

    def start_log_pump(self, logger: logging.Logger | None = None) -> threading.Thread:
        """Start a background thread that forwards kernel events to Python logging."""
        base = logger or logging.getLogger("kiko_kernel")
        if self._pump_thread and self._pump_thread.is_alive():
            return self._pump_thread
        self._pump_stop.clear()

        def run() -> None:
            while not self._pump_stop.is_set():
                ev = self.next_event(timeout_ms=100)
                if ev is None:
                    continue
                target_name = f"{base.name}.{ev.target}" if ev.target else base.name
                log = logging.getLogger(target_name)
                log.log(_LEVEL_TO_LOGGING.get(ev.level, logging.INFO), ev.msg)

        t = threading.Thread(target=run, name="kiko-kernel-log-pump", daemon=True)
        self._pump_thread = t
        t.start()
        return t

    def stop_log_pump(self) -> None:
        self._pump_stop.set()
        t = self._pump_thread
        if t and t.is_alive():
            t.join(timeout=1.0)
        self._pump_thread = None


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
