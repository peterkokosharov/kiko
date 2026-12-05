# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-sonnet-5-5
"""Gateway checks: the module imports (a syntax slip once broke it unnoticed) and a streaming request whose
upstream is unreachable ends with exactly one well-formed SSE error event."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.request

import kktest


class Gateway(unittest.TestCase):
    def test_module_imports(self):
        import kikokernel.gateway  # noqa: F401

    def test_stream_error_is_one_json_sse_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "kernel.toml")
            with open(cfg, "w", encoding="utf-8") as f:
                f.write('[server]\nhost = "127.0.0.1"\nport = 0\ndrain_seconds = 1\n'
                        '[upstream]\nbase_url = "http://127.0.0.1:9/v1"\ntimeout_seconds = 3\n'
                        '[retry]\nattempts = 1\n')
            env = dict(os.environ, KIKO_UPSTREAM_KEY="k", PYTHONPATH=str(kktest.ROOT / "python"),
                       KIKO_KERNEL_LIB=str(kktest.lib_path()), PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.Popen([sys.executable, "-u", "-m", "kikokernel.gateway", "--config", cfg],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
            try:
                line = p.stdout.readline()
                m = re.search(r"listening on (\S+)", line)
                self.assertIsNotNone(m, line)
                body = json.dumps({"model": "m", "stream": True, "messages": []}).encode()
                req = urllib.request.Request("http://" + m.group(1) + "/v1/chat/completions", data=body,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - loopback
                    text = r.read().decode()
            finally:
                p.terminate()
                p.wait(timeout=5)
        events = [e for e in text.split("\n\n") if e.strip()]
        self.assertEqual(len(events), 1, text)
        self.assertTrue(events[0].startswith("data: {"), text)
        self.assertNotIn("\n", events[0])
        self.assertIn("error", json.loads(events[0][len("data: "):]))


if __name__ == "__main__":
    unittest.main()
