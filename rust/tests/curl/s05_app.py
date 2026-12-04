# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""S05 test app: streaming endpoint."""

from kikokernel import load

k = load()
srv = k.server("127.0.0.1", 0)
print(f"listening on 127.0.0.1:{srv.port}", flush=True)

while True:
    req = srv.accept(timeout_ms=1000)
    if req is None:
        continue
    try:
        if req.path == "/stream":
            req.stream_begin(200, [("Content-Type", "text/event-stream")])
            req.stream_ping()
            for i in range(1, 4):
                req.stream_write(f"data: {i}\n\n".encode())
            req.stream_end()
        elif req.path == "/health":
            req.respond_json(200, {"status": "ok"})
        else:
            req.respond(404, b"not found")
    except Exception:
        try:
            req.free()
        except Exception:
            pass
