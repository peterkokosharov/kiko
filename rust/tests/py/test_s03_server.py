# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Acceptance test for step S03 (HTTP server basic)."""

import json
import threading
import unittest
import urllib.request

import kktest


class Server(unittest.TestCase):
    def setUp(self) -> None:
        from kikokernel import load

        self.k = load(str(kktest.lib_path()))
        self.srv = self.k.server("127.0.0.1", 0)

    def tearDown(self) -> None:
        try:
            self.srv.stop(0)
        except Exception:
            pass
        try:
            self.srv.free()
        except Exception:
            pass

    def test_port_nonzero(self) -> None:
        self.assertGreater(self.srv.port, 0)

    def test_health_and_unanswered_500(self) -> None:
        port = self.srv.port

        def worker():
            # first request: health
            req = self.srv.accept(timeout_ms=2000)
            assert req is not None
            if req.path == "/health":
                req.respond_json(200, {"status": "ok"})
                req.free()
            else:
                req.free()
            # second: leave unanswered -> auto 500 on free
            req2 = self.srv.accept(timeout_ms=2000)
            assert req2 is not None
            req2.free()

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            body = r.read()
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(body), {"status": "ok"})

        # unanswered request gets 500
        req = urllib.request.Request(f"http://127.0.0.1:{port}/nope", method="GET")
        try:
            urllib.request.urlopen(req, timeout=2)
            self.fail("expected 500")
        except urllib.error.HTTPError as e:
            body = e.read()
            self.assertEqual(e.code, 500)
            obj = json.loads(body)
            self.assertEqual(obj["type"], "error")
            self.assertEqual(obj["error"]["type"], "api_error")
            self.assertEqual(obj["error"]["message"], "internal server error")
        t.join(timeout=2)

    def test_post_body_binary_100k(self) -> None:
        port = self.srv.port
        payload = bytes(range(256)) * 400  # 102400 bytes

        def worker():
            req = self.srv.accept(timeout_ms=3000)
            assert req is not None
            # echo body back
            req.respond(200, req.body, [("Content-Type", "application/octet-stream")])
            req.free()

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        r = urllib.request.Request(f"http://127.0.0.1:{port}/echo", data=payload, method="POST")
        r.add_header("Content-Type", "application/octet-stream")
        with urllib.request.urlopen(r, timeout=5) as resp:
            got = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertEqual(got, payload)
        t.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
