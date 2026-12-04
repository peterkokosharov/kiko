# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
import json, unittest, socket
import kktest

KEY = kktest.KEY

class Client(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))
        self.mock = kktest.Mock()
        self.mock.__enter__()
        self.base = self.mock.url

    def tearDown(self):
        self.mock.__exit__(None,None,None)

    def test_get_models_byte_equal(self):
        c = self.k.client()
        r = c.send('GET', self.base + '/v1/models', headers=[('Authorization', f'Bearer {KEY}')])
        body = r.read_all()
        self.assertEqual(r.status, 200)
        # compare to direct mock GET
        direct = kktest.Mock() # not used; fetch directly
        import urllib.request
        req = urllib.request.Request(self.base + '/v1/models', headers={'Authorization': f'Bearer {KEY}'})
        expected = urllib.request.urlopen(req, timeout=2).read()
        self.assertEqual(body, expected)
        r.free(); c.free()

    def test_401_is_response_not_error(self):
        c = self.k.client()
        r = c.send('GET', self.base + '/v1/models')
        body = r.read_all()
        self.assertEqual(r.status, 401)
        self.assertTrue(len(body) > 0)
        r.free(); c.free()

    def test_post_echo(self):
        c = self.k.client()
        payload = b'{"hello":"world"}'
        r = c.send('POST', self.base + '/mock/echo?secret=1', headers=[('Authorization', f'Bearer {KEY}'), ('Content-Type','application/json')], body=payload)
        body = r.read_all()
        self.assertEqual(r.status, 200)
        obj = json.loads(body)
        self.assertEqual(obj['method'], 'POST')
        self.assertEqual(obj['headers'].get('authorization'), 'present')
        self.assertEqual(obj['body_len'], len(payload))
        r.free(); c.free()

    def test_connect_refused_no_key_no_query(self):
        # find closed port
        s = socket.socket(); s.bind(('127.0.0.1',0)); port=s.getsockname()[1]; s.close()
        c = self.k.client(connect_timeout_ms=500)
        url = f'http://127.0.0.1:{port}/x?token={KEY}'
        with self.assertRaises(Exception) as ctx:
            c.send('GET', url, headers=[('Authorization', f'Bearer {KEY}')], timeout_ms=1000)
        msg = str(ctx.exception)
        self.assertNotIn(KEY, msg)
        self.assertNotIn('token=', msg)
        c.free()

if __name__ == '__main__':
    unittest.main()
