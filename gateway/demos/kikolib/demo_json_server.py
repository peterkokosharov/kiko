# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Minimal JSON HTTP server: two routes, serve() until Ctrl+C. PORT=0 picks a free port."""
import os, sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import server

app = server.App()


@app.route("GET", "/hello/{name}")
def hello(req):
    return server.JsonResponse({"hello": req.params["name"]})


@app.route("POST", "/echo")
def echo(req):
    return server.JsonResponse({"you_sent": req.json()})


server.serve(app, "127.0.0.1", int(os.environ.get("PORT", "8080")), ready=lambda s: print(s.url, flush=True))
