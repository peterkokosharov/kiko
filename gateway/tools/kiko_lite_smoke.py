#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Smoke test of an INSTALLED kiko-lite wheel: run the README examples (the 10-line and the 3-line one) as written.

    python gateway/tools/kiko_lite_smoke.py --python /path/to/venv/python [--readme README-PYPI.md]

Each example runs with the given interpreter (a clean venv holding only the wheel and kikolib) in an empty folder,
on a free port (``port=4000`` is swapped for it), waits for the listening line, hits /health, sends Ctrl+C
(SIGINT; Windows CTRL_BREAK_EVENT) and expects exit 0 and the port closed. The tool itself is stdlib only.
"""
from __future__ import annotations

import argparse
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

README = Path(__file__).resolve().parents[1] / "kiko-lite-dist" / "README-PYPI.md"
DRIVER = ("import signal, runpy, sys\n"
          "if hasattr(signal, 'SIGBREAK'): signal.signal(signal.SIGBREAK, signal.default_int_handler)\n"
          "runpy.run_path(sys.argv[1], run_name='__main__')\n")
READY = ("LLM gateway at", " on http://")  # the 10-line example prints the first, run() the banner line


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def port_closed(port: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return True
        time.sleep(0.1)
    return False


def run_example(python: str, code: str, ready: str) -> None:
    port = free_port()
    code = code.replace("port=4000", f"port={port}")
    assert f"port={port}" in code, "example has no port=4000"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "MASTER_KEY", "KIKO_HOME", "KIKO_CONFIG_DIR")}
    env["PYTHONUNBUFFERED"] = "1"
    with tempfile.TemporaryDirectory(prefix="kiko-smoke-") as td:
        work = Path(td)
        (work / "example.py").write_text(code, encoding="utf-8")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        p = subprocess.Popen([python, "-c", DRIVER, "example.py"], cwd=work, env=env, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        lines, found = [], False
        try:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and not found:
                line = p.stdout.readline()
                if not line:
                    break
                lines.append(line)
                found = ready in line and f"127.0.0.1:{port}" in line
            if not found:
                raise SystemExit(f"FAIL no ready line {ready!r}: {lines} rc={p.poll()}")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10) as r:
                if r.status != 200:
                    raise SystemExit(f"FAIL /health {r.status}")
            p.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
            rc = p.wait(30)
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
            err = p.stderr.read()
            p.stdout.close()
            p.stderr.close()
        if rc != 0:
            raise SystemExit(f"FAIL exit {rc}: {err}")
        if not port_closed(port):
            raise SystemExit(f"FAIL port {port} still open after stop")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--python", required=True, help="interpreter of the clean venv with the wheel installed")
    ap.add_argument("--readme", type=Path, default=README)
    a = ap.parse_args(argv)
    blocks = re.findall(r"```python\n(.*?)```", a.readme.read_text(encoding="utf-8"), re.S)
    if len(blocks) < 2:
        raise SystemExit("README has fewer than two python examples")
    for code, ready in zip(blocks[:2], READY):
        run_example(a.python, code, ready)
        print(f"ok: example with {code.count(chr(10))} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
