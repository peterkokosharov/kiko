# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Management API for backends, v13 models and accounts (docs/design/2026-11-28-backends-and-routing.md sec. 6),
the BackendSupervisor with a fake cgw (start, health, stop tree, port taken, adopt, config_dir confinement), auth on
every new route, and no key value in any reply or log. No network beyond loopback."""
import http.client
import json
import logging
import socket
import sys
import textwrap
import threading
import http.server
from pathlib import Path

import pytest
from kikolib import factory, server

from kiko_lite import backends as B
from kiko_lite import keys, management
from kiko_lite.db import Database
from kiko_lite.resolver import build_db_app
from kiko_runtime_lib import supervisor as ksup

TOKEN = "management-token-0987654321"
JSON = {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN}
NV_VALUE = "nvapi-ABCDEFGHIJKLMNOP-SECRETVALUE-WXYZ"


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


def call(port, path, method="GET", body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        h = dict(JSON if headers is None else headers)
        payload = json.dumps({} if body is None and method == "POST" else body) if (
            body is not None or method == "POST") else None
        c.request(method, path, body=payload, headers=h)
        r = c.getresponse()
        raw = r.read()
        return r.status, json.loads(raw) if raw.strip() else None
    finally:
        c.close()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Upstream:
    """A loopback OpenAI-style /v1/models that checks the bearer token."""

    def __init__(self, token):
        outer = self
        self.seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.seen.append(self.headers.get("Authorization"))
                if self.headers.get("Authorization") != "Bearer " + token:
                    self.send_response(401)
                    self.end_headers()
                    return
                data = json.dumps({"data": [{"id": "m-one"}, {"id": "m-two"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()
    factory.register("keystore", "fake-api", probe=lambda: (True, "test"), load=lambda: s, priority=1)
    monkeypatch.setenv("KIKO_KEYSTORE_IMPL", "fake-api")
    return s


@pytest.fixture
def api(tmp_path, store, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    db = Database(home / "kiko.db")
    db.set_provider("cgw", "http://127.0.0.1:4100/v1", "CGW_TOKEN")
    db.upsert_model("opus", "cgw/opus", "CGW_TOKEN", "http://127.0.0.1:4100/v1", "OPUS", 100, 0, 0, 0)
    app = build_db_app(db, None, secret=lambda n: None, auth=False)
    mapi = management.install(app, db, home / "kiko.db", 4000, token=TOKEN)
    mapi.home = home
    srv = server.Server(app, port=0).start()

    class A:
        pass

    a = A()
    a.db, a.home, a.port, a.api = db, home, srv.port, mapi
    yield a
    srv.stop()


NEW_ROUTES = [("GET", "/kiko/v1/backends"), ("POST", "/kiko/v1/backends"), ("POST", "/kiko/v1/backends/nvidia"),
              ("POST", "/kiko/v1/backends/nvidia/delete"), ("POST", "/kiko/v1/backends/nvidia/test"),
              ("POST", "/kiko/v1/backends/claude-comp/start"), ("POST", "/kiko/v1/backends/claude-comp/stop"),
              ("POST", "/kiko/v1/models"), ("POST", "/kiko/v1/models/opus"), ("POST", "/kiko/v1/models/opus/delete"),
              ("GET", "/kiko/v1/accounts"), ("POST", "/kiko/v1/accounts/anthropic/active")]


@pytest.mark.parametrize("method,path", NEW_ROUTES)
def test_every_new_route_needs_the_token(api, method, path):
    status, body = call(api.port, path, method, {} if method == "POST" else None,
                        headers={"Content-Type": "application/json"})
    assert status == 401 and body["error"]["code"] == "unauthorized"
    status, _ = call(api.port, path, method, {} if method == "POST" else None,
                     headers={"Content-Type": "application/json", "Authorization": "Bearer wrong"})
    assert status == 401


def test_backends_list_create_update_delete(api, store):
    store.set("FREE/NVIDIA_API_KEY", NV_VALUE)
    status, body = call(api.port, "/kiko/v1/backends")
    assert status == 200
    by = {b["name"]: b for b in body["backends"]}
    assert by["claude-comp"]["profile"] == "WORK" and by["claude-comp"]["models"] == 1
    assert by["nvidia"]["profile"] == "FREE"
    status, body = call(api.port, "/kiko/v1/backends/nvidia", "POST",
                        {"key_ref": "/free/NVIDIA_API_KEY", "allow_env_keys": False})
    assert status == 200 and body["key_present"] is True and NV_VALUE not in json.dumps(body)
    status, body = call(api.port, "/kiko/v1/backends/nvidia", "POST", {"key_ref": "NVIDIA_API_KEY"})
    assert status == 400 and body["error"]["code"] == "key_source_not_allowed"
    status, body = call(api.port, "/kiko/v1/backends", "POST",
                        {"name": "opencode", "from_catalogue": True})
    assert status == 201 and body["confidential_ok"] is False and body["profile"] == "FREE"
    status, body = call(api.port, "/kiko/v1/backends", "POST", {"name": "opencode", "from_catalogue": True})
    assert status == 409 and body["error"]["code"] == "exists"
    status, body = call(api.port, "/kiko/v1/backends/opencode", "POST", {"profile": "WORK"})
    assert status == 400 and body["error"]["code"] == "not_confidential"
    status, body = call(api.port, "/kiko/v1/backends", "POST",
                        {"name": "claude-personal", "from_catalogue": True, "config_dir": "C:/elsewhere"})
    assert status == 400 and body["error"]["code"] == "config_dir_not_allowed"
    status, body = call(api.port, "/kiko/v1/backends", "POST", {"name": "claude-personal", "from_catalogue": True})
    assert status == 201 and body["config_dir"] == str(api.home / "sessions" / "claude-personal")
    assert body["enabled"] is False  # disabled until the login
    status, body = call(api.port, "/kiko/v1/backends/claude-comp/delete", "POST", {})
    assert status == 409 and body["error"]["code"] == "in_use"
    status, body = call(api.port, "/kiko/v1/backends/opencode/delete", "POST", {})
    assert status == 200 and api.db.get_backend("opencode") is None
    status, body = call(api.port, "/kiko/v1/backends/nope", "POST", {"note": "x"})
    assert status == 404


def test_backend_test_uses_its_key_and_stores_the_status(api, store, caplog):
    up = Upstream("LOCAL-KEY-VALUE-0000000000000")
    try:
        store.set("LOCAL_PROXY_KEY", "LOCAL-KEY-VALUE-0000000000000")
        call(api.port, "/kiko/v1/backends", "POST", {"name": "loc", "kind": "local_proxy",
                                                     "base_url": f"http://127.0.0.1:{up.port}/v1",
                                                     "key_ref": "keystore:LOCAL_PROXY_KEY"})
        with caplog.at_level(logging.DEBUG):
            status, body = call(api.port, "/kiko/v1/backends/loc/test", "POST", {})
        assert status == 200 and body["ok"] is True and body["upstream_models"] == ["m-one", "m-two"]
        assert "LOCAL-KEY-VALUE" not in json.dumps(body) and "LOCAL-KEY-VALUE" not in caplog.text
        assert api.db.get_backend("loc")["status"] == "ok"
        store.delete("LOCAL_PROXY_KEY")
        status, body = call(api.port, "/kiko/v1/backends/loc/test", "POST", {})
        assert body["ok"] is False and body["status"] == "auth_failed"
        assert api.db.get_backend("loc")["status"] == "auth_failed"
    finally:
        up.close()


def test_models_create_update_delete_and_new_fields(api):
    call(api.port, "/kiko/v1/backends", "POST", {"name": "opencode", "from_catalogue": True})
    status, body = call(api.port, "/kiko/v1/models", "POST",
                        {"alias": "pickle", "backend": "opencode", "upstream_model": "big-pickle",
                         "roles": ["REVIEWER"]})
    assert status == 201 and body["enabled"] is False and body["full_id"] == "opencode/big-pickle"
    assert body["profile"] == "FREE" and body["confidential_ok"] is False
    status, body = call(api.port, "/kiko/v1/models", "POST", {"alias": "pickle", "backend": "opencode",
                                                              "upstream_model": "x"})
    assert status == 409
    status, body = call(api.port, "/kiko/v1/models", "POST", {"alias": "a/b", "backend": "opencode",
                                                              "upstream_model": "x"})
    assert status == 400 and body["error"]["code"] == "bad_name"
    status, body = call(api.port, "/kiko/v1/models/pickle", "POST", {"alias": "pickle2", "context_window": 200000})
    assert status == 200 and body["name"] == "pickle2" and body["context_window"] == 200000
    status, body = call(api.port, "/kiko/v1/models")
    by = {m["name"]: m for m in body["models"]}
    assert by["opus"]["backend"] == "claude-comp" and by["opus"]["upstream_model"] == "opus"
    assert by["opus"]["full_id"] == "claude-comp/opus" and by["opus"]["profile"] == "WORK"
    assert set(by["opus"]) >= {"name", "class", "roles", "roles_text", "enabled", "status", "key_ref",
                               "key_present", "key_hint", "alias", "backend_status"}  # old fields kept
    status, body = call(api.port, "/kiko/v1/models/pickle2/delete", "POST", {})
    assert status == 200 and api.db.get_model("pickle2") is None


def test_accounts_get_and_switch(api, caplog):
    status, body = call(api.port, "/kiko/v1/accounts")
    assert status == 200
    (acc,) = body["accounts"]
    assert acc["vendor"] == "anthropic" and acc["active"] == "claude-comp"
    status, body = call(api.port, "/kiko/v1/accounts/anthropic/active", "POST", {"backend": "nvidia"})
    assert status == 400 and body["error"]["code"] == "bad_vendor"
    status, body = call(api.port, "/kiko/v1/accounts/openai/active", "POST", {"backend": "claude-comp"})
    assert status == 400
    call(api.port, "/kiko/v1/backends", "POST", {"name": "claude-personal", "from_catalogue": True})
    status, body = call(api.port, "/kiko/v1/accounts/anthropic/active", "POST", {"backend": "claude-personal"})
    assert status == 409 and body["error"]["code"] == "backend_disabled"
    api.db.update_backend("claude-personal", {"enabled": True})
    with caplog.at_level(logging.INFO, logger="kiko_lite.management"):
        status, body = call(api.port, "/kiko/v1/accounts/anthropic/active", "POST",
                            {"backend": "claude-personal", "source": "tray"})
    assert status == 200 and body == {"vendor": "anthropic", "active": "claude-personal", "previous": "claude-comp"}
    assert "account switch anthropic: claude-comp -> claude-personal (tray)" in caplog.text
    assert api.db.settings()["account.active.anthropic"] == "claude-personal"


def test_start_stop_without_supervisor_and_unmanaged(api):
    status, body = call(api.port, "/kiko/v1/backends/nvidia/start", "POST", {})
    assert status == 409 and body["error"]["code"] == "not_managed"
    status, body = call(api.port, "/kiko/v1/backends/claude-comp/start", "POST", {})
    assert status == 409 and body["error"]["code"] == "no_supervisor"


# ---- supervisor ------------------------------------------------------------------------------------------------

FAKE_CGW = textwrap.dedent(r'''
    import argparse, http.server, json, os, pathlib
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--token-file")
    a = ap.parse_args()
    token = pathlib.Path(a.token_file).read_text().strip()
    pathlib.Path(a.token_file + ".env.json").write_text(json.dumps(dict(os.environ)))
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Authorization") != "Bearer " + token:
                self.send_response(401); self.end_headers(); return
            body = json.dumps({"data": [{"id": "haiku"}, {"id": "sonnet"}, {"id": "opus"}]}).encode()
            self.send_response(200); self.end_headers(); self.wfile.write(body)
        def log_message(self, *x):
            pass
    print("fake cgw on", a.port, flush=True)
    http.server.HTTPServer(("127.0.0.1", a.port), H).serve_forever()
''')


@pytest.fixture
def sup(tmp_path, store, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(ksup, "user_profile_roots", lambda: [tmp_path])
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-reach-the-child")
    script = tmp_path / "fake_cgw.py"
    script.write_text(FAKE_CGW, encoding="utf-8")
    db = Database(home / "kiko.db")
    port = free_port()
    db.create_backend("claude-personal", {**B.catalogue_fields("claude-personal"),
                                          "base_url": f"http://127.0.0.1:{port}/v1", "port": port, "enabled": True},
                      home=home)
    s = ksup.BackendSupervisor(db, home, home / "logs", cgw_script=script, ready_timeout=30)
    yield s, db, home, port
    s.stop_all()


def test_supervisor_start_health_stop_and_child_env(sup):
    s, db, home, port = sup
    info = s.start("claude-personal")
    assert info["running"] and info["pid"]
    b = db.get_backend("claude-personal")
    assert b["status"] == "ok" and b["status_ms"] is not None
    cfg = home / "sessions" / "claude-personal"
    assert cfg.is_dir()
    env = json.loads(Path(str(s.token_file("claude-personal")) + ".env.json").read_text())
    up = {k.upper(): v for k, v in env.items()}
    assert up["CLAUDE_CONFIG_DIR"] == str(cfg.resolve())
    assert "ANTHROPIC_BASE_URL" not in up and "ANTHROPIC_API_KEY" not in up
    token = s.token("claude-personal")
    assert s.key_value("CGW_TOKEN_CLAUDE_PERSONAL") == token and token not in json.dumps(s.info("claude-personal"))
    s.stop("claude-personal")
    assert not s.info("claude-personal")["running"] and db.get_backend("claude-personal")["status"] == "down"
    from kiko_runtime_lib.backend import port_open
    assert not port_open("127.0.0.1", port)


def test_supervisor_adopts_a_port_that_already_answers(sup):
    s, db, home, port = sup
    other = ksup.BackendProcess(s.cgw_script, port, s.token_file("claude-personal"), home / "logs2")
    other.start()
    try:
        info = s.start("claude-personal")
        assert info["adopted"] and not info["running"]
        assert db.get_backend("claude-personal")["status"] == "ok"  # same token file: the check passes
        with pytest.raises(ksup.SupervisorError) as e:
            s.stop("claude-personal")
        assert e.value.code == "not_started_by_kiko"
        assert other.running()  # never stopped by kiko
    finally:
        other.stop()


def test_supervisor_refuses_config_dir_outside_sessions(sup):
    s, db, home, port = sup
    with Database(home / "kiko.db")._write() as con:  # a hand-edited DB value
        con.execute("UPDATE backends SET config_dir=? WHERE name='claude-personal'", (str(home / "elsewhere"),))
    with pytest.raises(ksup.SupervisorError) as e:
        s.start("claude-personal")
    assert e.value.code == "config_dir_not_allowed" and not (home / "elsewhere").exists()


def test_supervisor_refuses_a_home_outside_the_user_profile_on_windows(sup, monkeypatch, tmp_path):
    s, db, home, port = sup
    monkeypatch.setattr(ksup, "user_profile_roots", lambda: [tmp_path / "not-the-home"])
    monkeypatch.setattr(ksup.sys, "platform", "win32")
    with pytest.raises(ksup.SupervisorError) as e:
        s.check_rules(db.get_backend("claude-personal"))
    assert e.value.code == "token_path_not_allowed"


def test_supervisor_missing_script_and_disabled(sup, tmp_path):
    s, db, home, port = sup
    s.cgw_script = tmp_path / "nope.py"
    with pytest.raises(ksup.SupervisorError) as e:
        s.start("claude-personal")
    assert e.value.code == "launcher_missing" and db.get_backend("claude-personal")["status"] == "down"
    db.update_backend("claude-personal", {"enabled": False})
    with pytest.raises(ksup.SupervisorError) as e:
        s.start("claude-personal")
    assert e.value.code == "backend_disabled"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes")
def test_sessions_folder_is_private_on_posix(tmp_path):
    p = tmp_path / "sessions" / "x"
    ksup.make_private_dir(p)
    assert (p.stat().st_mode & 0o777) == 0o700


def test_api_start_stop_through_the_supervisor(api, tmp_path, monkeypatch):
    monkeypatch.setattr(ksup, "user_profile_roots", lambda: [tmp_path])
    script = tmp_path / "fake_cgw.py"
    script.write_text(FAKE_CGW, encoding="utf-8")
    port = free_port()
    api.db.create_backend("claude-personal", {**B.catalogue_fields("claude-personal"), "enabled": True,
                                              "base_url": f"http://127.0.0.1:{port}/v1", "port": port}, home=api.home)
    api.api.supervisor = ksup.BackendSupervisor(api.db, api.home, api.home / "logs", cgw_script=script,
                                                ready_timeout=30)
    try:
        status, body = call(api.port, "/kiko/v1/backends/claude-personal/start", "POST", {})
        assert status == 200 and body["running"] is True
        status, body = call(api.port, "/kiko/v1/backends")
        b = {x["name"]: x for x in body["backends"]}["claude-personal"]
        assert b["pid"] and b["status"] == "ok"
        status, body = call(api.port, "/kiko/v1/backends/claude-personal/test", "POST", {})
        assert body["ok"] is True and body["upstream_models"] == ["haiku", "sonnet", "opus"]
        token = api.api.supervisor.token("claude-personal")
        assert token not in json.dumps(body)
        status, body = call(api.port, "/kiko/v1/backends/claude-personal/stop", "POST", {})
        assert status == 200 and body["running"] is False
        status, body = call(api.port, "/kiko/v1/backends/claude-personal/stop", "POST", {})
        assert status == 409 and body["error"]["code"] == "not_running"
    finally:
        api.api.supervisor.stop_all()
