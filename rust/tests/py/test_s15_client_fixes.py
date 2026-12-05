# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-sonnet-5-5
"""Regression tests for the Opus review findings in the upstream client: idle (not total) timeout, bounded
buffering, cancel on free, complete head before send returns, no pool-miss delay. Uses its own tiny raw-socket
server so it can misbehave on purpose (the shared mock is part of the kit and stays untouched)."""
import socket
import threading
import time
import unittest

import kktest


class RawServer:
    """Accepts connections; `handler(conn)` runs in its own thread for each one."""

    def __init__(self, handler):
        self.handler = handler
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.url = "http://127.0.0.1:%d" % self.sock.getsockname()[1]
        self.threads = []
        self.stop = False
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def _loop(self):
        while not self.stop:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            t = threading.Thread(target=self._run, args=(conn,), daemon=True)
            t.start()

    def _run(self, conn):
        try:
            buf = b""
            while b"\r\n\r\n" not in buf:
                d = conn.recv(4096)
                if not d:
                    return
                buf += d
            self.handler(conn)
        except OSError:
            pass
        finally:
            conn.close()

    def close(self):
        self.stop = True
        self.sock.close()


def _chunk(data: bytes) -> bytes:
    return b"%x\r\n" % len(data) + data + b"\r\n"


HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n"


class ClientFixes(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))

    def test_idle_timeout_does_not_cut_a_live_stream(self):
        def handler(conn):
            conn.sendall(HEAD)
            for i in range(5):  # 5 x 0.5 s = 2.5 s in total, never idle for more than 0.5 s
                conn.sendall(_chunk(b"data: %d\n\n" % i))
                time.sleep(0.5)
            conn.sendall(b"0\r\n\r\n")

        srv = RawServer(handler)
        c = self.k.client()
        try:
            r = c.send("GET", srv.url + "/", timeout_ms=1000)  # idle limit 1 s < stream length 2.5 s
            body = r.read_all()
            r.free()
        finally:
            c.free()
            srv.close()
        self.assertEqual(body.count(b"data:"), 5)

    def test_idle_timeout_fires_when_server_goes_quiet(self):
        def handler(conn):
            conn.sendall(HEAD)
            conn.sendall(_chunk(b"data: 0\n\n"))
            time.sleep(5)

        srv = RawServer(handler)
        c = self.k.client()
        start = time.time()
        try:
            r = c.send("GET", srv.url + "/", timeout_ms=1000)
            with self.assertRaises(Exception):
                r.read_all()
            r.free()
        finally:
            c.free()
            srv.close()
        self.assertLess(time.time() - start, 4.5)

    def test_free_cancels_transfer_and_buffering_is_bounded(self):
        sent = {"n": 0, "closed": False}

        def handler(conn):
            conn.sendall(HEAD)
            piece = _chunk(b"x" * 16384)
            conn.settimeout(10)
            try:
                while True:
                    conn.sendall(piece)
                    sent["n"] += len(piece)
            except OSError:
                sent["closed"] = True

        srv = RawServer(handler)
        c = self.k.client()
        try:
            r = c.send("GET", srv.url + "/", timeout_ms=30000)
            r.read(1024)
            time.sleep(1.0)  # the reader stalls; the server must be held back
            stalled = sent["n"]
            self.assertLess(stalled, 48 * 1024 * 1024)
            time.sleep(0.5)
            self.assertLess(sent["n"] - stalled, 1024 * 1024)  # and stays held back
            r.free()  # must abort the transfer, so the server sees a closed socket
            for _ in range(50):
                if sent["closed"]:
                    break
                time.sleep(0.1)
        finally:
            c.free()
            srv.close()
        self.assertTrue(sent["closed"], "transfer was not cancelled by free")

    def test_send_returns_after_all_headers(self):
        def handler(conn):
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nX-First: 1\r\n")
            time.sleep(0.5)
            conn.sendall(b"X-Late: 2\r\n\r\nok")

        srv = RawServer(handler)
        c = self.k.client()
        try:
            r = c.send("GET", srv.url + "/")
            names = [n.lower() for n, _ in r.headers()]
            r.read_all()
            r.free()
        finally:
            c.free()
            srv.close()
        self.assertIn("x-first", names)
        self.assertIn("x-late", names)

    def test_pool_miss_opens_connection_at_once(self):
        def handler(conn):
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")

        srv = RawServer(handler)
        c = self.k.client(max_idle=4)
        try:
            best = 9.0
            for _ in range(3):
                c2 = self.k.client(max_idle=4)  # fresh pool: always a miss
                t = time.time()
                r = c2.send("GET", srv.url + "/")
                r.read_all()
                r.free()
                best = min(best, time.time() - t)
                c2.free()
        finally:
            c.free()
            srv.close()
        self.assertLess(best, 0.09)  # the old code slept 20 x 5 ms first


if __name__ == "__main__":
    unittest.main()
