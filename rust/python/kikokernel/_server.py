# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Server/client wrapper classes for kikokernel."""

from __future__ import annotations

import ctypes
import json

from ._ffi import (
    KK_OK, KK_TIMEOUT, KK_EOF, KK_ECLOSED, KK_ESMALL, KK_MORE,
    _KkStr, _KkReqInfo, _KkHeader, _KkServerStats, _decode_kk_str, KernelError, ClientGone,
)

class _KkWsOpts(ctypes.Structure):
    _fields_ = [("max_frame", ctypes.c_uint32), ("max_message", ctypes.c_uint32)]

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

    def stream_begin(self, status: int = 200, headers: list[tuple[str, str]] | None = None) -> None:
        hdrs = headers or []
        arr = (_KkHeader * len(hdrs))()
        keep = []
        for i, (k, v) in enumerate(hdrs):
            kb = ctypes.create_string_buffer(k.encode("utf-8"))
            vb = ctypes.create_string_buffer(v.encode("utf-8"))
            keep.extend([kb, vb])
            arr[i].name = _KkStr(ctypes.cast(kb, ctypes.c_void_p), len(kb) - 1)
            arr[i].value = _KkStr(ctypes.cast(vb, ctypes.c_void_p), len(vb) - 1)
        hdr_ptr = ctypes.cast(arr, ctypes.c_void_p) if hdrs else ctypes.c_void_p(0)
        rc = int(self._lib.kk_req_stream_begin(self._h, int(status), hdr_ptr, len(hdrs)))
        if rc != KK_OK:
            self._raise(rc)

    def stream_write(self, data: bytes | str) -> None:
        if isinstance(data, str):
            data = data.encode("utf-8")
        buf = ctypes.create_string_buffer(data, len(data)) if data else None
        ptr = ctypes.cast(buf, ctypes.c_void_p) if buf else ctypes.c_void_p(0)
        rc = int(self._lib.kk_req_stream_write(self._h, ptr, len(data)))
        if rc == KK_ECLOSED:
            raise ClientGone(KK_ECLOSED, "client gone")
        if rc != KK_OK:
            self._raise(rc)

    def stream_ping(self) -> None:
        rc = int(self._lib.kk_req_stream_ping(self._h))
        if rc == KK_ECLOSED:
            raise ClientGone(KK_ECLOSED, "client gone")
        if rc != KK_OK:
            self._raise(rc)

    def stream_end(self) -> None:
        rc = int(self._lib.kk_req_stream_end(self._h))
        if rc != KK_OK:
            self._raise(rc)

    def stream(self, status: int = 200, headers: list[tuple[str, str]] | None = None):
        req = self
        class _S:
            def __enter__(self_inner):
                req.stream_begin(status, headers)
                return req
            def __exit__(self_inner, exc_type, exc, tb):
                try:
                    if exc_type is None:
                        req.stream_end()
                finally:
                    req.free()
                return False
        return _S()


    def websocket(self, max_frame: int = 0, max_message: int = 0):
        lib = self._lib
        lib.kk_req_ws_accept.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkWsOpts), ctypes.POINTER(ctypes.c_void_p)]
        lib.kk_req_ws_accept.restype = ctypes.c_int
        lib.kk_ws_recv.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(_KkStr)]
        lib.kk_ws_recv.restype = ctypes.c_int
        lib.kk_ws_send.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_size_t]
        lib.kk_ws_send.restype = ctypes.c_int
        lib.kk_ws_close.argtypes = [ctypes.c_void_p, ctypes.c_uint16, _KkStr]
        lib.kk_ws_close.restype = ctypes.c_int
        lib.kk_ws_free.argtypes = [ctypes.c_void_p]
        lib.kk_ws_free.restype = None
        opts = _KkWsOpts(max_frame=int(max_frame), max_message=int(max_message))
        out = ctypes.c_void_p()
        rc = int(lib.kk_req_ws_accept(self._h, ctypes.byref(opts), ctypes.byref(out)))
        if rc != KK_OK:
            self._h = None
            self._raise(rc)
        self._h = None
        self._freed = True
        return WebSocket(lib, out.value)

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

    def stop(self, drain_ms: int = 0) -> bool:
        rc = int(self._lib.kk_server_stop(self._h, int(drain_ms)))
        if rc == KK_TIMEOUT:
            return False
        if rc != KK_OK:
            raise KernelError(rc, "")
        return True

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

    def websocket(self, max_frame: int = 0, max_message: int = 0):
        lib = self._lib
        lib.kk_req_ws_accept.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkWsOpts), ctypes.POINTER(ctypes.c_void_p)]
        lib.kk_req_ws_accept.restype = ctypes.c_int
        lib.kk_ws_recv.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(_KkStr)]
        lib.kk_ws_recv.restype = ctypes.c_int
        lib.kk_ws_send.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_size_t]
        lib.kk_ws_send.restype = ctypes.c_int
        lib.kk_ws_close.argtypes = [ctypes.c_void_p, ctypes.c_uint16, _KkStr]
        lib.kk_ws_close.restype = ctypes.c_int
        lib.kk_ws_free.argtypes = [ctypes.c_void_p]
        lib.kk_ws_free.restype = None
        opts = _KkWsOpts(max_frame=int(max_frame), max_message=int(max_message))
        out = ctypes.c_void_p()
        rc = int(lib.kk_req_ws_accept(self._h, ctypes.byref(opts), ctypes.byref(out)))
        if rc != KK_OK:
            self._h = None
            self._raise(rc)
        self._h = None
        self._freed = True
        return WebSocket(lib, out.value)

    def free(self) -> None:
        if self._h:
            self._lib.kk_server_free(self._h)
            self._h = None



class WebSocket:
    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._h = ctypes.c_void_p(handle)

    def recv(self, timeout_ms: int = 30000):
        kind = ctypes.c_int32(0)
        msg = _KkStr()
        rc = int(self._lib.kk_ws_recv(self._h, int(timeout_ms), ctypes.byref(kind), ctypes.byref(msg)))
        if rc == KK_EOF:
            return None
        if rc == KK_TIMEOUT:
            return ("timeout", None)
        if rc != KK_MORE:
            raise KernelError(rc, "ws_recv")
        data = ctypes.string_at(msg.ptr, msg.len)
        return (int(kind.value), data)

    def send_text(self, text: str) -> None:
        b = text.encode("utf-8")
        buf = ctypes.create_string_buffer(b, len(b))
        rc = int(self._lib.kk_ws_send(self._h, 1, ctypes.cast(buf, ctypes.c_void_p), len(b)))
        if rc != KK_OK:
            raise KernelError(rc, "ws_send")

    def send_bytes(self, data: bytes) -> None:
        buf = ctypes.create_string_buffer(data, len(data)) if data else None
        ptr = ctypes.cast(buf, ctypes.c_void_p) if buf else ctypes.c_void_p(0)
        rc = int(self._lib.kk_ws_send(self._h, 2, ptr, len(data)))
        if rc != KK_OK:
            raise KernelError(rc, "ws_send")

    def close(self, code: int = 1000, reason: str = "") -> None:
        b = reason.encode("utf-8")
        rs = _KkStr(ctypes.cast(ctypes.c_char_p(b), ctypes.c_void_p), len(b))
        self._lib.kk_ws_close(self._h, int(code), rs)

    def free(self) -> None:
        if self._h:
            self._lib.kk_ws_free(self._h)
            self._h = None

    def __del__(self):
        try: self.free()
        except Exception: pass
