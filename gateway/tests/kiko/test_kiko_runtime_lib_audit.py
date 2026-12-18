# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""kiko_runtime_lib: the findings of the 2026-11-28 audit, one test (or more) per item, written before the fix.

1 stop() during start()/serve_forever(); 2 logging handlers and file locks after stop; 3 relative paths;
4 env isolation (DB mode env, KIKO_ALLOWED_HOSTS); 5 SIGTERM during the build; 6 backend tree kill after a crash;
7 port validation and port 0; 8 legacy serve reads only the old env; 9 token file; 10 Config.secret and CGW_TOKEN;
11 child env without secrets; 12 default home never inside a Python install.
Offline, same fixture as test_kiko_runtime_lib_server (tmp home, fake keystore, guarded user home and cwd)."""
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import sysconfig
import textwrap
import threading
import time
import types
from pathlib import Path

import pytest

from kiko_runtime_lib import BackendError, Config, ConfigError, Server
from kiko_runtime_lib import backend as kbackend
from kiko_runtime_lib import server as kserver_mod
from tests.kiko.test_kiko_runtime_lib_server import (FAKE_GATEWAY, call, data, free_port,  # noqa: F401
                                                     no_workers, port_open, wait_running)

GW = Path(__file__).resolve().parents[2]


def _wait_state(srv, state, timeout=10.0):
    end = time.monotonic() + timeout
    while srv.health()["status"] != state and time.monotonic() < end:
        time.sleep(0.01)
    return srv.health()["status"] == state


def _stop_in_thread(srv):
    t = threading.Thread(target=srv.stop, kwargs={"timeout": 20}, daemon=True)
    t.start()
    assert _wait_state(srv, "stopping"), srv.health()
    return t


# ---- 1 stop() during start / serve_forever ----

def test_stop_during_build_of_start_is_not_lost(data, monkeypatch):
    srv = Server(Config(home=data, port=0, no_auth=True))
    orig = Server._build
    stopper = []

    def build(self):
        orig(self)
        stopper.append(_stop_in_thread(self))  # before the listener exists

    monkeypatch.setattr(Server, "_build", build)
    with pytest.raises(RuntimeError, match="stopped"):
        srv.start()
    stopper[0].join(10)
    assert not stopper[0].is_alive()
    assert srv.health()["status"] == "stopped" and srv.health()["url"] is None
    assert no_workers() == []


def test_stop_after_bind_before_running_in_start(data, monkeypatch):
    srv = Server(Config(home=data, port=0, no_auth=True))
    orig = kserver_mod.kserver.Server.start
    stopper, ports = [], []

    def start(listener):
        out = orig(listener)
        ports.append(listener.port)
        stopper.append(_stop_in_thread(srv))  # bound and accepting, not "running" yet
        return out

    monkeypatch.setattr(kserver_mod.kserver.Server, "start", start)
    with pytest.raises(RuntimeError, match="stopped"):
        srv.start()
    stopper[0].join(10)
    assert srv.health()["status"] == "stopped" and not port_open(ports[0])
    assert no_workers() == []


def test_shutdown_endpoint_after_bind_before_running(data, monkeypatch):
    srv = Server(Config(home=data, port=0, no_auth=True))
    orig = kserver_mod.kserver.Server.start
    ports = []

    def start(listener):
        out = orig(listener)
        ports.append(listener.port)
        assert call(listener.port, "/kiko/v1/shutdown", method="POST", token=srv.token)[0] == 200
        assert _wait_state(srv, "stopping")
        return out

    monkeypatch.setattr(kserver_mod.kserver.Server, "start", start)
    with pytest.raises(RuntimeError, match="stopped"):
        srv.start()
    assert srv.wait(10) and srv.health()["status"] == "stopped" and not port_open(ports[0])
    assert no_workers() == []


def test_stop_during_build_of_serve_forever(data, monkeypatch):
    srv = Server(Config(home=data, port=0, no_auth=True))
    orig = Server._build
    stopper = []

    def build(self):
        orig(self)
        stopper.append(_stop_in_thread(self))

    monkeypatch.setattr(Server, "_build", build)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive(), "serve_forever kept serving after stop()"
    stopper[0].join(10)
    assert srv.health()["status"] == "stopped" and no_workers() == []


def test_stop_after_bind_before_ready_in_serve_forever(data):
    class Late(Server):
        def _ready(self, listener):
            self.bound_port = listener.port
            self.stopper = _stop_in_thread(self)
            super()._ready(listener)

    srv = Late(Config(home=data, port=0, no_auth=True))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive(), "serve_forever kept serving after stop()"
    srv.stopper.join(10)
    assert srv.health()["status"] == "stopped" and not port_open(srv.bound_port)
    assert no_workers() == []


# ---- 2 logging handlers and file locks ----

def test_stop_removes_its_log_handlers_and_frees_the_home(data, tmp_path):
    home = tmp_path / "loghome"
    home.mkdir()
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    for _ in range(2):  # a second instance in the same process: the routing is set up again, never duplicated
        srv = Server(Config(home=home, port=0, no_auth=True, setup_logging=True)).start()
        owned = sorted(h.get_name() for h in root.handlers if getattr(h, "logstore_owned", False))
        assert owned == ["app", "console"] and (home / "logs.ini").exists()      # written with kiko's defaults
        logging.getLogger("kiko_lite.test").warning("hello-from-the-audit")
        srv.stop()
        assert root.handlers == before and root.level == level
        assert "hello-from-the-audit" in "".join(p.read_text(encoding="utf-8") for p in (home / "logs").glob("kiko-*.log"))
    shutil.rmtree(home)  # Windows: fails while a log file, a lock file or the DB is still open
    assert not home.exists()


def test_two_servers_share_one_log_routing_and_the_last_one_ends_it(data, tmp_path):
    root = logging.getLogger()
    before = list(root.handlers)
    homes = [tmp_path / "h1", tmp_path / "h2"]
    for h in homes:
        h.mkdir()
    one = Server(Config(home=homes[0], port=0, no_auth=True, setup_logging=True)).start()
    two = Server(Config(home=homes[1], port=0, no_auth=True, setup_logging=True)).start()
    one.stop()
    assert any(getattr(h, "logstore_owned", False) for h in root.handlers)       # still in use by the second
    two.stop()
    assert root.handlers == before


# ---- 3 relative paths ----

def test_relative_paths_are_made_absolute(data, tmp_path, monkeypatch):
    work = tmp_path / "work"
    (work / "rel").mkdir(parents=True)
    script = work / "rel" / "fake_gateway.py"
    script.write_text(FAKE_GATEWAY, encoding="utf-8")
    monkeypatch.chdir(work)
    r = Config(home="h", no_auth=True, db_path="d/k.db", claude_cli="rel/fake_gateway.py",
               claude_cli_token_file="t/gw").resolve()
    assert r.home == (work / "h").resolve() and r.home.is_absolute()
    assert r.db_path == (work / "d" / "k.db").resolve()
    assert r.claude_cli == script.resolve() and r.claude_cli_token_file == (work / "t" / "gw").resolve()
    srv = Server(Config(home="h", port=0, no_auth=True, claude_cli="rel/fake_gateway.py",
                        claude_cli_port=free_port())).start()
    try:
        assert srv.health()["backend"]["running"]
    finally:
        srv.stop()
    bp = kbackend.BackendProcess(Path("rel/fake_gateway.py"), 1, Path("t/gw"), Path("logs"))
    cmd = bp.command()
    assert Path(cmd[2]).is_absolute() and Path(cmd[6]).is_absolute()


# ---- 4 isolation ----

def test_db_mode_uses_the_config_env_not_os_environ(data, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_DEFAULT_OPUS_MODEL", "from-os-environ")
    srv = Server(Config.from_env({"ANTHROPIC_DEFAULT_OPUS_MODEL": "from-config"}, home=data, port=0, no_auth=True))
    srv.start()
    try:
        assert srv.app.gateway.resolver.env.get("ANTHROPIC_DEFAULT_OPUS_MODEL") == "from-config"
    finally:
        srv.stop()
    with Server(Config(home=data, port=0, no_auth=True)) as plain:  # no env layer: no env at all
        assert "ANTHROPIC_DEFAULT_OPUS_MODEL" not in plain.app.gateway.resolver.env


def test_allowed_hosts_from_the_config_env_in_both_paths(data, monkeypatch):
    monkeypatch.setenv("KIKO_ALLOWED_HOSTS", "from-os.example")
    env = {"KIKO_ALLOWED_HOSTS": "kiko.example, other.example"}
    with Server(Config.from_env(env, home=data, port=0, no_auth=True)) as srv:
        assert srv._listener._httpd.allowed_hosts == {"kiko.example", "other.example"}
    with Server(Config(home=data, port=0, no_auth=True)) as srv:
        assert srv._listener._httpd.allowed_hosts == frozenset()
    srv = Server(Config.from_env(env, home=data, port=0, no_auth=True))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    wait_running(srv)
    try:
        assert srv._listener._httpd.allowed_hosts == {"kiko.example", "other.example"}
    finally:
        srv.stop()
        t.join(10)


# ---- 5 SIGTERM during the build ----

SIGNAL_CHILD = r'''
import signal, sys
from kiko_runtime_lib import Config, Server
home, script, gw_port = sys.argv[1], sys.argv[2], int(sys.argv[3])
class S(Server):
    def _build(self):
        super()._build()          # the backend runs now
        signal.raise_signal(signal.SIGTERM)
S(Config(home=home, port=0, no_auth=True, claude_cli=script, claude_cli_port=gw_port)).serve_forever()
print("clean exit", flush=True)
'''


def test_sigterm_during_build_tears_down_the_backend(data, tmp_path):
    script = tmp_path / "fake_gateway.py"
    script.write_text(FAKE_GATEWAY, encoding="utf-8")
    child = tmp_path / "child.py"
    child.write_text(SIGNAL_CHILD, encoding="utf-8")
    gw_port = free_port()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(GW), str(GW.parent)]), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, str(child), str(data), str(script), str(gw_port)], env=env,
                       capture_output=True, text=True, timeout=60)
    try:
        assert p.returncode == 0 and "clean exit" in p.stdout, p.stdout + p.stderr
        assert not port_open(gw_port), "the backend child survived"
    finally:
        if port_open(gw_port):  # do not leave the orphan running after a failed test
            _kill_listener(gw_port)


def _kill_listener(port):
    if sys.platform == "win32":
        out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
                subprocess.run(["taskkill", "/PID", parts[4], "/T", "/F"], capture_output=True)


def test_serve_forever_restores_the_signal_handlers(data):
    before = signal.getsignal(signal.SIGINT)
    srv = Server(Config(home=data, port=0, no_auth=True))
    threading.Timer(1.0, srv.request_stop).start()
    srv.serve_forever()  # pytest runs tests in the main thread: the handlers are installed
    assert signal.getsignal(signal.SIGINT) is before


# ---- 6 backend tree after a crash ----

TREE_GATEWAY = FAKE_GATEWAY.replace(
    'print("fake gateway on"',
    'import subprocess, sys, pathlib as _p\n'
    'kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])\n'
    '_p.Path(a.token_file + ".kid").write_text(str(kid.pid))\n'
    'print("fake gateway on"')


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: taskkill /T cannot reach the children of a dead "
                                                    "parent (documented limitation)")
def test_backend_stop_kills_the_children_of_a_crashed_gateway(data, tmp_path):
    script = tmp_path / "tree_gateway.py"
    script.write_text(TREE_GATEWAY, encoding="utf-8")
    bp = kbackend.BackendProcess(script, free_port(), data / "gwtoken", data / "logs")
    bp.start()
    kid = int(Path(str(data / "gwtoken") + ".kid").read_text())
    os.kill(bp.pid, signal.SIGKILL)  # the gateway crashes, its claude child lives on
    bp._proc.wait(5)
    bp.stop()
    end = time.monotonic() + 5
    while time.monotonic() < end:
        try:
            os.kill(kid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        os.kill(kid, signal.SIGKILL)
        pytest.fail("the child of the crashed gateway survived stop()")


# ---- 7 ports ----

@pytest.mark.parametrize("port", [-1, 65536, 10**30])
def test_port_out_of_range_is_a_config_error(data, port):
    with pytest.raises(ConfigError, match="port"):
        Config(home=data, port=port, no_auth=True).resolve()
    with pytest.raises(ConfigError, match="port"):
        Config.from_args(["--home", str(data), "--port", str(port)], env={}).resolve(lookup_master=False)


def test_claude_cli_port_out_of_range_is_a_config_error(data):
    with pytest.raises(ConfigError, match="port"):
        Config(home=data, no_auth=True, claude_cli="x.py", claude_cli_port=70000).resolve()


def test_port_zero_real_port_on_status_page_and_banner(data, capfd):
    with Server(Config(home=data, port=0, no_auth=True, banner=True)) as srv:
        assert call(srv.port, "/kiko/v1/status", token=srv.token)[1].get("port", srv.port) == srv.port
        assert srv._page.port == srv.port and srv._api.port == srv.port
    srv = Server(Config(home=data, port=0, no_auth=True, banner=True))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    wait_running(srv)
    port = srv.port
    srv.stop()
    t.join(10)
    out = capfd.readouterr().out
    assert f"on http://127.0.0.1:{port}" in out and "127.0.0.1:0 " not in out


# ---- 8 legacy ----

def test_legacy_ignores_the_new_env_variables(data, tmp_path):
    legacy = tmp_path / "legacy-dir"
    env = {"KIKO_CONFIG_DIR": str(legacy), "KIKO_LISTEN_PORT": "5999", "KIKO_LISTEN_HOST": "127.0.0.2",
           "KIKO_LOG_LEVEL": "DEBUG", "KIKO_CLAUDE_CLI": "x.py", "KIKO_HOME": str(tmp_path / "h")}
    r = Config.from_env(env, legacy=True).resolve(lookup_master=False)
    assert r.home == legacy.resolve() and r.port == 4000 and r.host == "127.0.0.1"
    assert r.log_level == logging.INFO and r.claude_cli is None


def test_legacy_serve_is_not_moved_by_kiko_listen_port(data, monkeypatch, tmp_path):
    from kiko_lite import cli
    monkeypatch.setenv("KIKO_LISTEN_PORT", "5999")
    monkeypatch.setenv("KIKO_AUTH", "none")
    seen = {}

    def fake_serve(self):
        seen["port"] = self.config.resolve(lookup_master=False).port

    monkeypatch.setattr(Server, "serve_forever", fake_serve)
    args = cli.build_parser().parse_args(["serve"])
    assert args.func(args) == 0
    assert seen["port"] == 4000


def test_legacy_without_env_reads_the_process_config_dir(data, monkeypatch, tmp_path):
    other = tmp_path / "process-config"
    monkeypatch.setenv("KIKO_CONFIG_DIR", str(other))
    assert Config(legacy=True).resolve(lookup_master=False).home == other.resolve()


def test_empty_db_means_unset(data):
    assert Config(home=data, db_path="", no_auth=True).resolve().db_path == data / "kiko.db"


# ---- 9 token file ----

def test_token_file_existing_is_read_and_made_private(data, tmp_path):
    p = tmp_path / "tok"
    p.write_text("abc\n", encoding="utf-8")
    if sys.platform != "win32":
        os.chmod(p, 0o644)
    assert kbackend.read_or_create_token(p) == "abc"
    if sys.platform != "win32":
        assert (p.stat().st_mode & 0o777) == 0o600


def test_token_file_race_keeps_the_winner(data, tmp_path, monkeypatch):
    p = tmp_path / "tok"
    real_open = os.open

    def racing_open(path, flags, mode=0o777):
        if Path(path) == p and not p.exists():  # the other process writes first
            p.write_text("winner\n", encoding="utf-8")
        return real_open(path, flags, mode)

    monkeypatch.setattr(kbackend.os, "open", racing_open)
    assert kbackend.read_or_create_token(p) == "winner"
    assert p.read_text(encoding="utf-8").strip() == "winner"


def test_api_token_in_memory_when_the_home_is_read_only(data, monkeypatch, caplog):
    real_open = os.open

    def deny(path, flags, mode=0o777):
        if Path(path).name == "api-token" and flags & os.O_CREAT:
            raise PermissionError(13, "read-only")
        return real_open(path, flags, mode)

    monkeypatch.setattr(kbackend.os, "open", deny)
    with caplog.at_level(logging.WARNING):
        with Server(Config(home=data, port=0, no_auth=True, models={})) as srv:
            assert srv.token and len(srv.token) == 64
    assert "in memory" in caplog.text


def test_popen_failure_closes_the_log_and_raises_backend_error(data, tmp_path):
    script = tmp_path / "fake_gateway.py"
    script.write_text(FAKE_GATEWAY, encoding="utf-8")
    bp = kbackend.BackendProcess(script, free_port(), data / "gwtoken", data / "logs",
                                 python=str(tmp_path / "no-such-python.exe"))
    with pytest.raises(BackendError, match="could not start"):
        bp.start()
    assert bp._log is None


# ---- 10 Config.secret keeps CGW_TOKEN ----

def test_config_secret_still_answers_cgw_token_from_the_backend(data, tmp_path):
    script = tmp_path / "fake_gateway.py"
    script.write_text(FAKE_GATEWAY, encoding="utf-8")
    srv = Server(Config(home=data, port=0, no_auth=True, claude_cli=script, claude_cli_port=free_port(),
                        secret={"CGW_TOKEN": "wrong", "OTHER": "o"}.get)).start()
    try:
        token = (data / "gwtoken").read_text(encoding="utf-8").strip()
        assert srv.app.gateway._secret("CGW_TOKEN") == token
        assert srv.app.gateway._secret("OTHER") == "o"
    finally:
        srv.stop()


# ---- 11 child env ----

def test_child_env_drops_secrets_and_keeps_what_claude_needs(data, monkeypatch):
    for k, v in {"MASTER_KEY": "m", "OPENAI_API_KEY": "o", "ANTHROPIC_API_KEY": "a", "KIKO_API_TOKEN": "t",
                 "KIKO_FOO_7_API_KEY": "f", "CGW_TOKEN": "c", "CLAUDE_CONFIG_DIR": "/c", "PATH": os.environ["PATH"],
                 "SOME_PLAIN": "p"}.items():
        monkeypatch.setenv(k, v)
    env = kbackend.child_env()
    for gone in ("MASTER_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "KIKO_API_TOKEN", "KIKO_FOO_7_API_KEY",
                 "CGW_TOKEN"):
        assert gone not in {k.upper() for k in env}, gone
    # v13: CLAUDE_CONFIG_DIR is never inherited; kiko sets it from the backend's config_dir
    assert "CLAUDE_CONFIG_DIR" not in env and env.get("SOME_PLAIN") == "p"
    assert kbackend.child_env(config_dir="/c")["CLAUDE_CONFIG_DIR"] == "/c"
    assert "PATH" in {k.upper() for k in env}


def test_backend_child_does_not_inherit_master_key(data, tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_KEY", "very-secret-master")
    script = tmp_path / "env_gateway.py"
    script.write_text(FAKE_GATEWAY.replace('print("fake gateway on"',
                                           'import os\nprint("MASTER=" + os.environ.get("MASTER_KEY", "-"))\n'
                                           'print("fake gateway on"'), encoding="utf-8")
    bp = kbackend.BackendProcess(script, free_port(), data / "gwtoken", data / "logs")
    bp.start()
    bp.stop()
    log = (data / "logs" / "claude-cli-gateway.log").read_text(encoding="utf-8")
    assert "MASTER=-" in log and "very-secret-master" not in log


# ---- 12 default home not in a Python install ----

def test_default_home_refused_inside_site_packages(data, monkeypatch):
    purelib = Path(sysconfig.get_paths()["purelib"])
    fake_main = types.ModuleType("__main__")
    fake_main.__file__ = str(purelib / "pytest" / "__main__.py")
    monkeypatch.setitem(sys.modules, "__main__", fake_main)
    with pytest.raises(ConfigError, match="KIKO_HOME"):
        Config().resolve(lookup_master=False)


def test_default_home_next_to_an_app_script(data, monkeypatch, tmp_path):
    fake_main = types.ModuleType("__main__")
    fake_main.__file__ = str(tmp_path / "myapp" / "app.py")
    monkeypatch.setitem(sys.modules, "__main__", fake_main)
    assert Config().resolve(lookup_master=False).home == (tmp_path / "myapp" / "data").resolve()


def test_default_home_allowed_next_to_an_embedded_python(data, monkeypatch):
    fake_main = types.ModuleType("__main__")  # portable app: app.py beside python.exe (sys.prefix)
    fake_main.__file__ = str(Path(sys.prefix) / "app.py")
    monkeypatch.setitem(sys.modules, "__main__", fake_main)
    assert Config().resolve(lookup_master=False).home == (Path(sys.prefix) / "data").resolve()


def test_second_signal_during_the_teardown_does_not_abort_it(data):
    class S(Server):
        def _build(self):
            super()._build()
            signal.raise_signal(signal.SIGINT)  # first: stop after the build

        def _teardown(self):
            signal.raise_signal(signal.SIGINT)  # second, while tearing down: must be ignored
            super()._teardown()

    srv = S(Config(home=data, port=0, no_auth=True))
    srv.serve_forever()  # main thread: the early handlers are installed
    assert srv.health()["status"] == "stopped" and srv.wait(0) and no_workers() == []
