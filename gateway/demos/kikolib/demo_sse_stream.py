# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Server-Sent Events: the server streams three events, the client reads them line by line."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import http, server, sse

app = server.App()


@app.route("GET", "/events")
def events(req):
    return server.StreamResponse(sse.encode("tick", {"n": n}) for n in range(3))


with server.Server(app, "127.0.0.1", 0) as srv:
    with http.client().request("GET", srv.url + "/events", stream=True, timeout=5) as resp:
        for ev in sse.iter_events(resp.iter_lines()):
            print(ev.event, ev.data)
