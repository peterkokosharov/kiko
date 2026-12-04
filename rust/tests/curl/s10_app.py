# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
import sys, json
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
        if req.path == "/flaky":
            r = cli.send('GET', mock + '/mock/flaky/x/2', headers=[('Authorization', f'Bearer {key}')],
                         retry={'attempts':5,'base_delay_ms':50,'max_delay_ms':200,'budget_ms':5000,'jitter':False,'ping_interval_ms':100})
            body = r.read_all()
            status = r.status
            r.free()
            req.respond(status, body, [('Content-Type', 'application/json')])
        else:
            req.respond(404, b"not found")
    except Exception as e:
        try: req.respond(500, str(e).encode())
        except Exception: pass
    finally:
        req.free()
