# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
from __future__ import annotations

import ctypes
from ._ffi import (
    KK_OK, KK_EOF, KK_EINVAL, KK_ESMALL,
    _KkStr, _KkHeader, _decode_kk_str, KernelError,
)

class _KkRetry(ctypes.Structure):
    _fields_ = [
        ("attempts", ctypes.c_uint32),
        ("base_delay_ms", ctypes.c_uint32),
        ("max_delay_ms", ctypes.c_uint32),
        ("budget_ms", ctypes.c_uint32),
        ("retry_statuses", ctypes.POINTER(ctypes.c_uint16)),
        ("n_statuses", ctypes.c_size_t),
        ("jitter", ctypes.c_uint8),
        ("ping_interval_ms", ctypes.c_uint32),
    ]


class _KkClientOpts(ctypes.Structure):
    _fields_ = [
        ("connect_timeout_ms", ctypes.c_uint32),
        ("max_idle", ctypes.c_uint32),
        ("idle_ttl_ms", ctypes.c_uint32),
        ("user_agent", _KkStr),
        ("ca_bundle", _KkStr),
    ]

class _KkHttpReq(ctypes.Structure):
    _fields_ = [
        ("method", _KkStr),
        ("url", _KkStr),
        ("headers", ctypes.c_void_p),
        ("n_headers", ctypes.c_size_t),
        ("body", ctypes.c_void_p),
        ("body_len", ctypes.c_size_t),
        ("timeout_ms", ctypes.c_uint32),
    ]

def _bind(lib: ctypes.CDLL) -> None:
    if hasattr(lib, "_client_bound"):
        return
    lib.kk_client_new.argtypes = [ctypes.POINTER(_KkClientOpts), ctypes.POINTER(ctypes.c_void_p)]
    lib.kk_client_new.restype = ctypes.c_int
    lib.kk_client_free.argtypes = [ctypes.c_void_p]
    lib.kk_client_free.restype = None
    lib.kk_http_send.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkHttpReq), ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32)]
    lib.kk_http_send.restype = ctypes.c_int
    lib.kk_resp_status.argtypes = [ctypes.c_void_p]
    lib.kk_resp_status.restype = ctypes.c_int
    lib.kk_resp_header_count.argtypes = [ctypes.c_void_p]
    lib.kk_resp_header_count.restype = ctypes.c_uint32
    lib.kk_resp_header.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_KkStr), ctypes.POINTER(_KkStr)]
    lib.kk_resp_header.restype = ctypes.c_int
    lib.kk_resp_read.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    lib.kk_resp_read.restype = ctypes.c_int
    lib.kk_resp_next_line.argtypes = [ctypes.c_void_p, ctypes.POINTER(_KkStr)]
    lib.kk_resp_next_line.restype = ctypes.c_int
    # next_event uses KkSseEvent from sse module; bind lazily in method
    lib.kk_resp_free.argtypes = [ctypes.c_void_p]
    lib.kk_resp_free.restype = None
    lib._client_bound = True

class Response:
    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._h = ctypes.c_void_p(handle)

    @property
    def status(self) -> int:
        return int(self._lib.kk_resp_status(self._h))

    def headers(self) -> list[tuple[str,str]]:
        n = int(self._lib.kk_resp_header_count(self._h))
        out = []
        for i in range(n):
            name=_KkStr(); value=_KkStr()
            rc=int(self._lib.kk_resp_header(self._h, i, ctypes.byref(name), ctypes.byref(value)))
            if rc==KK_OK:
                out.append((_decode_kk_str(name), _decode_kk_str(value)))
        return out

    def read(self, n: int = 65536) -> bytes:
        buf = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t(0)
        rc = int(self._lib.kk_resp_read(self._h, ctypes.cast(buf, ctypes.c_void_p), n, ctypes.byref(got)))
        if rc == KK_EOF:
            return b""
        if rc != KK_OK:
            raise KernelError(rc, "resp_read")
        return buf.raw[:got.value]

    def read_all(self) -> bytes:
        chunks = []
        while True:
            b = self.read()
            if not b:
                break
            chunks.append(b)
        return b"".join(chunks)

    def free(self) -> None:
        if self._h:
            self._lib.kk_resp_free(self._h)
            self._h = None

    def __del__(self):
        try: self.free()
        except Exception: pass

class Client:
    def __init__(self, lib: ctypes.CDLL, handle: int):
        self._lib = lib
        self._h = ctypes.c_void_p(handle)

    def send(self, method: str, url: str, headers: list[tuple[str,str]] | None = None, body: bytes | str = b"", timeout_ms: int = 60000, retry=None, ping_to=None) -> Response:
        if isinstance(body, str): body = body.encode('utf-8')
        hdrs = headers or []
        arr = (_KkHeader * len(hdrs))()
        keep = []
        for i,(k,v) in enumerate(hdrs):
            kb=ctypes.create_string_buffer(k.encode('utf-8'))
            vb=ctypes.create_string_buffer(v.encode('utf-8'))
            keep.extend([kb,vb])
            arr[i].name=_KkStr(ctypes.cast(kb, ctypes.c_void_p), len(kb)-1)
            arr[i].value=_KkStr(ctypes.cast(vb, ctypes.c_void_p), len(vb)-1)
        method_b=ctypes.create_string_buffer(method.encode('utf-8'))
        url_b=ctypes.create_string_buffer(url.encode('utf-8'))
        body_buf = ctypes.create_string_buffer(body, len(body)) if body else None
        req = _KkHttpReq()
        req.method=_KkStr(ctypes.cast(method_b, ctypes.c_void_p), len(method_b)-1)
        req.url=_KkStr(ctypes.cast(url_b, ctypes.c_void_p), len(url_b)-1)
        req.headers=ctypes.cast(arr, ctypes.c_void_p) if hdrs else ctypes.c_void_p(0)
        req.n_headers=len(hdrs)
        req.body=ctypes.cast(body_buf, ctypes.c_void_p) if body_buf else ctypes.c_void_p(0)
        req.body_len=len(body)
        req.timeout_ms=int(timeout_ms)
        retry_ptr = ctypes.c_void_p(0)
        retry_obj = None
        status_arr = None
        if retry:
            retry_obj = _KkRetry()
            retry_obj.attempts = int(retry.get('attempts', 0))
            retry_obj.base_delay_ms = int(retry.get('base_delay_ms', 0))
            retry_obj.max_delay_ms = int(retry.get('max_delay_ms', 0))
            retry_obj.budget_ms = int(retry.get('budget_ms', 0))
            statuses = retry.get('retry_statuses')
            if statuses:
                status_arr = (ctypes.c_uint16 * len(statuses))(*[int(x) for x in statuses])
                retry_obj.retry_statuses = ctypes.cast(status_arr, ctypes.POINTER(ctypes.c_uint16))
                retry_obj.n_statuses = len(statuses)
            else:
                retry_obj.retry_statuses = ctypes.POINTER(ctypes.c_uint16)()
                retry_obj.n_statuses = 0
            retry_obj.jitter = 1 if retry.get('jitter', True) else 0
            retry_obj.ping_interval_ms = int(retry.get('ping_interval_ms', 0))
            retry_ptr = ctypes.cast(ctypes.pointer(retry_obj), ctypes.c_void_p)
        ping_ptr = ctypes.c_void_p(0)
        if ping_to is not None:
            h = getattr(ping_to, '_h', None)
            if h is not None:
                ping_ptr = h if isinstance(h, ctypes.c_void_p) else ctypes.c_void_p(h)
        out = ctypes.c_void_p(); attempts = ctypes.c_uint32(0)
        rc = int(self._lib.kk_http_send(self._h, ctypes.byref(req), retry_ptr, ping_ptr, ctypes.byref(out), ctypes.byref(attempts)))
        self.last_attempts = int(attempts.value)
        if rc != KK_OK:
            # fetch last error
            needed=ctypes.c_size_t(0); self._lib.kk_last_error(None,0,ctypes.byref(needed))
            n=needed.value; buf=ctypes.create_string_buffer(n)
            self._lib.kk_last_error(buf, ctypes.c_size_t(n), ctypes.byref(needed))
            msg=buf.raw[:needed.value].decode('utf-8', errors='replace')
            raise KernelError(rc, msg)
        return Response(self._lib, out.value)

    def free(self) -> None:
        if self._h:
            self._lib.kk_client_free(self._h)
            self._h = None

    def __del__(self):
        try: self.free()
        except Exception: pass

def make_client(lib: ctypes.CDLL, user_agent: str = "", ca_bundle: str = "", connect_timeout_ms: int = 10000, max_idle: int = 4, idle_ttl_ms: int = 30000):
    _bind(lib)
    opts = _KkClientOpts()
    ua_b = ctypes.create_string_buffer(user_agent.encode("utf-8"))
    ca_b = ctypes.create_string_buffer(ca_bundle.encode("utf-8"))
    opts.connect_timeout_ms = int(connect_timeout_ms)
    opts.max_idle = int(max_idle)
    opts.idle_ttl_ms = int(idle_ttl_ms)
    opts.user_agent = _KkStr(ctypes.cast(ua_b, ctypes.c_void_p), len(ua_b)-1)
    opts.ca_bundle = _KkStr(ctypes.cast(ca_b, ctypes.c_void_p), len(ca_b)-1)
    out = ctypes.c_void_p()
    rc = int(lib.kk_client_new(ctypes.byref(opts), ctypes.byref(out)))
    if rc != KK_OK:
        raise KernelError(rc, "client_new")
    return Client(lib, out.value)
