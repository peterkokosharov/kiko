# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""SSE helpers backed by libkiko_kernel."""

from __future__ import annotations

import ctypes
import json
from typing import Any

from ._ffi import KK_OK, KK_MORE, KK_ESMALL, _KkStr, _decode_kk_str, KernelError


class _KkSseEvent(ctypes.Structure):
    _fields_ = [
        ("event", _KkStr),
        ("has_event", ctypes.c_uint8),
        ("data", _KkStr),
        ("id", _KkStr),
        ("has_id", ctypes.c_uint8),
    ]


class SseEvent:
    def __init__(self, event: str | None, data: str, id: str | None = None):
        self.event = event
        self.data = data
        self.id = id

    def __repr__(self) -> str:
        return f"SseEvent(event={self.event!r}, data={self.data!r}, id={self.id!r})"


def _bind(lib: ctypes.CDLL) -> None:
    if hasattr(lib, "_sse_bound"):
        return
    lib.kk_sse_encode.argtypes = [_KkStr, _KkStr, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    lib.kk_sse_encode.restype = ctypes.c_int
    lib.kk_sse_parser_new.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.kk_sse_parser_new.restype = ctypes.c_int
    lib.kk_sse_parser_feed.argtypes = [ctypes.c_void_p, _KkStr, ctypes.POINTER(_KkSseEvent)]
    lib.kk_sse_parser_feed.restype = ctypes.c_int
    lib.kk_sse_parser_finish.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkSseEvent)]
    lib.kk_sse_parser_finish.restype = ctypes.c_int
    lib.kk_sse_parser_free.argtypes = [ctypes.c_void_p]
    lib.kk_sse_parser_free.restype = None
    lib._sse_bound = True


def sse_encode(event: str | None, data: Any, lib: ctypes.CDLL | None = None) -> bytes:
    """Encode one SSE frame. dict/list becomes compact JSON (ensure_ascii=False)."""
    if lib is None:
        import os, sys
        from pathlib import Path
        env = os.environ.get("KIKO_KERNEL_LIB")
        ext = "dylib" if sys.platform == "darwin" else "so"
        root = Path(__file__).resolve().parents[2]
        lib = ctypes.CDLL(str(Path(env) if env else root / "target" / "release" / f"libkiko_kernel.{ext}"))
    _bind(lib)
    ev = "" if not event else str(event)
    if isinstance(data, (dict, list)):
        text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    elif isinstance(data, bytes):
        text = data.decode("utf-8")
    else:
        text = str(data)
    evb = ev.encode("utf-8")
    db = text.encode("utf-8")
    evs = _KkStr(ctypes.cast(ctypes.c_char_p(evb), ctypes.c_void_p), len(evb))
    ds = _KkStr(ctypes.cast(ctypes.c_char_p(db), ctypes.c_void_p), len(db))
    needed = ctypes.c_size_t(0)
    rc = int(lib.kk_sse_encode(evs, ds, None, 0, ctypes.byref(needed)))
    if rc != KK_ESMALL:
        raise KernelError(rc, "sse_encode")
    buf = ctypes.create_string_buffer(needed.value)
    rc2 = int(lib.kk_sse_encode(evs, ds, ctypes.cast(buf, ctypes.c_void_p), needed.value, ctypes.byref(needed)))
    if rc2 != KK_OK:
        raise KernelError(rc2, "sse_encode")
    return buf.raw[:needed.value]


class SseParser:
    def __init__(self, lib: ctypes.CDLL):
        _bind(lib)
        self._lib = lib
        out = ctypes.c_void_p()
        rc = int(lib.kk_sse_parser_new(ctypes.byref(out)))
        if rc != KK_OK:
            raise KernelError(rc, "sse_parser_new")
        self._h = out

    def _event_from_c(self, ev: _KkSseEvent) -> SseEvent:
        return SseEvent(
            event=_decode_kk_str(ev.event) if ev.has_event else None,
            data=_decode_kk_str(ev.data),
            id=_decode_kk_str(ev.id) if ev.has_id else None,
        )

    def feed(self, line: str) -> SseEvent | None:
        b = line.encode("utf-8")
        s = _KkStr(ctypes.cast(ctypes.c_char_p(b), ctypes.c_void_p), len(b))
        ev = _KkSseEvent()
        rc = int(self._lib.kk_sse_parser_feed(self._h, s, ctypes.byref(ev)))
        if rc == KK_OK:
            return None
        if rc == KK_MORE:
            return self._event_from_c(ev)
        raise KernelError(rc, "sse_parser_feed")

    def finish(self) -> SseEvent | None:
        ev = _KkSseEvent()
        rc = int(self._lib.kk_sse_parser_finish(self._h, ctypes.byref(ev)))
        if rc == KK_OK:
            return None
        if rc == KK_MORE:
            return self._event_from_c(ev)
        raise KernelError(rc, "sse_parser_finish")

    def close(self) -> None:
        if self._h:
            self._lib.kk_sse_parser_free(self._h)
            self._h = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
