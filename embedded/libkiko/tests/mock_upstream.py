#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Minimal mock upstream for libkiko tests (OpenAI/Gemini-ish).

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    scenario = "openai_chat"
    requests = []

    def log_message(self, fmt, *args):
        pass

    def _read_body(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        return self.rfile.read(n) if n > 0 else b""

    def _send(self, status, body, headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        body = body if isinstance(body, (bytes, bytearray)) else body.encode("utf-8")
        self.send_response(status)
        hdrs = {"Content-Type": "application/json", "Content-Length": str(len(body))}
        if headers:
            hdrs.update(headers)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_sse(self, chunks, delay=0.0, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        for c in chunks:
            data = c if isinstance(c, (bytes, bytearray)) else c.encode("utf-8")
            self.wfile.write(data)
            self.wfile.flush()
            if delay:
                time.sleep(delay)

    def do_GET(self):
        body = self._read_body()
        Handler.requests.append({"method": "GET", "path": self.path, "headers": dict(self.headers), "body": body})
        if self.path == "/health":
            return self._send(200, {"ok": True})
        if self.path == "/v1/models":
            return self._send(200, {"object": "list", "data": [{"id": "mock-small", "object": "model"}]})
        if self.scenario == "slow":
            time.sleep(2)
            return self._send(200, {"ok": True})
        return self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        body = self._read_body()
        Handler.requests.append({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": body})
        if self.scenario == "429_then_ok":
            # first request 429, then ok
            if len([r for r in Handler.requests if r["path"] == self.path]) == 1:
                return self._send(429, {"error": {"message": "rate limited"}}, {"Retry-After": "0"})
        if self.scenario == "500_then_ok":
            if len([r for r in Handler.requests if r["path"] == self.path]) == 1:
                return self._send(500, {"error": {"message": "boom"}})

        if self.path == "/v1/chat/completions":
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except Exception:
                payload = {}
            if payload.get("stream"):
                chunks = [
                    'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}\n\n',
                    'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"Hello"},"finish_reason":null}]}\n\n',
                    'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n',
                    'data: [DONE]\n\n',
                ]
                delay = 0.2 if self.scenario == "slow_stream" else 0.0
                return self._send_sse(chunks, delay=delay)
            return self._send(200, {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "model": payload.get("model", "mock-small"),
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "Hello!"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            })

        if self.path == "/v1/models/gemini:generateContent":
            return self._send(200, {"candidates": [{"content": {"parts": [{"text": "Hello from Gemini"}]}}]})

        return self._send(404, {"error": {"message": "not found"}})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--scenario", default="openai_chat")
    args = ap.parse_args()
    Handler.scenario = args.scenario
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    port = srv.server_address[1]
    print(f"listening on {args.host}:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
