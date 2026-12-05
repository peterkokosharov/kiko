# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4, claude-sonnet-5-5
import json, unittest, time, urllib.request
import kktest

KEY = kktest.KEY

class Retry(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))
        self.mock = kktest.Mock()
        self.mock.__enter__()
        self.base = self.mock.url

    def tearDown(self):
        self.mock.__exit__(None,None,None)

    def stats(self):
        req = urllib.request.Request(self.base + '/mock/stats', headers={'Authorization': f'Bearer {KEY}'})
        return json.loads(urllib.request.urlopen(req, timeout=2).read())

    def test_flaky_then_success(self):
        c = self.k.client()
        r = c.send('GET', self.base + '/mock/flaky/x/2', headers=[('Authorization', f'Bearer {KEY}')],
                   retry={'attempts':5,'base_delay_ms':50,'max_delay_ms':200,'budget_ms':5000,'jitter':False,'ping_interval_ms':10})
        body = r.read_all(); status=r.status; r.free(); c.free()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['ok'], True)
        self.assertEqual(c.last_attempts, 3)

    def test_retry_after_exceeds_budget_returns_now(self):
        c = self.k.client()
        start=time.time()
        r = c.send('GET', self.base + '/mock/status/429?retry_after=60', headers=[('Authorization', f'Bearer {KEY}')],
                   retry={'attempts':3,'base_delay_ms':50,'max_delay_ms':200,'budget_ms':2000,'jitter':False,'ping_interval_ms':10})
        status = r.status
        r.read_all(); r.free(); c.free()
        self.assertEqual(status, 429)
        self.assertLess(time.time()-start, 2.0)
        self.assertEqual(c.last_attempts, 1)

    def test_retry_after_huge_value_is_clamped_to_budget(self):
        # Retry-After: 1e300 must not overflow the delay arithmetic or sleep forever
        c = self.k.client()
        start = time.time()
        r = c.send('GET', self.base + '/mock/status/429?retry_after=1e300', headers=[('Authorization', f'Bearer {KEY}')],
                   retry={'attempts':3,'base_delay_ms':50,'max_delay_ms':200,'budget_ms':2000,'jitter':False,'ping_interval_ms':10})
        status = r.status
        r.read_all(); r.free(); c.free()
        self.assertEqual(status, 429)
        self.assertLess(time.time()-start, 2.5)
        self.assertEqual(c.last_attempts, 1)

if __name__ == '__main__':
    unittest.main()
