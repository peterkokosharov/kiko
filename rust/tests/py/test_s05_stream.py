# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Acceptance test for step S05 (streaming + stop)."""

import socket
import threading
import time
import unittest

import kktest


class Stream(unittest.TestCase):
    def setUp(self) -> None:
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))

    def test_client_gone_raises(self) -> None:
        from kikokernel import ClientGone
        srv = self.k.server("127.0.0.1", 0)
        port = srv.port
        err = {}

        def worker():
            req = srv.accept(timeout_ms=3000)
            assert req is not None
            req.stream_begin(200, [("Content-Type", "text/event-stream")])
            # wait for client to disconnect
            time.sleep(0.2)
            try:
                for _ in range(50):
                    req.stream_write(b"data: hi\n\n")
                    time.sleep(0.05)
            except Exception as e:
                err['e'] = e
            finally:
                try: req.free()
                except Exception: pass

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        s = socket.create_connection(("127.0.0.1", port), timeout=2)
        s.sendall(b"GET /s HTTP/1.1\r\nHost: x\r\n\r\n")
        time.sleep(0.1)
        s.close()
        t.join(timeout=3)
        srv.stop(0); srv.free()
        self.assertIn('e', err)
        self.assertTrue(isinstance(err['e'], ClientGone) or 'gone' in str(err['e']).lower())

    def test_stop_drain_waits(self) -> None:
        srv = self.k.server("127.0.0.1", 0)
        port = srv.port
        done = {}

        def worker():
            req = srv.accept(timeout_ms=3000)
            assert req is not None
            req.stream_begin(200, [("Content-Type", "text/event-stream")])
            for i in range(5):
                req.stream_write(f"data: {i}\n\n".encode())
                time.sleep(0.2)
            req.stream_end()
            req.free()
            done['ok'] = True

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        s = socket.create_connection(("127.0.0.1", port), timeout=2)
        s.sendall(b"GET /s HTTP/1.1\r\nHost: x\r\n\r\n")
        time.sleep(0.1)
        # stop with enough drain should wait for handler to finish
        start = time.time()
        srv.stop(3000)
        elapsed = time.time() - start
        s.close()
        t.join(timeout=2)
        self.assertTrue(done.get('ok'))
        self.assertGreaterEqual(elapsed, 0.5)
        srv.free()


if __name__ == "__main__":
    unittest.main()
