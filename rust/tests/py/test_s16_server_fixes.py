# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-sonnet-5-5
"""Regression tests for the Opus review findings in the server side and the WebSocket code: partial frame kept
across a read timeout, empty stream_write, long-lived handles stay counted, failed upgrade frees the handle,
Server.websocket, Content-Length checks, reason phrases."""
import socket
import struct
import threading
import time
import unittest

import kktest
from test_s12_ws import ws_connect, ws_recv, ws_send


def _raw(port, data: bytes, read_until: bytes = b"\r\n\r\n", timeout=3.0) -> bytes:
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    s.sendall(data)
    got = b""
    try:
        while read_until not in got:
            d = s.recv(4096)
            if not d:
                break
            got += d
    except socket.timeout:
        pass
    s.close()
    return got


class ServerFixes(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))
        self.srv = self.k.server("127.0.0.1", 0)

    def tearDown(self):
        self.srv.free()

    def _serve_once(self, fn):
        def run():
            req = self.srv.accept(timeout_ms=3000)
            if req is not None:
                try:
                    fn(req)
                finally:
                    req.free()
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t

    def test_ws_partial_frame_survives_read_timeout(self):
        result = {"timeouts": 0, "msg": None}

        def worker():
            req = self.srv.accept(timeout_ms=3000)
            ws = req.websocket()
            for _ in range(40):
                m = ws.recv(timeout_ms=100)
                if m == ("timeout", None):
                    result["timeouts"] += 1
                    continue
                result["msg"] = m
                break
            ws.free()

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        s = ws_connect(self.srv.port)
        payload = b"hello world, split in the middle"
        mask = b"\x01\x02\x03\x04"
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        frame = bytes([0x81, 0x80 | len(payload)]) + mask + masked
        s.sendall(frame[:10])  # header + mask + a few payload bytes
        time.sleep(0.5)  # several 100 ms read timeouts happen mid-frame
        s.sendall(frame[10:])
        t.join(timeout=5)
        s.close()
        self.assertGreaterEqual(result["timeouts"], 2)
        self.assertEqual(result["msg"], (1, payload))

    def test_stream_write_empty_is_noop(self):
        def fn(req):
            req.stream_begin(200, [("Content-Type", "text/plain")])
            req.stream_write(b"")
            req.stream_write(b"abc")
            req.stream_write(b"")
            time.sleep(0.2)
            req.stream_end()

        t = self._serve_once(fn)
        got = _raw(self.srv.port, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", read_until=b"0\r\n\r\n")
        t.join(timeout=3)
        head, _, body = got.partition(b"\r\n\r\n")
        self.assertEqual(body, b"3\r\nabc\r\n0\r\n\r\n")

    def test_long_lived_handle_stays_counted(self):
        def fn(req):
            time.sleep(1.5)
            st = self.srv.stats()
            self.seen = (st["active_connections"], st["active_requests"])
            req.respond(200, b"ok")

        self.seen = None
        t = self._serve_once(fn)
        got = _raw(self.srv.port, b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", read_until=b"ok")
        t.join(timeout=3)
        self.assertEqual(self.seen, (1, 1))
        self.assertIn(b"200 OK", got)

    def test_failed_upgrade_frees_handle(self):
        errors = []

        def worker():
            for _ in range(5):
                req = self.srv.accept(timeout_ms=3000)
                try:
                    req.websocket()
                except Exception as e:  # KernelError
                    errors.append(e)
                self.assertTrue(req._freed)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        for _ in range(5):
            _raw(self.srv.port, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        t.join(timeout=5)
        self.assertEqual(len(errors), 5)
        for _ in range(30):
            if self.srv.stats()["active_connections"] == 0:
                break
            time.sleep(0.1)
        self.assertEqual(self.srv.stats()["active_connections"], 0)

    def test_server_websocket_accepts_and_upgrades(self):
        box = {}

        def worker():
            ws = self.srv.websocket(timeout_ms=3000)
            box["m"] = ws.recv(timeout_ms=3000)
            ws.send_text("pong")
            ws.free()

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        s = ws_connect(self.srv.port)
        ws_send(s, 1, b"ping")
        self.assertEqual(ws_recv(s), (1, b"pong"))
        t.join(timeout=3)
        s.close()
        self.assertEqual(box["m"], (1, b"ping"))

    def test_bad_and_duplicate_content_length(self):
        for cl in (b"Content-Length: abc\r\n", b"Content-Length: 1\r\nContent-Length: 2\r\n", b"Content-Length: -1\r\n"):
            got = _raw(self.srv.port, b"POST / HTTP/1.1\r\nHost: x\r\n" + cl + b"\r\nxx")
            self.assertTrue(got.startswith(b"HTTP/1.1 400"), (cl, got[:40]))

        def fn(req):
            req.respond(200, req.body)

        t = self._serve_once(fn)  # an identical repeat is harmless
        got = _raw(self.srv.port, b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\nab",
                   read_until=b"ab")
        t.join(timeout=3)
        self.assertTrue(got.startswith(b"HTTP/1.1 200"), got[:40])

    def test_unknown_status_reason_is_not_ok(self):
        t = self._serve_once(lambda req: req.respond(299, b"x"))
        got = _raw(self.srv.port, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        t.join(timeout=3)
        line = got.split(b"\r\n", 1)[0]
        self.assertEqual(line, b"HTTP/1.1 299 Success")
        t = self._serve_once(lambda req: req.respond(429, b"x"))
        got = _raw(self.srv.port, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        t.join(timeout=3)
        self.assertEqual(got.split(b"\r\n", 1)[0], b"HTTP/1.1 429 Too Many Requests")


class Tokens(unittest.TestCase):
    def test_estimate_text_takes_bytes_that_are_not_utf8(self):
        import ctypes

        class KkStr(ctypes.Structure):
            _fields_ = [("ptr", ctypes.c_void_p), ("len", ctypes.c_size_t)]

        lib = kktest.raw()
        lib.kk_tokens_estimate_text.argtypes = [KkStr]
        lib.kk_tokens_estimate_text.restype = ctypes.c_uint64
        data = ctypes.create_string_buffer(bytes([255, 254, 253, 252, 251]), 5)
        self.assertEqual(lib.kk_tokens_estimate_text(KkStr(ctypes.cast(data, ctypes.c_void_p), 5)), 2)
        self.assertEqual(lib.kk_tokens_estimate_text(KkStr(None, 0)), 0)


if __name__ == "__main__":
    unittest.main()
