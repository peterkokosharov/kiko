# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
from kikokernel import load
k = load(); srv = k.server("127.0.0.1", 0)
print(f"listening on 127.0.0.1:{srv.port}", flush=True)
while True:
    req = srv.accept(timeout_ms=1000)
    if req is None:
        continue
    try:
        ws = req.websocket()
        while True:
            msg = ws.recv(timeout_ms=1000)
            if msg is None:
                break
            if msg == ("timeout", None):
                continue
            kind, data = msg
            if kind == 1:
                ws.send_text(data.decode('utf-8', errors='replace'))
            else:
                ws.send_bytes(data)
        ws.free()
    except Exception:
        try: req.free()
        except Exception: pass
