# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Acceptance test for step S04 (limits/keep-alive/stats)."""

import http.client
import threading
import time
import unittest

import kktest


class Limits(unittest.TestCase):
    def setUp(self) -> None:
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))

    def test_keepalive_counts_one_connection(self) -> None:
        srv = self.k.server("127.0.0.1", 0)
        port = srv.port
        results = {}

        def worker():
            # handle two requests on same connection
            for i in range(2):
                req = srv.accept(timeout_ms=3000)
                assert req is not None
                if i == 0:
                    results['active_during'] = srv.stats()['active_connections']
                req.respond_json(200, {"i": i})
                req.free()

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        conn.request("GET", "/a")
        r1 = conn.getresponse()
        b1 = r1.read()
        self.assertEqual(r1.status, 200)
        conn.request("GET", "/b")
        r2 = conn.getresponse()
        b2 = r2.read()
        self.assertEqual(r2.status, 200)
        conn.close()
        t.join(timeout=3)
        srv.stop(0); srv.free()
        # same keep-alive connection => active_connections was 1 during handling
        self.assertEqual(results.get('active_during'), 1)

    def test_max_connections_503_and_rejected_stat(self) -> None:
        srv = self.k.server("127.0.0.1", 0, max_connections=64)
        port = srv.port
        sockets = []
        import socket
        # open 64 idle connections that will parse? easier: open accepted connections by sending requests and not responding
        # We'll hold connections by making server accept and not respond.
        held = []
        lock = threading.Lock()

        def worker():
            while True:
                req = srv.accept(timeout_ms=200)
                if req is None:
                    # stop?
                    if stop.is_set():
                        break
                    continue
                with lock:
                    held.append(req)
                # don't respond, don't free -> keep active
        stop = threading.Event()
        t = threading.Thread(target=worker, daemon=True)
        t.start()

        # create 64 connections and send requests to occupy them
        for i in range(64):
            s = socket.create_connection(("127.0.0.1", port), timeout=2)
            s.sendall(f"GET /hold/{i} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            sockets.append(s)
        # wait until server saw them
        for _ in range(100):
            if srv.stats()['active_requests'] >= 64:
                break
            time.sleep(0.05)
        self.assertGreaterEqual(srv.stats()['active_requests'], 64)

        # 65th should get 503
        s65 = socket.create_connection(("127.0.0.1", port), timeout=2)
        s65.sendall(b"GET /extra HTTP/1.1\r\nHost: x\r\n\r\n")
        data = b""
        s65.settimeout(2)
        try:
            while b"\r\n\r\n" not in data:
                chunk = s65.recv(4096)
                if not chunk: break
                data += chunk
            # read body
            # content-length
            import re
            m = re.search(br"Content-Length: (\d+)", data, re.I)
            if m:
                need = int(m.group(1))
                body = data.split(b"\r\n\r\n",1)[1]
                while len(body) < need:
                    chunk = s65.recv(4096)
                    if not chunk: break
                    body += chunk
                data = data.split(b"\r\n\r\n",1)[0] + b"\r\n\r\n" + body
        except Exception:
            pass
        s65.close()
        self.assertIn(b"503", data.split(b"\r\n")[0])

        # cleanup: respond to held requests
        stop.set()
        with lock:
            for req in held:
                try:
                    req.respond_json(200, {"ok": True})
                    req.free()
                except Exception:
                    pass
        for s in sockets:
            try: s.close()
            except Exception: pass
        t.join(timeout=2)
        # rejected should count at least 1
        self.assertGreaterEqual(srv.stats()['rejected'], 1)
        srv.stop(0); srv.free()


if __name__ == "__main__":
    unittest.main()
