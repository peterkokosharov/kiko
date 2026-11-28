# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""kiko_runtime_lib assembly API: the home rule, Config precedence, Server start / stop / serve_forever, health,
management token, shutdown endpoint, two homes in one process, table mode, the optional backend process.

Offline: loopback sockets on port 0, a tmp home, a fake keystore, a fake gateway script (never Claude). The user
home, the legacy config dir (~/.kiko of kiko-lite) and the current folder are empty tmp folders that every test
checks are still empty at the end."""
import http.client
import json
import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from kiko_runtime_lib import BackendError, Config, ConfigError, Server
from kikolib import factory
from tests.kiko.test_kiko_runtime_lib import FakeUpstream, oai

WORKERS = ("kikolib-server", "kiko-health", "kiko-log-writer", "kiko-prune", "kiko-runtime-stop")


class FakeStore:
    def __init__(self):
        self.d = {}

    def get(self, name):
        return self.d.get(name.upper())

    def set(self, name, value):
        self.d[name.upper()] = value
        return True

    def delete(self, name):
        return self.d.pop(name.upper(), None) is not None


def tree(path):
    return sorted(p.relative_to(path).as_posix() for p in path.rglob("*"))


@pytest.fixture
def data(monkeypatch, tmp_path):
    """The kiko home of the test (``tmp/kiko-home``). The user home (HOME / USERPROFILE / APPDATA / XDG), the legacy
    config dir (KIKO_CONFIG_DIR) and the current folder are empty folders that must still be empty at the end."""
    store = FakeStore()
    factory.register("keystore", "fake", probe=lambda: (True, "test backend"), load=lambda: store, priority=1)
    monkeypatch.setenv("KIKO_KEYSTORE_IMPL", "fake")
    home = tmp_path / "kiko-home"
    home.mkdir()
    guarded = {name: tmp_path / name for name in ("userhome", "legacy-kiko", "cwd")}
    for g in guarded.values():
        g.mkdir()
    for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(var, str(guarded["userhome"]))
    monkeypatch.setenv("KIKO_CONFIG_DIR", str(guarded["legacy-kiko"]))
    for var in ("MASTER_KEY", "KIKO_HOME", "KIKO_DB_PATH", "KIKO_API_TOKEN", "KIKO_AUTH", "KIKO_LISTEN_HOST",
                "KIKO_LISTEN_PORT", "KIKO_LOG_LEVEL", "KIKO_CLAUDE_CLI", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY",
                "https_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.chdir(guarded["cwd"])
    yield home
    factory.register("keystore", "fake", probe=lambda: (False, "test is over"), load=lambda: store, priority=1)
    for name, g in guarded.items():
        assert tree(g) == [], f"{name} was written to: {tree(g)}"


def toml(d, text):
    (d / "kiko.toml").write_text(textwrap.dedent(text), encoding="utf-8")


def call(port, path, method="GET", token=None, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        h = dict(headers or {})
        if method == "POST" and body is None:
            body = {}  # kikolib refuses a POST that is not application/json
        if token:
            h["Authorization"] = "Bearer " + token
        if body is not None:
            h["Content-Type"] = "application/json"
            body = json.dumps(body)
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        raw = r.read()
        return r.status, (json.loads(raw) if raw.strip() else None)
    finally:
        c.close()


def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def no_workers(timeout=5.0):
    end = time.monotonic() + timeout
    alive = []
    while time.monotonic() < end:
        alive = [t.name for t in threading.enumerate() if t.name in WORKERS]
        if not alive:
            return []
        time.sleep(0.05)
    return alive


def wait_running(srv, timeout=15):
    end = time.monotonic() + timeout
    while srv.health()["status"] != "running" and time.monotonic() < end:
        time.sleep(0.05)


# ---- the home rule ----

def test_home_explicit_over_env_over_app_folder(data, tmp_path):
    app = tmp_path / "app"
    other = tmp_path / "from-env"
    # no argument, no env: the hosting app's own folder, <app>/data (portable default)
    assert Config(app_dir=app).resolve(lookup_master=False).home == app / "data"
    assert Config.from_env({}, app_dir=app).resolve(lookup_master=False).home == app / "data"
    # env KIKO_HOME over the app folder
    assert Config.from_env({"KIKO_HOME": str(other)}, app_dir=app).resolve(lookup_master=False).home == other
    # an explicit argument over env
    c = Config.from_args(["--home", str(data)], env={"KIKO_HOME": str(other)}, app_dir=app)
    assert c.resolve(lookup_master=False).home == data
    assert Config.from_env({"KIKO_HOME": str(other)}, home=data).resolve(lookup_master=False).home == data
    # the legacy kiko-lite variables never decide where the library keeps its files
    c = Config.from_env({"KIKO_CONFIG_DIR": str(other), "KIKO_DB_PATH": str(other / "x.db")}, app_dir=app)
    r = c.resolve(lookup_master=False)
    assert r.home == app / "data" and r.db_path == app / "data" / "kiko.db"


def test_config_defaults_and_the_paths_of_the_home(data):
    c = Config(home=data, no_auth=True).resolve()
    assert (c.host, c.port) == ("127.0.0.1", 4000)
    assert c.home == data and c.config_path == data / "kiko.toml" and c.log_dir == data / "logs"
    assert c.db_path == data / "kiko.db" and c.upstream_timeout == 300.0 and c.probe_timeout == 20.0
    assert c.config.stop_endpoint is True


def test_startup_names_the_home_and_its_files_on_stderr(data, capfd):
    with Server(Config(home=data, port=0, no_auth=True)):
        pass
    err = capfd.readouterr().err
    assert f"kiko home: {data}" in err
    assert str(data / "kiko.toml") in err and str(data / "kiko.db") in err and str(data / "logs") in err


# ---- Config precedence ----

def test_config_precedence_cli_over_env_over_file_over_default(data):
    env = {"KIKO_HOME": str(data)}
    assert Config.from_env(env).resolve(lookup_master=False).port == 4000  # default
    toml(data, """
        [proxy]
        port = 5000
        upstream_timeout = 600
    """)
    c = Config.from_env(env).resolve(lookup_master=False)
    assert c.port == 5000 and c.upstream_timeout == 600.0  # file
    env["KIKO_LISTEN_PORT"] = "5100"
    assert Config.from_env(env).resolve(lookup_master=False).port == 5100  # env over file
    c = Config.from_args(["--port", "5200", "--upstream-timeout", "30"], env=env).resolve(lookup_master=False)
    assert c.port == 5200 and c.upstream_timeout == 30.0  # CLI over env and file


def test_config_file_is_the_one_in_the_home(data, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "kiko.toml").write_text("[proxy]\nport = 4711\n", encoding="utf-8")
    c = Config.from_args([], env={"KIKO_HOME": str(other)}).resolve(lookup_master=False)
    assert c.home == other and c.port == 4711 and c.db_path == other / "kiko.db"
    c = Config.from_args(["--home", str(data)], env={"KIKO_HOME": str(other)}).resolve(lookup_master=False)
    assert c.home == data and c.port == 4000


def test_plain_config_ignores_the_environment(data, monkeypatch, tmp_path):
    monkeypatch.setenv("KIKO_LISTEN_PORT", "5999")
    monkeypatch.setenv("KIKO_HOME", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("MASTER_KEY", "from-env")
    c = Config(home=data, no_auth=True).resolve()
    assert c.port == 4000 and c.db_path == data / "kiko.db" and c.master_key is None
    c = Config.from_env().resolve()
    assert c.port == 5999 and c.home == tmp_path / "elsewhere" and c.master_key == "from-env"


def test_master_key_file_in_the_home(data):
    (data / "masterkey").write_text("from-file\n", encoding="utf-8")
    assert Config(home=data).resolve().master_key == "from-file"
    assert Config(home=data, master_key="explicit").resolve().master_key == "explicit"


def test_config_refusals(data):
    with pytest.raises(ConfigError, match="master key"):
        Config(home=data).resolve()
    assert not (data / "kiko.db").exists()
    with pytest.raises(ConfigError, match="refusing no-auth"):
        Config(home=data, host="0.0.0.0", no_auth=True).resolve()
    with pytest.raises(ConfigError):
        Config(home=data, no_auth=True, upstream_timeout="-1").resolve()
    with pytest.raises(ConfigError, match="KIKO_LISTEN_PORT"):
        Config.from_env({"KIKO_HOME": str(data), "KIKO_LISTEN_PORT": "x"}).resolve(lookup_master=False)


def test_master_key_never_in_repr(data):
    c = Config(home=data, master_key="sk-very-secret-123")
    assert "sk-very-secret-123" not in repr(c) and "sk-very-secret-123" not in repr(c.resolve())


# ---- Server lifecycle ----

def test_start_health_management_and_clean_stop(data):
    srv = Server(Config(home=data, port=0, master_key="m")).start()
    try:
        port = srv.port
        assert port and port_open(port)
        assert call(port, "/health") == (200, {"status": "ok"})
        h = srv.health()
        assert h["status"] == "running" and h["port"] == port and h["mode"] == "db" and h["backend"] is None
        assert h["home"] == str(data)
        assert call(port, "/kiko/v1/status")[0] == 401
        status, body = call(port, "/kiko/v1/status", token=srv.token)
        assert status == 200 and body["api_version"] == 1 and body["db_path"] == str(data / "kiko.db")
        assert (data / "api-token").read_text(encoding="utf-8").strip() == srv.token
    finally:
        srv.stop()
    assert srv.health()["status"] == "stopped"
    assert not port_open(port)
    assert no_workers() == []
    srv.stop()  # idempotent


def test_context_manager(data):
    with Server(Config(home=data, port=0, no_auth=True)) as srv:
        assert call(srv.port, "/health")[0] == 200
    assert srv.health()["status"] == "stopped" and no_workers() == []


def test_shutdown_endpoint_stops_the_server(data):
    srv = Server(Config(home=data, port=0, no_auth=True)).start()
    port = srv.port
    assert call(port, "/kiko/v1/shutdown", method="POST")[0] == 401
    assert srv.health()["status"] == "running"
    status, body = call(port, "/kiko/v1/shutdown", method="POST", token=srv.token)
    assert status == 200 and body == {"stopping": True}
    assert srv.wait(15)
    assert srv.health()["status"] == "stopped" and not port_open(port)
    assert no_workers() == []


def test_shutdown_endpoint_can_be_turned_off(data):
    with Server(Config(home=data, port=0, no_auth=True, stop_endpoint=False)) as srv:
        assert call(srv.port, "/kiko/v1/shutdown", method="POST", token=srv.token)[0] == 404


def test_serve_forever_in_a_thread_and_remote_stop(data):
    srv = Server(Config(home=data, port=0, no_auth=True))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    wait_running(srv)
    port = srv.port
    assert call(port, "/health")[0] == 200
    assert call(port, "/kiko/v1/shutdown", method="POST", token=srv.token)[0] == 200
    t.join(15)
    assert not t.is_alive() and srv.health()["status"] == "stopped"
    assert no_workers() == []


def test_stop_from_another_thread_ends_serve_forever(data):
    srv = Server(Config(home=data, port=0, no_auth=True))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    wait_running(srv)
    srv.stop()
    t.join(15)
    assert not t.is_alive() and srv.health()["status"] == "stopped"


def test_two_servers_same_home_different_ports(data):
    a = Server(Config(home=data, port=0, no_auth=True)).start()
    b = Server(Config(home=data, port=0, no_auth=True, db_path=data / "second.db")).start()
    try:
        assert a.port != b.port
        assert call(a.port, "/health")[0] == 200 and call(b.port, "/health")[0] == 200
        assert call(b.port, "/kiko/v1/status", token=b.token)[1]["db_path"] == str(data / "second.db")
    finally:
        a.stop()
        assert call(b.port, "/health")[0] == 200  # the other one keeps running
        b.stop()
    assert no_workers() == []


def test_two_homes_in_one_process_share_nothing(data, tmp_path):
    other = tmp_path / "rex-install" / "kiko"
    other.mkdir(parents=True)
    toml(data, """
        [billing]
        monthly_cap_usd = 5
    """)
    (data / ".env").write_text("ONLY_A_KEY=a-value\n", encoding="utf-8")
    a = Server(Config(home=data, port=0, no_auth=True)).start()
    b = Server(Config(home=other, port=0, no_auth=True)).start()
    try:
        assert a.token != b.token
        assert (data / "api-token").read_text(encoding="utf-8").strip() == a.token
        assert (other / "api-token").read_text(encoding="utf-8").strip() == b.token
        assert call(a.port, "/kiko/v1/costs", token=a.token)[1]["cap_usd"] == 5.0
        assert call(b.port, "/kiko/v1/costs", token=b.token)[1]["cap_usd"] is None
        assert call(a.port, "/kiko/v1/costs", token=b.token)[0] == 401
        assert a.app.gateway._secret("ONLY_A_KEY") == "a-value"
        assert b.app.gateway._secret("ONLY_A_KEY") is None
        assert call(b.port, "/kiko/v1/status", token=b.token)[1]["db_path"] == str(other / "kiko.db")
    finally:
        a.stop()
        b.stop()
    assert (data / "kiko.db").exists() and (other / "kiko.db").exists()
    assert no_workers() == []


def test_embedding_writes_only_inside_its_home(data, tmp_path):
    before = {p.name for p in tmp_path.iterdir()}
    with Server(Config(home=data, port=0, no_auth=True)) as srv:
        assert call(srv.port, "/kiko/v1/status", token=srv.token)[0] == 200
    assert {p.name for p in tmp_path.iterdir()} == before  # nothing next to the home either
    assert "kiko.db" in tree(data) and "api-token" in tree(data)  # (the fixture checks user home, ~/.kiko, cwd)


def test_bind_error_leaves_nothing_running(data):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        srv = Server(Config(home=data, port=s.getsockname()[1], no_auth=True))
        with pytest.raises(OSError):
            srv.start()
    assert srv.health()["status"] == "stopped" and no_workers() == []


# ---- table mode ----

def test_table_mode_routes_from_the_models_table(data):
    fake = FakeUpstream()
    try:
        fake.add("openai", **oai("hi from table"))
        fake.add("openai", **oai("hi over http"))
        cfg = Config(home=data, port=0, master_key="mk", models={"gpt-x": "fake/model-s"},
                     providers={"fake": {"base_url": fake.url + "/v1", "kind": "openai", "key_names": ["FAKE_KEY"],
                                         "auth": "bearer", "flags": {}}},
                     secret={"FAKE_KEY": "sk"}.get)
        with Server(cfg) as srv:
            assert srv.health()["mode"] == "table"
            out = srv.client().chat({"model": "gpt-x", "messages": [{"role": "user", "content": "x"}]},
                                    headers={"x-api-key": "mk"})
            assert out["choices"][0]["message"]["content"] == "hi from table"
            status, body = call(srv.port, "/v1/chat/completions", method="POST", headers={"x-api-key": "mk"},
                                body={"model": "gpt-x", "messages": [{"role": "user", "content": "x"}]})
            assert status == 200 and body["choices"][0]["message"]["content"] == "hi over http"
            assert call(srv.port, "/v1/models", headers={"x-api-key": "wrong"})[0] == 401
            assert call(srv.port, "/kiko/v1/status", token=srv.token)[0] == 404  # no DB, no tray routes
        assert not (data / "kiko.db").exists()
    finally:
        fake.stop()


# ---- backend process ----

FAKE_GATEWAY = r'''
import argparse, http.server, pathlib
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int)
ap.add_argument("--token-file")
a = ap.parse_args()
assert pathlib.Path(a.token_file).read_text().strip()
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *x):
        pass
print("fake gateway on", a.port, flush=True)
http.server.HTTPServer(("127.0.0.1", a.port), H).serve_forever()
'''


def test_backend_process_started_and_stopped_with_the_server(data, tmp_path):
    script = tmp_path / "fake_gateway.py"
    script.write_text(FAKE_GATEWAY, encoding="utf-8")
    gw_port = free_port()
    srv = Server(Config(home=data, port=0, no_auth=True, claude_cli=script, claude_cli_port=gw_port)).start()
    try:
        b = srv.health()["backend"]
        assert b["running"] and b["port"] == gw_port and port_open(gw_port)
        token = (data / "gwtoken").read_text(encoding="utf-8").strip()
        assert len(token) == 64 and token not in json.dumps(srv.health())
        assert srv.app.gateway._secret("CGW_TOKEN") == token  # the DB rows cgw/<alias> find the token
    finally:
        srv.stop()
    assert not srv.backend.running() and not port_open(gw_port)
    assert "fake gateway on" in (data / "logs" / "claude-cli-gateway.log").read_text(encoding="utf-8")


def test_backend_that_exits_early_fails_the_start(data, tmp_path):
    script = tmp_path / "broken.py"
    script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    srv = Server(Config(home=data, port=0, no_auth=True, claude_cli=script, claude_cli_port=free_port()))
    with pytest.raises(BackendError, match="exited"):
        srv.start()
    assert srv.health()["status"] == "stopped" and no_workers() == []


def test_backend_port_already_in_use_fails_the_start(data, tmp_path):
    script = tmp_path / "fake_gateway.py"
    script.write_text(FAKE_GATEWAY, encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        srv = Server(Config(home=data, port=0, no_auth=True, claude_cli=script, claude_cli_port=s.getsockname()[1]))
        with pytest.raises(BackendError, match="in use"):
            srv.start()


# ---- the example ----

def test_assemble_example_runs_and_stops_on_the_shutdown_endpoint(data, tmp_path):
    gw = Path(__file__).resolve().parents[2]
    example = gw / "examples" / "assemble_kiko.py"
    port = free_port()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(gw), str(gw.parent)]), KIKO_AUTH="none",
               PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.Popen([sys.executable, str(example), "--home", str(data), "--port", str(port)], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + 30
        while not port_open(port) and time.monotonic() < end and p.poll() is None:
            time.sleep(0.1)
        assert call(port, "/health")[0] == 200
        token = (data / "api-token").read_text(encoding="utf-8").strip()
        assert call(port, "/kiko/v1/shutdown", method="POST", token=token)[0] == 200
        assert p.wait(30) == 0
    finally:
        if p.poll() is None:
            p.kill()
        out = p.stdout.read().decode("utf-8", "replace")
        p.stdout.close()
    assert f"kiko on http://127.0.0.1:{port}" in out and f"kiko home: {data}" in out
