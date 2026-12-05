# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4, claude-sonnet-5-5
from __future__ import annotations

import argparse, json, os, signal, socket, sys, threading, time
from pathlib import Path

try:
    import tomllib
except Exception:  # pragma: no cover
    tomllib = None

from . import load


def _log(level: str, msg: str) -> None:
    sys.stderr.write(f"{level} {msg}\n")
    sys.stderr.flush()


def _read_key(cfg: dict) -> str:
    cred_dir = os.environ.get("CREDENTIALS_DIRECTORY")
    if cred_dir:
        p = Path(cred_dir) / "upstream.key"
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    up = cfg.get("upstream", {})
    key_file = up.get("key_file")
    if key_file:
        p = Path(str(key_file))
        if p.exists():
            try:
                mode = p.stat().st_mode
                if mode & 0o077:
                    _log("warn", f"upstream key file is group/other readable: {p}")
            except Exception:
                pass
            return p.read_text(encoding="utf-8").strip()
    env = os.environ.get("KIKO_UPSTREAM_KEY")
    if env:
        return env.strip()
    raise RuntimeError("upstream key missing (CREDENTIALS_DIRECTORY/upstream.key, upstream.key_file, or KIKO_UPSTREAM_KEY)")


def _sd_notify(msg: str) -> None:
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.connect(addr)
        s.sendall(msg.encode("utf-8"))
    finally:
        s.close()


class Gateway:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        srv = cfg.get("server", {})
        up = cfg.get("upstream", {})
        retry = cfg.get("retry", {})
        logs = cfg.get("logs", {})
        self.host = str(srv.get("host", "127.0.0.1"))
        self.port = int(srv.get("port", 4000))
        self.max_connections = int(srv.get("max_connections", 64))
        self.drain_seconds = int(srv.get("drain_seconds", 30))
        self.workers = int(srv.get("workers", 16))
        self.base_url = str(up.get("base_url", "")).rstrip("/")
        self.timeout_ms = int(float(up.get("timeout_seconds", 60)) * 1000)
        self.retry = {
            "attempts": int(retry.get("attempts", 5)),
            "base_delay_ms": int(retry.get("base_delay_ms", 1000)),
            "max_delay_ms": int(retry.get("max_delay_ms", 20000)),
            "budget_ms": int(float(retry.get("budget_seconds", 90)) * 1000),
            "jitter": bool(retry.get("jitter", True)),
            "ping_interval_ms": int(retry.get("ping_interval_ms", 1000)),
        }
        self.key = _read_key(cfg)
        self.k = load()
        self.srv = self.k.server(self.host, self.port, max_connections=self.max_connections)
        self.cli = self.k.client(connect_timeout_ms=10000)
        self.stop_flag = threading.Event()
        self.level = str(logs.get("level", "info"))

    def _up_headers(self):
        return [("Authorization", f"Bearer {self.key}")]

    def _proxy_models(self, req):
        r = self.cli.send("GET", self.base_url + "/models", headers=self._up_headers(), timeout_ms=self.timeout_ms, retry=self.retry)
        body = r.read_all(); status = r.status; r.free()
        req.respond(status, body, [("Content-Type", "application/json")])

    def _chat(self, req):
        body = req.body
        try:
            obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            req.respond(400, b'{"error":{"message":"invalid json"}}', [("Content-Type", "application/json")])
            return
        stream = bool(obj.get("stream"))
        headers = self._up_headers() + [("Content-Type", "application/json")]
        if not stream:
            # the kernel retries a POST only when the upstream did not process it (429/502/503/504/529, connect failed)
            r = self.cli.send("POST", self.base_url + "/chat/completions", headers=headers, body=body, timeout_ms=self.timeout_ms, retry=self.retry)
            resp_body = r.read_all(); status = r.status; r.free()
            req.respond(status, resp_body, [("Content-Type", "application/json")])
            return
        # streaming
        req.stream_begin(200, [("Content-Type", "text/event-stream"), ("Cache-Control", "no-cache")])
        r = None
        try:
            r = self.cli.send("POST", self.base_url + "/chat/completions", headers=headers, body=body, timeout_ms=self.timeout_ms, retry=self.retry, ping_to=req)
            while True:
                chunk = r.read()
                if not chunk:
                    break
                # forward raw bytes (SSE from upstream) as-is
                req.stream_write(chunk)
            req.stream_end()
        except Exception as e:
            try:
                payload = json.dumps({"error": {"message": str(e)}})  # json.dumps escapes newlines: one SSE data line
                req.stream_write(("data: " + payload + chr(10) + chr(10)).encode("utf-8"))
                req.stream_end()
            except Exception:
                try: req.stream_end()
                except Exception: pass
        finally:
            if r is not None:
                r.free()  # also cancels the upstream transfer if it is still running

    def handle(self, req):
        try:
            if req.method == "GET" and req.path == "/health":
                req.respond_json(200, {"ok": True})
            elif req.method == "GET" and req.path == "/v1/models":
                self._proxy_models(req)
            elif req.method == "POST" and req.path == "/v1/chat/completions":
                self._chat(req)
            else:
                req.respond(404, b'{"error":{"message":"not found"}}', [("Content-Type", "application/json")])
        except Exception as e:
            _log("error", f"handler error: {e}")
            try:
                req.respond(502, json.dumps({"error": {"message": "upstream error"}}).encode("utf-8"), [("Content-Type", "application/json")])
            except Exception:
                pass
        finally:
            try:
                req.free()
            except Exception:
                pass

    def worker(self):
        while not self.stop_flag.is_set():
            req = self.srv.accept(timeout_ms=500)
            if req is None:
                continue
            self.handle(req)

    def serve(self):
        threads = []
        for _ in range(max(1, self.workers)):
            t = threading.Thread(target=self.worker, daemon=True)
            t.start(); threads.append(t)

        print(f"kiko-kernel gateway listening on {self.host}:{self.srv.port}", flush=True)
        _sd_notify("READY=1")

        stop = {"done": False}
        def _stop(*_a):
            if stop["done"]:
                return
            stop["done"] = True
            _log("info", "stopping")
            _sd_notify("STOPPING=1")
            self.stop_flag.set()
            try:
                self.srv.stop(int(self.drain_seconds * 1000))
            except Exception:
                pass
        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)

        # watchdog pings
        wd_usec = os.environ.get("WATCHDOG_USEC")
        wd = (int(wd_usec) / 1_000_000 / 2) if wd_usec and wd_usec.isdigit() else 0
        next_wd = time.time() + wd if wd else 0
        while not self.stop_flag.is_set():
            time.sleep(0.2)
            if wd and time.time() >= next_wd:
                _sd_notify("WATCHDOG=1")
                next_wd = time.time() + wd
        for t in threads:
            t.join(timeout=1)


def load_config(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"config not found: {p}")
    data = p.read_bytes()
    if tomllib is None:
        raise RuntimeError("tomllib not available")
    return tomllib.loads(data.decode("utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kikokernel.gateway")
    ap.add_argument("--config", required=True)
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    g = Gateway(cfg)
    g.serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
