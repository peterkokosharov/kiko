# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-sonnet-5-5
"""POST retry rule: retried only when the upstream did not process the request (429/503 with Retry-After honoured
within the budget, connect refused). Never after the request was sent with an unknown outcome (read timeout) or
once response bytes were delivered (stream started, then dropped)."""
import socket
import threading
import time
import unittest

import kktest
from test_s15_client_fixes import HEAD, RawServer, _chunk

RETRY = {"attempts": 3, "base_delay_ms": 20, "max_delay_ms": 50, "budget_ms": 5000, "jitter": False,
         "ping_interval_ms": 10}
BODY = b'{"model":"m"}'
OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok"


class PostRetry(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))
        self.calls = 0
        self.lock = threading.Lock()

    def count(self):
        with self.lock:
            self.calls += 1
            return self.calls

    def post(self, url, retry=RETRY, timeout_ms=60000):
        c = self.k.client()
        try:
            r = c.send("POST", url, body=BODY, timeout_ms=timeout_ms, retry=retry)
            status = r.status
            r.read_all()
            r.free()
            return status, c.last_attempts
        finally:
            c.free()

    def test_429_then_200_is_retried(self):
        def handler(conn):
            if self.count() == 1:
                conn.sendall(b"HTTP/1.1 429 Too Many Requests\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            else:
                conn.sendall(OK)

        srv = RawServer(handler)
        try:
            status, attempts = self.post(srv.url + "/")
        finally:
            srv.close()
        self.assertEqual((status, attempts, self.calls), (200, 2, 2))

    def test_503_with_retry_after_is_retried_within_budget(self):
        def handler(conn):
            if self.count() == 1:
                conn.sendall(b"HTTP/1.1 503 Service Unavailable\r\nRetry-After: 1\r\nContent-Length: 0\r\n"
                             b"Connection: close\r\n\r\n")
            else:
                conn.sendall(OK)

        srv = RawServer(handler)
        start = time.time()
        try:
            status, attempts = self.post(srv.url + "/")
        finally:
            srv.close()
        self.assertEqual((status, attempts), (200, 2))
        self.assertGreaterEqual(time.time() - start, 0.9)  # Retry-After honoured

    def test_500_is_not_retried_for_post(self):
        def handler(conn):
            self.count()
            conn.sendall(b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")

        srv = RawServer(handler)
        try:
            status, attempts = self.post(srv.url + "/")
        finally:
            srv.close()
        self.assertEqual((status, attempts, self.calls), (500, 1, 1))

    def test_connection_refused_is_retried(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()  # nothing listens here now
        c = self.k.client()
        try:
            with self.assertRaises(Exception):
                c.send("POST", "http://127.0.0.1:%d/" % port, body=BODY, retry=RETRY)
            self.assertEqual(c.last_attempts, 3)
        finally:
            c.free()

    def test_read_timeout_after_send_is_not_retried(self):
        def handler(conn):
            self.count()
            time.sleep(4)  # request received, never answered

        srv = RawServer(handler)
        c = self.k.client()
        try:
            with self.assertRaises(Exception):
                c.send("POST", srv.url + "/", body=BODY, timeout_ms=1000, retry=RETRY)
            attempts = c.last_attempts
        finally:
            c.free()
            srv.close()
        self.assertEqual((attempts, self.calls), (1, 1))

    def test_stream_started_then_dropped_is_not_retried(self):
        def handler(conn):
            self.count()
            conn.sendall(HEAD)
            conn.sendall(_chunk(b"data: 1\n\n"))
            time.sleep(0.2)  # then the socket closes without the final chunk

        srv = RawServer(handler)
        c = self.k.client()
        try:
            r = c.send("POST", srv.url + "/", body=BODY, retry=RETRY)
            try:
                r.read_all()
            except Exception:
                pass
            r.free()
            attempts = c.last_attempts
        finally:
            c.free()
            srv.close()
        self.assertEqual((attempts, self.calls), (1, 1))


if __name__ == "__main__":
    unittest.main()
