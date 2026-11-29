# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""WebSocket echo server (kikolib.websocket). kikolib has no WebSocket client, so a raw socket plays one."""
import base64, os, socket, sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # kikolib/
from kikolib import server, websocket

app = server.App()


@websocket.route(app, "/ws")
def echo(ws, req):
    while (msg := ws.recv()) is not None:
        ws.send(msg)


with server.Server(app, "127.0.0.1", 0) as srv, socket.create_connection((srv.host, srv.port), timeout=5) as s:
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(f"GET /ws HTTP/1.1\r\nHost: {srv.host}:{srv.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
              f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
    print(s.recv(1024).split(b"\r\n")[0].decode())                 # HTTP/1.1 101 Switching Protocols
    s.sendall(bytes([0x81, 0x80 | 5]) + b"\0\0\0\0" + b"hello")     # one masked text frame (all-zero mask)
    print("echo:", s.recv(1024)[2:].decode())                       # server frames: 2-byte header, no mask
