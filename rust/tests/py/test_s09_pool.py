# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
import json, unittest, socket, time, urllib.request
import kktest

KEY=kktest.KEY

class Pool(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))
        self.mock = kktest.Mock()
        self.mock.__enter__()
        self.base = self.mock.url

    def tearDown(self):
        self.mock.__exit__(None,None,None)

    def stats(self, client=None):
        if client is None:
            req = urllib.request.Request(self.base + '/mock/stats', headers={'Authorization': f'Bearer {KEY}'})
            return json.loads(urllib.request.urlopen(req, timeout=2).read())
        r = client.send('GET', self.base + '/mock/stats', headers=[('Authorization', f'Bearer {KEY}')])
        b = r.read_all(); r.free()
        return json.loads(b)

    def test_reuse_10_requests_one_connection(self):
        c = self.k.client()
        for _ in range(10):
            r = c.send('GET', self.base + '/v1/models', headers=[('Authorization', f'Bearer {KEY}')])
            r.read_all(); r.free()
        st = self.stats(c)
        # 10 requests + 1 stats request should reuse one connection
        self.assertEqual(st['connections'], 1)
        self.assertEqual(st['requests'], 11)
        c.free()

    def test_max_idle_zero_makes_connections(self):
        c = self.k.client(max_idle=0)
        for _ in range(10):
            r = c.send('GET', self.base + '/v1/models', headers=[('Authorization', f'Bearer {KEY}')])
            r.read_all(); r.free()
        st = self.stats()
        # at least 10 connections (plus maybe stats)
        self.assertGreaterEqual(st['connections'], 10)
        c.free()

    def test_timeout(self):
        c = self.k.client(connect_timeout_ms=200)
        start=time.time()
        with self.assertRaises(Exception):
            r = c.send('GET', self.base + '/mock/slow/3000', headers=[('Authorization', f'Bearer {KEY}')], timeout_ms=1000)
            r.read_all(); r.free()
        self.assertLess(time.time()-start, 3.0)
        c.free()

if __name__ == '__main__':
    unittest.main()
