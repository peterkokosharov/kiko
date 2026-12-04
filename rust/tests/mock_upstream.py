#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Mock OpenAI-style upstream for the kernel's tests (Python standard library only). PART OF THE KIT: coders
must not change it (docs/RULES.md rule 14).

Start: ``python3 tests/mock_upstream.py [--port 0]``; the first stdout line is ``mock listening on 127.0.0.1:<port>``.
Keep-alive HTTP/1.1; streams use chunked transfer encoding like real providers.

Routes (the only accepted key is ``Bearer test-key-canary-0001``; a wrong or missing key -> 401):
  GET  /health                   200 {"status":"ok"}  (no key needed)
  GET  /v1/models                200 fixed model list
  POST /v1/chat/completions      JSON answer; body with "stream": true -> SSE: 3 chunks + "data: [DONE]"
  GET  /mock/status/<code>       answers <code>; ?retry_after=<value> adds a Retry-After header
  GET  /mock/flaky/<id>/<n>      the first <n> calls for <id> get 503, then 200 {"ok":true,"calls":k}
  GET  /mock/slow/<ms>           sends the head, waits <ms>, then the body (read-timeout tests)
  GET  /mock/drop                streams 2 SSE events, then closes the socket without the final chunk
  GET  /mock/big/<bytes>         <bytes> of 'x' (size-limit tests)
  GET  /mock/longline/<bytes>    one SSE data line of <bytes> chars (line-limit tests)
  POST /mock/echo                {"method","path","headers":{name: value, authorization: "present"},"body_len"}
  GET  /mock/stats               {"connections": TCP connections accepted, "requests": requests served}
  POST /mock/reset               zero the counters and the flaky state (no key needed)
Values of the Authorization header are never printed or echoed.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

KEY = "test-key-canary-0001"
MODELS = {"object": "list", "data": [{"id": "mock-small", "object": "model", "owned_by": "mock"},
                                     {"id": "mock-large", "object": "model", "owned_by": "mock"}]}
CHUNK_TEXTS = ("Hel", "lo", "!")

_lock = threading.Lock()
_state = {"connections": 0, "requests": 0, "flaky": {}}


def _chunk(text: str, i: int) -> dict:
    return {"id": "chatcmpl-mock", "object": "chat.completion.chunk", "model": "mock-small",
            "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None if i < 2 else "stop"}]}


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self):  # count TCP connections, so tests can see keep-alive reuse
        conn = super().get_request()
        with _lock:
            _state["connections"] += 1
        return conn


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mock-upstream/1"

    def log_message(self, fmt: str, *args: object) -> None:  # quiet: tests read stdout for the ready line only
        return

    # -- helpers --------------------------------------------------------------------------------------------
    def _send(self, status: int, obj: object, extra: dict[str, str] | None = None) -> None:
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _chunked(self, data: bytes) -> None:
        self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
        self.wfile.flush()

    def _begin_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n > 0 else b""

    def _authorized(self) -> bool:
        if self.headers.get("Authorization") == f"Bearer {KEY}":
            return True
        self._send(401, {"error": {"type": "authentication_error", "message": "bad or missing key"}})
        return False

    def _count(self) -> None:
        with _lock:
            _state["requests"] += 1

    # -- routes ---------------------------------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        self._count()
        url = urlsplit(self.path)
        parts = [p for p in url.path.split("/") if p]
        if url.path == "/health":
            return self._send(200, {"status": "ok"})
        if not self._authorized():
            return None
        if url.path == "/v1/models":
            return self._send(200, MODELS)
        if url.path == "/mock/stats":
            with _lock:
                return self._send(200, {"connections": _state["connections"], "requests": _state["requests"]})
        if parts[:2] == ["mock", "status"] and len(parts) == 3:
            ra = parse_qs(url.query).get("retry_after")
            return self._send(int(parts[2]), {"status": int(parts[2])}, {"Retry-After": ra[0]} if ra else None)
        if parts[:2] == ["mock", "flaky"] and len(parts) == 4:
            return self._flaky(parts[2], int(parts[3]))
        if parts[:2] == ["mock", "slow"] and len(parts) == 3:
            return self._slow(int(parts[2]))
        if url.path == "/mock/drop":
            return self._drop()
        if parts[:2] == ["mock", "big"] and len(parts) == 3:
            body = b"x" * int(parts[2])
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None
        if parts[:2] == ["mock", "longline"] and len(parts) == 3:
            self._begin_sse()
            self._chunked(b"data: " + b"y" * int(parts[2]) + b"\n\n")
            return self._chunked(b"")
        return self._send(404, {"error": {"type": "not_found", "message": "no such mock route"}})

    def do_POST(self) -> None:  # noqa: N802
        self._count()
        body = self._body()
        path = urlsplit(self.path).path
        if path == "/mock/reset":
            with _lock:
                _state.update(connections=0, requests=0, flaky={})
            return self._send(200, {"reset": True})
        if not self._authorized():
            return None
        if path == "/mock/echo":
            headers = {k.lower(): ("present" if k.lower() == "authorization" else v) for k, v in self.headers.items()}
            return self._send(200, {"method": "POST", "path": self.path, "headers": headers, "body_len": len(body)})
        if path == "/v1/chat/completions":
            return self._chat(body)
        return self._send(404, {"error": {"type": "not_found", "message": "no such mock route"}})

    def _chat(self, body: bytes) -> None:
        try:
            req = json.loads(body or b"{}")
        except ValueError:
            return self._send(400, {"error": {"type": "invalid_request_error", "message": "body is not JSON"}})
        if not req.get("stream"):
            return self._send(200, {"id": "chatcmpl-mock", "object": "chat.completion", "model": "mock-small",
                                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "Hello!"},
                                                 "finish_reason": "stop"}],
                                    "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}})
        self._begin_sse()
        for i, text in enumerate(CHUNK_TEXTS):
            self._chunked(b"data: " + json.dumps(_chunk(text, i), separators=(",", ":")).encode() + b"\n\n")
        self._chunked(b"data: [DONE]\n\n")
        return self._chunked(b"")

    def _flaky(self, key: str, fails: int) -> None:
        with _lock:
            calls = _state["flaky"].get(key, 0) + 1
            _state["flaky"][key] = calls
        if calls <= fails:
            return self._send(503, {"error": {"type": "overloaded", "message": f"flaky call {calls}"}})
        return self._send(200, {"ok": True, "calls": calls})

    def _slow(self, ms: int) -> None:
        body = b'{"slow":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.flush()
        time.sleep(ms / 1000)
        self.wfile.write(body)

    def _drop(self) -> None:
        self._begin_sse()
        for i in range(2):
            self._chunked(b"data: " + json.dumps(_chunk(CHUNK_TEXTS[i], i)).encode() + b"\n\n")
        self.close_connection = True
        self.connection.shutdown(2)  # abrupt end: no terminating zero-size chunk


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=0)
    args = ap.parse_args()
    srv = _Server(("127.0.0.1", args.port), Handler)
    print(f"mock listening on 127.0.0.1:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
