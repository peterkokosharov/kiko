# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Tiny S03 test app: /health returns JSON, any POST echoes body."""

import sys
from kikokernel import load

k = load()
srv = k.server("127.0.0.1", 0)
print(f"listening on 127.0.0.1:{srv.port}", flush=True)

while True:
    req = srv.accept(timeout_ms=1000)
    if req is None:
        continue
    try:
        if req.method == "GET" and req.path == "/health":
            req.respond_json(200, {"status": "ok"})
        elif req.method == "POST":
            req.respond(200, req.body, [("Content-Type", "application/octet-stream")])
        else:
            req.respond(404, b'{"type":"error","error":{"type":"not_found","message":"not found"}}',
                        [("Content-Type", "application/json")])
    finally:
        req.free()
