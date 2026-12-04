# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""lib-kiko (design 2026-12-04): the public API as a user sees it. Offline, loopback only, tmp folders.

(a) Server.start on port 0 + /health; (b) one proxied request (OpenAI and Anthropic front) against a stdlib mock
upstream, the key is injected upstream and never shown to the client or the logs; (c) clean stop; (d) ``with``;
(e) the README examples run literally in a subprocess and stop on Ctrl+C; (f) nothing outside ``home`` is written;
plus run(), the banner, Server.wait and the kiko-lite-pypi workflow's tag check / staged build tree."""
import http.client
import http.server
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from kiko_runtime_lib import Config, ConfigError, Server, __version__, run

ROOT = Path(__file__).resolve().parents[3]
README = ROOT / "gateway" / "kiko-lite-dist" / "README-PYPI.md"
WORKFLOW = ROOT / ".github" / "workflows" / "kiko-lite-pypi.yml"
KEY = "sk-mock-secret-1234"


class Upstream(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        out = json.dumps({"id": "c1", "object": "chat.completion", "model": body.get("model"),
                          "choices": [{"index": 0, "message": {"role": "assistant", "content": "mock says hi"},
                                       "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def upstream():
    Upstream.seen = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", Upstream.seen
    srv.shutdown()
    srv.server_close()
    t.join(5)


@pytest.fixture
def clean(monkeypatch, tmp_path):
    """User home, legacy ~/.kiko and cwd are empty folders; they must still be empty at the end (f)."""
    guarded = [tmp_path / n for n in ("userhome", "cwd")]
    for g in guarded:
        g.mkdir()
    for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(var, str(guarded[0]))
    for var in ("MASTER_KEY", "KIKO_HOME", "KIKO_DB_PATH", "KIKO_CONFIG_DIR", "KIKO_AUTH", "KIKO_LISTEN_PORT",
                "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.chdir(guarded[1])
    yield tmp_path / "kiko-home"
    assert [list(g.iterdir()) for g in guarded] == [[], []]


def post(port, path, body, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
        r = c.getresponse()
        return r.status, r.read().decode()
    finally:
        c.close()


def port_closed(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != 0


def table_cfg(home, base, **kw):
    return Config(home=home, port=0, no_auth=True, models={"m": "mock/up-1"},
                  providers={"mock": {"base_url": base + "/v1", "kind": "openai", "key_names": ["MOCK_KEY"],
                                      "auth": "bearer", "flags": {}}},
                  secret={"MOCK_KEY": KEY}.get, **kw)


def threads():
    return [t.name for t in threading.enumerate() if t.name.startswith(("kikolib-server", "kiko-"))]


# ---- (a) (b) (c) ------------------------------------------------------------------------------------

def test_start_health_proxy_stop(clean, upstream, capfd):
    base, seen = upstream
    srv = Server(table_cfg(clean, base)).start()
    port = srv.port
    try:
        assert port and srv.url == f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(srv.url + "/health", timeout=10) as r:
            assert r.status == 200 and json.load(r)["status"] == "ok"
        st, text = post(port, "/v1/chat/completions", {"model": "m", "messages": [{"role": "user", "content": "x"}]})
        assert st == 200 and "mock says hi" in text and KEY not in text
        st, text = post(port, "/v1/messages", {"model": "m", "max_tokens": 5,
                                                "messages": [{"role": "user", "content": "x"}]},
                        {"anthropic-version": "2023-06-01"})
        assert st == 200 and "mock says hi" in text and KEY not in text
        assert [s["auth"] for s in seen] == ["Bearer " + KEY] * 2  # the key was injected upstream
        assert all(s["path"] == "/v1/chat/completions" for s in seen)
    finally:
        srv.stop()
    out = capfd.readouterr()
    assert KEY not in out.out + out.err and KEY not in json.dumps(srv.health())
    assert port_closed(port) and srv.health()["status"] == "stopped" and srv.wait(1)
    srv.stop()  # second stop is harmless
    assert threads() == []
    shutil.rmtree(clean)  # home deletable (Windows: no locked file left)


def test_with_form_and_wait_timeout(clean, upstream):
    with Server(table_cfg(clean, upstream[0])) as srv:
        assert srv.health()["status"] == "running"
        t0 = time.monotonic()
        assert srv.wait(0.5) is False and 0.4 <= time.monotonic() - t0 < 3
        port = srv.port
    assert port_closed(port)


def test_banner_has_version_line(clean, upstream, capsys):
    with Server(table_cfg(clean, upstream[0], name="my-app", banner=True)):
        pass
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"my-app (kiko-lite {__version__})" and lines[1].startswith("my-app on http://127.0.0.1:")


def test_run_blocks_until_stopped_and_reports_config_errors(clean, upstream, monkeypatch):
    # run() = Config + serve_forever; stop it from another thread via the Server it builds
    made = []
    orig = Server.serve_forever

    def spy(self):
        made.append(self)
        orig(self)

    monkeypatch.setattr(Server, "serve_forever", spy)
    t = threading.Thread(target=lambda: run(home=clean, port=0, no_auth=True, banner=False), daemon=True)
    t.start()
    for _ in range(100):
        if made and made[0].health()["status"] == "running":
            break
        time.sleep(0.1)
    assert made[0].health()["status"] == "running"
    made[0].stop()
    t.join(15)
    assert not t.is_alive()
    with pytest.raises(SystemExit) as e:  # no master key and no no_auth: refused, plain message, no traceback
        run(home=clean, port=0)
    assert "master key" in str(e.value)
    with pytest.raises(ConfigError):
        Server(Config(home=clean, port=0)).start()
    shutil.rmtree(clean, ignore_errors=True)


# ---- (e) the README examples, literally ---------------------------------------------------------------

def readme_blocks():
    return re.findall(r"```python\n(.*?)```", README.read_text(encoding="utf-8"), re.S)


def run_example(code, tmp_path, ready, extra_env=None):
    """Run ``code`` as a program in tmp_path with the repo packages importable; wait for the ``ready`` marker, hit
    /health, send Ctrl+C (SIGINT; on Windows CTRL_BREAK_EVENT, which the driver turns into KeyboardInterrupt)."""
    prog = tmp_path / "example.py"
    prog.write_text(code, encoding="utf-8")
    driver = ("import signal, runpy, sys\n"
              "if hasattr(signal, 'SIGBREAK'): signal.signal(signal.SIGBREAK, signal.default_int_handler)\n"
              "runpy.run_path(sys.argv[1], run_name='__main__')\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "gateway")]), "PYTHONUNBUFFERED": "1",
           **(extra_env or {})}
    for var in ("MASTER_KEY", "KIKO_HOME", "KIKO_CONFIG_DIR"):
        env.pop(var, None)
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    p = subprocess.Popen([sys.executable, "-c", driver, str(prog)], cwd=tmp_path, env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
    out, url = [], None
    try:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and url is None:
            line = p.stdout.readline()
            if not line:
                break
            out.append(line)
            m = re.search(r"(http://127\.0\.0\.1:\d+)", line) if ready in line else None
            url = m.group(1).removesuffix("/v1") if m else None
        assert url, f"no ready line: {out} {p.poll()}"
        with urllib.request.urlopen(url + "/health", timeout=10) as r:
            assert r.status == 200
        p.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
        rc = p.wait(30)
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
        err = p.stderr.read()
        p.stdout.close()
        p.stderr.close()
    assert rc == 0, err
    assert port_closed(int(url.rsplit(":", 1)[1]))
    return url, err


def example_port(code):
    """The example as written (port 4000); only when something already listens there (a running kiko) the number
    is swapped for a free port - the rest of the text is run unchanged."""
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", 4000)) != 0:
            return code, 4000
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    return code.replace("port=4000", f"port={free}"), free


def test_readme_example_one_runs_literally(clean, tmp_path):
    code = readme_blocks()[0]
    assert "port=4000" in code and code.count("\n") <= 11
    code, port = example_port(code)
    work = tmp_path / "ex1"
    work.mkdir()
    url, _ = run_example(code, work, "LLM gateway at")
    assert url == f"http://127.0.0.1:{port}"
    assert (work / "kiko-home" / "kiko.db").exists()  # everything stays in home
    assert sorted(p.name for p in work.iterdir()) == ["example.py", "kiko-home"]
    shutil.rmtree(work / "kiko-home")  # deletable: the DB is closed


def test_readme_example_two_run_helper(clean, tmp_path):
    code, port = example_port(readme_blocks()[1])
    work = tmp_path / "ex2"
    work.mkdir()
    url, _ = run_example(code, work, " on http://")
    assert url == f"http://127.0.0.1:{port}"
    assert sorted(p.name for p in work.iterdir()) == ["example.py", "kiko-home"]


# ---- the publishing workflow and the build tree ---------------------------------------------------------

def run_block(step):
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == f"- name: {step}")
    indent = len(lines[start + 3]) - len(lines[start + 3].lstrip())
    body = []
    for ln in lines[start + 3:]:
        if ln.strip() and len(ln) - len(ln.lstrip()) < indent:
            break
        body.append(ln[indent:])
    return "\n".join(body) + "\n"


@pytest.mark.skipif(not shutil.which("bash"), reason="bash needed")
def test_workflow_tag_must_equal_version():
    script = run_block("Tag must equal kiko_runtime_lib.__version__")
    env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    env.pop("PYTHONPATH", None)
    for tag, ok in ((f"kiko-lite-v{__version__}", True), ("kiko-lite-v9.9.9", False)):
        r = subprocess.run([shutil.which("bash"), "-c", script], cwd=ROOT, env={**env, "GITHUB_REF_NAME": tag},
                           capture_output=True, text=True, timeout=60)
        assert (r.returncode == 0) is ok, r.stdout + r.stderr


def test_workflow_trigger_and_pins():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'tags:\n      - "kiko-lite-v*"' in text and "id-token: write" in text and "environment:" in text
    assert re.findall(r"uses: \S+@(\S+)", text) and all(len(h) == 40 for h in re.findall(r"uses: \S+@(\S+)", text))
    assert "kikolib" not in text.replace("kikolib comes", "")  # not the kikolib release


def test_stage_has_only_the_two_packages_and_the_declared_dependency(tmp_path):
    sys.path.insert(0, str(ROOT / "gateway" / "tools"))
    try:
        import kiko_lite_dist
    finally:
        sys.path.pop(0)
    kiko_lite_dist.stage(tmp_path / "s")
    names = sorted(p.name for p in (tmp_path / "s").iterdir())
    assert names == ["CHANGES.md", "LICENSE", "README-PYPI.md", "kiko_lite", "kiko_runtime_lib", "pyproject.toml"]
    assert not list((tmp_path / "s").rglob("__pycache__")) and not list((tmp_path / "s").rglob("test_*.py"))
    toml = (tmp_path / "s" / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dependencies = ["kikolib>=0.3.2,<0.4"]' in toml and 'name = "kiko-lite"' in toml
    assert not (ROOT / "gateway" / "pyproject.toml").exists()  # the stale litellm-fork file is gone


def load_tool(name):
    sys.path.insert(0, str(ROOT / "gateway" / "tools"))
    try:
        return __import__(name)
    finally:
        sys.path.pop(0)


def test_stage_packs_only_git_tracked_files(tmp_path):
    kiko_lite_dist = load_tool("kiko_lite_dist")
    stray = ROOT / "gateway" / "kiko_runtime_lib" / "stray_local_notes.py"
    stray.write_text("print('never packed')\n", encoding="utf-8")
    try:
        kiko_lite_dist.stage(tmp_path / "s")
    finally:
        stray.unlink()
    assert (tmp_path / "s" / "kiko_runtime_lib" / "__init__.py").exists()
    assert not list((tmp_path / "s").rglob("stray_local_notes.py"))


def test_built_wheel_runs_the_readme_examples_in_a_clean_venv(tmp_path):
    """Build sdist + wheel, check SHA256SUMS, install the wheel alone in a fresh venv and run both README examples."""
    import importlib.util
    import hashlib
    import venv
    if not (importlib.util.find_spec("build") and importlib.util.find_spec("hatchling")):
        pytest.skip("dev tools missing: pip install build hatchling in the test venv")
    kiko_lite_dist = load_tool("kiko_lite_dist")
    out = tmp_path / "dist"
    built = kiko_lite_dist.build(out)
    wheel = next(p for p in built if p.suffix == ".whl")
    assert any(p.name.endswith(".tar.gz") for p in built)
    sums = dict(reversed(ln.split("  ")) for ln in (out / "SHA256SUMS").read_text(encoding="ascii").splitlines())
    assert sorted(sums) == sorted(p.name for p in built if p.name != "SHA256SUMS")
    for name, digest in sums.items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest.strip() or digest.strip() == name
    env = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True, clear=True).create(env)
    py = str(env / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    # --no-deps keeps the test offline; the declared dependency kikolib (stdlib only) is copied from the repo.
    subprocess.run([py, "-m", "pip", "install", "--no-deps", "--quiet", str(wheel)], check=True, timeout=300)
    site = subprocess.run([py, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], check=True,
                          capture_output=True, text=True).stdout.strip()
    shutil.copytree(ROOT / "gateway" / "kikolib", Path(site) / "kikolib",
                    ignore=shutil.ignore_patterns("__pycache__", "tests"))
    r = subprocess.run([sys.executable, "-I", str(ROOT / "gateway" / "tools" / "kiko_lite_smoke.py"), "--python", py,
                        "--readme", str(README)], capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("ok: example") == 2
