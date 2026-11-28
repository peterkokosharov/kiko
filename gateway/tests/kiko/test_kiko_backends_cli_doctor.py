# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""v13 doctor codes and CLI commands (backends, add-backend, account, account-launchers, add-model --backend)."""
import pytest
from kikolib import factory

from kiko_lite import backends as B
from kiko_lite import cli, doctor
from kiko_lite.db import Database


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


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()
    factory.register("keystore", "fake-doc", probe=lambda: (True, "test"), load=lambda: s, priority=1)
    monkeypatch.setenv("KIKO_KEYSTORE_IMPL", "fake-doc")
    return s


def codes(rep, model=None):
    return {p["code"] for p in rep["problems"] if model is None or p["model"] == model}


def test_doctor_v13_codes(tmp_path, store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_DEFAULT_OPUS_MODEL", "x")
    db = Database(tmp_path / "kiko.db")
    db.upsert_model("nem", "nvidia/x", "NVIDIA_API_KEY", None, "SONNET", 1)
    db.upsert_model("mis", "mistral/m", "MISTRAL_API_KEY", None, "SONNET", 1)
    db.set_key_ref("nem", "/free/NVIDIA_API_KEY")
    store.set("NVIDIA_API_KEY", "nvapi-legacy-target-value-000000")  # only the old target has it
    db.set_backend_status("mistral", "down", "connection refused")
    db.create_backend("work-gw", {"kind": "openai_compat", "base_url": "https://w.test/v1", "profile": "WORK",
                                  "key_ref": "/work/W_KEY"})
    db.create_model("w1", "work-gw", "m", roles=["SONNET"])
    db.update_model("w1", {"confidential_ok": False})
    rep = doctor.report(db)
    assert "key_legacy_target" in codes(rep, "nem")
    assert "backend_down" in codes(rep, "mis")
    assert "not_confidential" in codes(rep, "w1")
    assert "profile_unset" in codes(rep, "backend:mistral")
    assert "env_default_ignored" in codes(rep, "env")
    with Database(tmp_path / "kiko.db")._write() as con:  # a hand-edited mismatch
        con.execute("UPDATE models SET key_ref='/work/NVIDIA_API_KEY' WHERE alias='nem'")
    assert "key_profile_mismatch" in codes(doctor.report(db), "nem")
    assert "nvapi-legacy" not in str(rep)


def run(tmp_path, *argv):
    return cli.main(["--help"] if not argv else [argv[0], "--db", str(tmp_path / "data" / "kiko.db"), *argv[1:]])


def test_cli_backends_account_and_add_model(tmp_path, store, capsys):
    db = Database(tmp_path / "data" / "kiko.db")
    db.set_provider("cgw", "http://127.0.0.1:4100/v1", "CGW_TOKEN")
    db.upsert_model("opus", "cgw/opus", "CGW_TOKEN", "http://127.0.0.1:4100/v1", "OPUS", 100)
    assert run(tmp_path, "add-backend", "claude-personal", "--from-catalogue") == 0
    b = db.get_backend("claude-personal")
    assert b["config_dir"] == str((tmp_path / "data").resolve() / "sessions" / "claude-personal")
    assert run(tmp_path, "account", "anthropic", "claude-personal") == 2  # disabled until the login
    assert run(tmp_path, "add-backend", "claude-personal", "--enabled", "1") == 0
    assert run(tmp_path, "account", "anthropic", "claude-personal") == 0
    assert db.settings()["account.active.anthropic"] == "claude-personal"
    assert "account switch anthropic: claude-comp -> claude-personal (cli)" in capsys.readouterr().out
    assert run(tmp_path, "account", "anthropic", "nvidia") == 2
    assert run(tmp_path, "add-model", "opus-personal", "--backend", "claude-personal", "--upstream", "opus",
               "--role", "OPUS") == 0
    m = db.get_model("opus-personal")
    assert (m["backend"], m["upstream_model"], m["enabled"]) == ("claude-personal", "opus", 1)
    assert run(tmp_path, "add-model", "x", "--backend", "claude-personal") == 2
    assert run(tmp_path, "backends") == 0
    out = capsys.readouterr().out
    assert "claude-personal" in out and "PERSONAL" in out
    assert run(tmp_path, "account-launchers", "--dir", str(tmp_path / "bin")) == 0
    assert (tmp_path / "bin" / "claude-personal.cmd").is_file() and (tmp_path / "bin" / "claude-personal").is_file()


def test_cli_move_keys(tmp_path, store, capsys):
    db = Database(tmp_path / "data" / "kiko.db")
    db.upsert_model("nem", "nvidia/x", "NVIDIA_API_KEY", None, "SONNET", 1)
    db.set_key_ref("nem", "/free/NVIDIA_API_KEY")
    store.set("NVIDIA_API_KEY", "nvapi-legacy-target-value-000000")
    assert run(tmp_path, "move-keys") == 0
    out = capsys.readouterr().out
    assert "/free/NVIDIA_API_KEY: moved" in out and "nvapi-legacy" not in out
    assert store.get("FREE/NVIDIA_API_KEY") and store.get("NVIDIA_API_KEY") is None
