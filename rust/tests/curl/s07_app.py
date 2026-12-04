# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""S07 app: forwards GET /models to mock using kernel client."""

import sys
from kikokernel import load

mock = sys.argv[1]
key = sys.argv[2]
k = load()
srv = k.server("127.0.0.1", 0)
cli = k.client()
print(f"listening on 127.0.0.1:{srv.port}", flush=True)

while True:
    req = srv.accept(timeout_ms=1000)
    if req is None:
        continue
    try:
        if req.path == "/models":
            r = cli.send('GET', mock + '/v1/models', headers=[('Authorization', f'Bearer {key}')])
            body = r.read_all()
            req.respond(200, body, [('Content-Type', 'application/json')])
            r.free()
        else:
            req.respond(404, b'not found')
    except Exception as e:
        try:
            req.respond(500, str(e).encode())
        except Exception:
            pass
    finally:
        req.free()
