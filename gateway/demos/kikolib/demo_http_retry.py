# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""HTTP client with retry: a local server answers 503 twice, the client retries and gets 200."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # the folder holding kikolib/
from kikolib import http, retry, server

app, calls = server.App(), []


@app.route("GET", "/flaky")
def flaky(req):
    calls.append(req.path)
    ok = len(calls) > 2
    return server.JsonResponse({"ok": ok}, status=200 if ok else 503, headers={"Retry-After": "0"})


with server.Server(app, "127.0.0.1", 0) as srv:
    policy = retry.RetryPolicy(attempts=5, base_delay=0.1, budget=10)
    resp, attempts = retry.send_with_retry(lambda: http.client().request("GET", srv.url + "/flaky", timeout=5), policy)
    print(resp.status, resp.json(), "after", attempts, "attempts")
