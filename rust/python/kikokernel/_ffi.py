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
KK_TIMEOUT = 1
KK_EOF = 2
KK_MORE = 3
KK_EINVAL = -1
KK_EIO = -2
KK_ECONNECT = -3
KK_ETLS = -4
KK_ETIMEDOUT = -5
KK_ELOST = -6
KK_ETOOBIG = -7
KK_ESMALL = -8
KK_ESTATE = -9
KK_ECLOSED = -10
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

class _KkServerOpts(ctypes.Structure):
    _fields_ = [
        ("host", _KkStr),
        ("port", ctypes.c_uint16),
        ("max_connections", ctypes.c_uint32),
        ("max_body", ctypes.c_uint64),
        ("max_header_bytes", ctypes.c_uint32),
        ("idle_timeout_ms", ctypes.c_uint32),
        ("queue_len", ctypes.c_uint32),
    ]

class _KkReqInfo(ctypes.Structure):
    _fields_ = [
        ("method", _KkStr),
        ("path", _KkStr),
        ("query", _KkStr),
        ("body", _KkStr),
        ("client_ip", _KkStr),
        ("client_port", ctypes.c_uint16),
        ("header_count", ctypes.c_uint32),
        ("http_minor", ctypes.c_uint8),
    ]

class _KkHeader(ctypes.Structure):
    _fields_ = [("name", _KkStr), ("value", _KkStr)]

class _KkServerStats(ctypes.Structure):
    _fields_ = [
        ("active_connections", ctypes.c_uint32),
        ("active_requests", ctypes.c_uint32),
        ("total_requests", ctypes.c_uint64),
        ("rejected", ctypes.c_uint64),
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

        lib.kk_server_start.argtypes = [ctypes.POINTER(_KkServerOpts), ctypes.POINTER(ctypes.c_void_p)]
        lib.kk_server_start.restype = ctypes.c_int
        lib.kk_server_port.argtypes = [ctypes.c_void_p]
        lib.kk_server_port.restype = ctypes.c_uint16
        lib.kk_server_accept.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p)]
        lib.kk_server_accept.restype = ctypes.c_int
        lib.kk_server_stop.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.kk_server_stop.restype = ctypes.c_int
        lib.kk_server_free.argtypes = [ctypes.c_void_p]
        lib.kk_server_free.restype = None
        lib.kk_server_stats_get.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkServerStats)]
        lib.kk_server_stats_get.restype = ctypes.c_int

        lib.kk_req_info_get.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkReqInfo)]
        lib.kk_req_info_get.restype = ctypes.c_int
        lib.kk_req_header.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_KkStr), ctypes.POINTER(_KkStr)]
        lib.kk_req_header.restype = ctypes.c_int
        lib.kk_req_respond.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
        lib.kk_req_respond.restype = ctypes.c_int
        lib.kk_req_free.argtypes = [ctypes.c_void_p]
        lib.kk_req_free.restype = None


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

    def server(self, host: str = "127.0.0.1", port: int = 0, **kwargs) -> "Server":
        opts = _KkServerOpts()
        host_b = ctypes.create_string_buffer(host.encode("utf-8"))
        opts.host = _KkStr(ctypes.cast(host_b, ctypes.c_void_p), len(host_b) - 1)
        opts.port = int(port)
        opts.max_connections = int(kwargs.get("max_connections", 0))
        opts.max_body = int(kwargs.get("max_body", 0))
        opts.max_header_bytes = int(kwargs.get("max_header_bytes", 0))
        opts.idle_timeout_ms = int(kwargs.get("idle_timeout_ms", 0))
        opts.queue_len = int(kwargs.get("queue_len", 0))
        out = ctypes.c_void_p()
        rc = int(self._lib.kk_server_start(ctypes.byref(opts), ctypes.byref(out)))
        if rc != KK_OK:
            self._raise(rc)
        # keep host_b alive until after call (it is)
        return Server(self._lib, out.value)



class Request:
    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._h = ctypes.c_void_p(handle)
        self._freed = False
        info = _KkReqInfo()
        rc = int(lib.kk_req_info_get(self._h, ctypes.byref(info)))
        if rc != KK_OK:
            raise KernelError(rc, "")
        self.method = _decode_kk_str(info.method)
        self.path = _decode_kk_str(info.path)
        self.query = _decode_kk_str(info.query)
        self.body = ctypes.string_at(info.body.ptr, info.body.len) if info.body.ptr and info.body.len else b""
        self.client_ip = _decode_kk_str(info.client_ip)
        self.client_port = int(info.client_port)
        self.http_minor = int(info.http_minor)
        self.headers: list[tuple[str, str]] = []
        for i in range(int(info.header_count)):
            n = _KkStr(); v = _KkStr()
            rc2 = int(lib.kk_req_header(self._h, i, ctypes.byref(n), ctypes.byref(v)))
            if rc2 == KK_OK:
                self.headers.append((_decode_kk_str(n), _decode_kk_str(v)))

    def respond(self, status: int, body: bytes | str = b"", headers: list[tuple[str, str]] | None = None) -> None:
        if self._freed:
            raise RuntimeError("request already freed")
        if isinstance(body, str):
            body = body.encode("utf-8")
        hdrs = headers or []
        arr = (_KkHeader * len(hdrs))()
        # keep string buffers alive
        keep = []
        for i, (k, v) in enumerate(hdrs):
            kb = ctypes.create_string_buffer(k.encode("utf-8"))
            vb = ctypes.create_string_buffer(v.encode("utf-8"))
            keep.extend([kb, vb])
            arr[i].name = _KkStr(ctypes.cast(kb, ctypes.c_void_p), len(kb) - 1)
            arr[i].value = _KkStr(ctypes.cast(vb, ctypes.c_void_p), len(vb) - 1)
        body_buf = ctypes.create_string_buffer(body, len(body)) if body else None
        body_ptr = ctypes.cast(body_buf, ctypes.c_void_p) if body_buf else ctypes.c_void_p(0)
        hdr_ptr = ctypes.cast(arr, ctypes.c_void_p) if hdrs else ctypes.c_void_p(0)
        rc = int(self._lib.kk_req_respond(self._h, int(status), hdr_ptr, len(hdrs), body_ptr, len(body)))
        if rc != KK_OK:
            # get last error
            needed = ctypes.c_size_t(0)
            self._lib.kk_last_error(None, 0, ctypes.byref(needed))
            n = needed.value
            buf = ctypes.create_string_buffer(n)
            self._lib.kk_last_error(buf, ctypes.c_size_t(n), ctypes.byref(needed))
            msg = buf.raw[:needed.value].decode("utf-8", errors="replace")
            raise KernelError(rc, msg)

    def respond_json(self, status: int, obj) -> None:
        import json
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.respond(status, body, [("Content-Type", "application/json")])

    def free(self) -> None:
        if not self._freed and self._h:
            self._lib.kk_req_free(self._h)
            self._freed = True

    def __del__(self) -> None:
        try:
            self.free()
        except Exception:
            pass


class Server:
    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._h = ctypes.c_void_p(handle)

    @property
    def port(self) -> int:
        return int(self._lib.kk_server_port(self._h))

    def accept(self, timeout_ms: int = 1000) -> Request | None:
        out = ctypes.c_void_p()
        rc = int(self._lib.kk_server_accept(self._h, int(timeout_ms), ctypes.byref(out)))
        if rc == KK_TIMEOUT or rc == KK_EOF:
            return None
        if rc != KK_OK:
            needed = ctypes.c_size_t(0)
            self._lib.kk_last_error(None, 0, ctypes.byref(needed))
            n = needed.value
            buf = ctypes.create_string_buffer(n)
            self._lib.kk_last_error(buf, ctypes.c_size_t(n), ctypes.byref(needed))
            msg = buf.raw[:needed.value].decode("utf-8", errors="replace")
            raise KernelError(rc, msg)
        return Request(self._lib, out.value)

    def stop(self, drain_ms: int = 0) -> None:
        rc = int(self._lib.kk_server_stop(self._h, int(drain_ms)))
        if rc != KK_OK:
            raise KernelError(rc, "")

    def stats(self) -> dict:
        st = _KkServerStats()
        rc = int(self._lib.kk_server_stats_get(self._h, ctypes.byref(st)))
        if rc != KK_OK:
            raise KernelError(rc, "")
        return {
            "active_connections": int(st.active_connections),
            "active_requests": int(st.active_requests),
            "total_requests": int(st.total_requests),
            "rejected": int(st.rejected),
        }

    def free(self) -> None:
        if self._h:
            self._lib.kk_server_free(self._h)
            self._h = None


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
