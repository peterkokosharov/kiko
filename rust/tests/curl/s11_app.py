# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
from kikokernel import load
k = load(); srv = k.server('127.0.0.1', 0)
print(f'listening on 127.0.0.1:{srv.port}', flush=True)
while True:
    req = srv.accept(timeout_ms=1000)
    if req is None: continue
    try:
        if req.method == 'POST' and req.path == '/count':
            n = k.tokens_estimate_messages(req.body)
            req.respond_json(200, {'tokens': n})
        else:
            req.respond(404, b'not found')
    except Exception as e:
        try: req.respond(400, str(e).encode())
        except Exception: pass
    finally:
        req.free()
