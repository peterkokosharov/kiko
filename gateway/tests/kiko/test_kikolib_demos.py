# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Every kikolib demo (gateway/demos/kikolib) runs as is with ``python -I`` and prints what it promises.

No network beyond 127.0.0.1. The JSON server demo runs until stopped, so it is started, called and terminated.
"""
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

DEMOS = Path(__file__).resolve().parents[2] / "demos" / "kikolib"

# demo file -> substrings its output must contain
EXPECTED = {
    "demo_http_retry.py": ["200 {'ok': True} after 3 attempts"],
    "demo_toml_config.py": ["# my settings", "base_port = 5000  # proxy = base, web = base + 1", "[app]",
                            "base_port = 5000 | app.greeting = hi"],
    "demo_sse_stream.py": ['tick {"n":0}', 'tick {"n":1}', 'tick {"n":2}'],
    "demo_websocket_echo.py": ["HTTP/1.1 101", "echo: hello"],
    "demo_keystore.py": ["DEMO_API_KEY -> sk-from-env", "stores on this machine:"],
    "demo_factory.py": ["chosen: hi", "'chosen': 'plain'", "'reason': 'needs a GPU'"],
    "demo_yaml_config.py": ["# written by demo_yaml_config.py", "      timeout: 60",
                            r'prompt: "Be brief.\nAnswer in English.\n"',
                            "refused: line 1: unsupported YAML feature: tags"],
    "demo_dotenv.py": ["{'API_KEY': 'abc123', 'NAME': 'Kiko Lite'}", "first version 1"],
}
LONG_RUNNING = {"demo_json_server.py"}


def _run(name, env=None):
    return subprocess.run([sys.executable, "-I", str(DEMOS / name)], capture_output=True, text=True,
                          timeout=60, env=env, cwd=str(DEMOS), stdin=subprocess.DEVNULL)


def test_every_demo_is_covered():
    assert {p.name for p in DEMOS.glob("demo_*.py")} == set(EXPECTED) | LONG_RUNNING


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_demo_runs(name):
    p = _run(name)
    assert p.returncode == 0, p.stderr
    for want in EXPECTED[name]:
        assert want in p.stdout, (want, p.stdout)


def test_demo_json_server():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback only, never a proxy
    proc = subprocess.Popen([sys.executable, "-I", str(DEMOS / "demo_json_server.py")], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env={**os.environ, "PORT": "0"}, cwd=str(DEMOS))
    try:
        url = proc.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:"), proc.stderr.read() if proc.poll() is not None else url
        with opener.open(url + "/hello/kiko", timeout=10) as r:
            assert json.loads(r.read()) == {"hello": "kiko"}
        req = urllib.request.Request(url + "/echo", data=b'{"a": 1}', headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=10) as r:
            assert json.loads(r.read()) == {"you_sent": {"a": 1}}
    finally:
        proc.terminate()
        proc.communicate(timeout=30)
