# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Schema v13 (docs/design/2026-11-28-backends-and-routing.md sec. 1): the migration from a REAL v12 file
(``data/kiko-v12.sql``, dumped from a DB the v12 code wrote), idempotence, the v12 code opening a v13 file, and the
backends / v13 model CRUD rules of the DB layer."""
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from kiko_lite import backends as B
from kiko_lite.db import SCHEMA_VERSION, Database
from kiko_lite.resolver import map_row

DATA = Path(__file__).resolve().parent / "data"


def v12_file(tmp_path):
    path = tmp_path / "kiko.db"
    con = sqlite3.connect(path)
    con.executescript((DATA / "kiko-v12.sql").read_text(encoding="utf-8"))
    con.execute("PRAGMA user_version=12")
    con.commit()
    con.close()
    return path


def raw(path, sql, params=()):
    con = sqlite3.connect(path)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


@pytest.fixture
def migrated(tmp_path):
    path = v12_file(tmp_path)
    before = {r[0]: r[1:] for r in raw(path, "SELECT alias, provider, api_base, api_key_env, enabled, model_class,"
                                             " priority FROM models")}
    return Database(path), path, before


def test_schema_version_is_13():
    assert SCHEMA_VERSION == 13


def test_cgw_rows_become_claude_comp_with_aliases_unchanged(migrated):
    db, path, _ = migrated
    assert db.schema_version() == 13
    for alias in ("haiku", "sonnet", "opus"):
        m = db.get_model(alias)
        assert (m["backend"], m["upstream_model"]) == ("claude-comp", alias)
    b = db.get_backend("claude-comp")
    assert (b["kind"], b["vendor"], b["managed"], b["launcher"], b["port"], b["config_dir"], b["key_ref"],
            b["profile"], b["allow_env_keys"]) == ("cli_gateway", "anthropic", 1, "cgw", 4100, None, "env:CGW_TOKEN",
                                                   "WORK", 1)
    assert db.settings()["account.active.anthropic"] == "claude-comp"
    assert db.get_backend("cgw") is None  # the cgw providers row is claude-comp, not a second backend


def test_providers_become_backends_and_free_only_for_the_allowlist(migrated):
    db, _, _ = migrated
    profiles = {b["name"]: b["profile"] for b in db.list_backends()}
    assert profiles["nvidia"] == profiles["groq"] == profiles["gemini"] == "FREE"
    assert profiles["mistral"] is None and profiles["acme"] is None and profiles["openai"] is None
    assert profiles["dashscope"] is None and profiles["custom-other-example-org"] is None
    assert db.get_model("flash")["backend"] == "gemini"  # google/ prefix -> the gemini backend
    assert "REVIEWER" in db.get_model("nemotron-ultra")["roles"] and "REVIEWER" in db.get_model("kimi")["roles"]
    assert "REVIEWER" not in db.get_model("mistral-large")["roles"]
    assert db.get_model("nemotron-ultra")["upstream_model"] == "nvidia/nemotron-3-ultra-55b"
    assert db.get_model("acme-m1")["backend"] == "acme" and db.get_model("acme-m1")["upstream_model"] == "m1"
    assert db.get_model("other")["backend"] == "custom-other-example-org"
    assert db.get_model("broken")["backend"] is None  # unmappable: legacy path (doctor no_backend)
    assert "REVIEWER" in db.class_names()


def test_legacy_columns_unchanged_and_record_written(migrated):
    db, path, before = migrated
    after = {r[0]: r[1:] for r in raw(path, "SELECT alias, provider, api_base, api_key_env, enabled, model_class,"
                                            " priority FROM models")}
    assert after == before
    rec = json.loads(db.settings()["migration.v13.backends"])
    assert {"backend": "claude-comp", "kind": "cli_gateway", "profile": "WORK", "from": "cgw rows"} in rec["backends"]
    assert {"alias": "opus", "backend": "claude-comp", "upstream_model": "opus"} in rec["models"]
    assert "cgw" in rec["skipped_providers"] and rec["class"] == "REVIEWER"
    assert raw(path, "SELECT COUNT(*) FROM providers")[0][0] == 8  # the providers table stays (frozen)


def test_migration_is_idempotent(migrated):
    db, path, _ = migrated
    snap = (db.list_backends(), db.models(), db.settings())
    again = Database(path)
    assert (again.list_backends(), again.models(), again.settings()) == snap
    con = sqlite3.connect(path)  # a second run of the v13 step (user_version reset by hand) adds nothing
    con.execute("PRAGMA user_version=12")
    con.commit()
    con.close()
    third = Database(path)
    assert [b["name"] for b in third.list_backends()] == [b["name"] for b in snap[0]]
    assert [(m["alias"], m["backend"]) for m in third.models()] == [(m["alias"], m["backend"]) for m in snap[1]]


def test_v12_code_still_opens_a_v13_file(migrated):
    db, path, before = migrated
    spec = importlib.util.spec_from_file_location("kiko_lite._db_v12_frozen", DATA / "kiko_lite_db_v12.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.SCHEMA_VERSION == 12
    old = mod.Database(path)  # user_version 13 >= 12: no migration, no write
    assert raw(path, "PRAGMA user_version")[0][0] == 13
    rows = {r["alias"]: r for r in old.models()}
    assert set(rows) == set(before)
    custom = frozenset(p["name"] for p in old.list_providers() if p["name"] in ("cgw", "acme"))
    m = map_row(rows["opus"], custom)  # served by its (still filled) legacy columns
    assert (m.provider, m.model_id, m.entry["base_url"]) == ("custom", "opus", "http://127.0.0.1:4100/v1")
    old.upsert_model("added-by-v12", "nvidia/x", "NVIDIA_API_KEY", None, "SONNET", 1)
    assert Database(path).get_model("added-by-v12")["backend"] is None  # v13 sees it as a legacy row


def test_fresh_db_gets_backends_for_the_seeded_providers(tmp_path):
    db = Database(tmp_path / "new.db")
    names = {b["name"] for b in db.list_backends()}
    assert {"gemini", "nvidia", "openai", "groq", "dashscope", "mistral"} <= names
    assert "claude-comp" not in names and "account.active.anthropic" not in db.settings()


def test_kiko_chain_init_rows_map_to_claude_comp(tmp_path):
    """tools/win/kiko_chain.py --init: add-provider cgw + add-model --provider cgw/<alias> (unchanged)."""
    db = Database(tmp_path / "chain.db")
    db.set_provider("cgw", "http://127.0.0.1:4100/v1", "CGW_TOKEN")
    for alias, cls in (("haiku", "HAIKU"), ("sonnet", "SONNET"), ("opus", "OPUS")):
        db.upsert_model(alias, f"cgw/{alias}", "CGW_TOKEN", "http://127.0.0.1:4100/v1", cls, 100, 0, 0, 0)
    assert [(m["alias"], m["backend"], m["upstream_model"]) for m in db.models() if m["backend"] == "claude-comp"]
    assert db.get_model("opus")["backend"] == "claude-comp" and db.get_model("opus")["alias"] == "opus"
    assert db.settings()["account.active.anthropic"] == "claude-comp"
    db.upsert_model("opus", "cgw/opus", "CGW_TOKEN", "http://127.0.0.1:4100/v1", "OPUS", 100, 0, 0, 0)  # repeat
    assert len([b for b in db.list_backends() if b["name"] == "claude-comp"]) == 1


# ---- backends CRUD ----------------------------------------------------------------------------------------------

def test_backend_rules(tmp_path):
    db = Database(tmp_path / "b.db")
    home = tmp_path / "home"
    db.create_backend("opencode", B.catalogue_fields("opencode"))
    b = db.get_backend("opencode")
    assert (b["confidential_ok"], b["profile"], b["key_ref"], b["base_url"]) == (
        0, "FREE", "/free/OPENCODE_API_KEY", "https://opencode.ai/inference/openai/v1")
    for name, fields, code in [
        ("Bad_Name", {"kind": "openai_compat", "base_url": "https://x.test/v1"}, "bad_name"),
        ("nvidia", {"kind": "openai_compat", "base_url": "https://x.test/v1"}, "bad_name"),
        ("x1", {"kind": "openai_compat", "base_url": "http://x.test/v1"}, "bad_url"),
        ("x1", {"kind": "local_proxy", "base_url": "http://example.org:8080/v1"}, "bad_url"),
        ("x1", {"kind": "openai_compat", "base_url": "https://x.test/v1", "profile": "WORK",
                "confidential_ok": False}, "not_confidential"),
        ("x1", {"kind": "openai_compat", "base_url": "https://x.test/v1", "profile": "FREE",
                "key_ref": "X_API_KEY"}, "key_source_not_allowed"),
        ("x1", {"kind": "openai_compat", "base_url": "https://x.test/v1", "profile": "FREE",
                "key_ref": "/work/X_API_KEY"}, "key_profile_mismatch"),
        ("x1", {"kind": "cli_gateway", "base_url": "http://127.0.0.1:4111/v1", "managed": True, "launcher": "sh",
                "port": 4111}, "bad_launcher"),
        ("x1", {"kind": "cli_gateway", "base_url": "http://127.0.0.1:4111/v1", "managed": True, "launcher": "cgw",
                "port": 4111, "config_dir": str(tmp_path / "elsewhere")}, "config_dir_not_allowed"),
        ("opencode", {"kind": "openai_compat", "base_url": "https://x.test/v1"}, "exists"),
    ]:
        with pytest.raises(B.BackendRuleError) as e:
            db.create_backend(name, fields, home=home)
        assert e.value.code == code, (name, fields)
    db.create_backend("x1", {"kind": "openai_compat", "base_url": "https://x.test/v1", "profile": "FREE",
                             "key_ref": "X_API_KEY", "allow_env_keys": True})
    ok = db.create_backend("claude-personal", B.catalogue_fields("claude-personal"), home=home)
    assert ok["config_dir"] == str(home / "sessions" / "claude-personal") and ok["enabled"] == 0
    with pytest.raises(B.BackendRuleError, match="renamed"):
        db.update_backend("x1", {"name": "x2"})


def test_backend_update_rewrites_legacy_columns_and_delete_rules(tmp_path):
    db = Database(tmp_path / "b.db")
    db.create_backend("acme", {"kind": "openai_compat", "base_url": "https://a.test/v1", "key_ref": "ACME_KEY"})
    db.create_model("acme-m1", "acme", "m1", roles=["SONNET"])
    m = db.get_model("acme-m1")
    assert (m["provider"], m["api_base"], m["api_key_env"], m["key_ref"], m["enabled"]) == (
        "openai/m1", "https://a.test/v1", "ACME_KEY", None, 0)
    db.update_backend("acme", {"base_url": "https://b.test/v1"})
    assert db.get_model("acme-m1")["api_base"] == "https://b.test/v1"
    with pytest.raises(B.BackendRuleError) as e:
        db.delete_backend("acme")
    assert e.value.code == "in_use"
    assert db.delete_backend("acme", disable_models=True)
    m = db.get_model("acme-m1")
    assert m["backend"] is None and m["enabled"] == 0


def test_v13_model_create_update_rename(tmp_path):
    db = Database(tmp_path / "m.db")
    db.create_backend("opencode", B.catalogue_fields("opencode"))
    db.create_model("deepseek-flash", "opencode", "deepseek-v4.1-flash-free", roles=["REVIEWER"])
    m = db.get_model("deepseek-flash")
    assert (m["backend"], m["upstream_model"], m["api_key_env"], m["enabled"]) == (
        "opencode", "deepseek-v4.1-flash-free", "OPENCODE_API_KEY", 0)
    with pytest.raises(B.BackendRuleError) as e:
        db.create_model("bad/alias", "opencode", "x")
    assert e.value.code == "bad_name"
    with pytest.raises(B.BackendRuleError) as e:
        db.create_model("k2", "opencode", "x", key_ref="OPENCODE_API_KEY")  # FREE backend, env keys off
    assert e.value.code == "key_source_not_allowed"
    with pytest.raises(B.BackendRuleError) as e:
        db.create_model("k3", "nope", "x")
    assert e.value.code == "unknown_backend"
    db.set_enabled("deepseek-flash", True)
    assert db.update_model("deepseek-flash", {"alias": "ds-flash"}) == "ds-flash"
    assert db.get_model("deepseek-flash") is None and db.get_model("ds-flash")["roles"] == ["REVIEWER"]
    assert db.get_model("ds-flash")["enabled"] == 1  # a rename keeps it enabled
    db.update_model("ds-flash", {"upstream_model": "big-pickle"})
    m = db.get_model("ds-flash")
    assert m["upstream_model"] == "big-pickle" and m["provider"] == "openai/big-pickle" and m["enabled"] == 0
    db.update_model("ds-flash", {"key_ref": "/free/OTHER_KEY"})
    m = db.get_model("ds-flash")
    assert m["key_ref"] == "/free/OTHER_KEY" and m["api_key_env"] == "OTHER_KEY"  # api_key_env = the bare NAME
    with pytest.raises(B.BackendRuleError):
        db.update_model("ds-flash", {"enabled": True})


def test_set_key_ref_m4_rules(tmp_path):
    db = Database(tmp_path / "k.db")
    db.upsert_model("nem", "nvidia/x", "NVIDIA_API_KEY", None, "SONNET", 1)
    assert db.get_model("nem")["backend"] == "nvidia"
    db.update_backend("nvidia", {"profile": "FREE", "allow_env_keys": False, "key_ref": "/free/NVIDIA_API_KEY"})
    with pytest.raises(B.BackendRuleError) as e:
        db.set_key_ref("nem", "/work/NVIDIA_API_KEY")
    assert e.value.code == "key_profile_mismatch"
    with pytest.raises(B.BackendRuleError) as e:
        db.set_key_ref("nem", "env:NVIDIA_API_KEY")
    assert e.value.code == "key_source_not_allowed"
    assert db.set_key_ref("nem", "/free/NVIDIA_API_KEY")
    m = db.get_model("nem")
    assert (m["key_ref"], m["api_key_env"]) == ("/free/NVIDIA_API_KEY", "NVIDIA_API_KEY")
    db.upsert_model("nem", "nvidia/x", "NVIDIA_API_KEY", None, "SONNET", 1, key_ref="/free/NVIDIA_API_KEY")
    assert db.get_model("nem")["api_key_env"] == "NVIDIA_API_KEY"


def test_legacy_columns_helper():
    assert B.legacy_columns({"kind": "provider", "provider_type": "nvidia", "base_url": "x"}, "a/b") == (
        "nvidia/a/b", None)
    assert B.legacy_columns({"kind": "provider", "provider_type": "openai", "base_url": "https://p.test/v1"},
                            "gpt-5") == ("openai/gpt-5", "https://p.test/v1")
    assert B.legacy_columns({"kind": "cli_gateway", "base_url": "http://127.0.0.1:4101/v1"}, "opus") == (
        "openai/opus", "http://127.0.0.1:4101/v1")
    m = map_row({"provider": "openai/opus", "api_base": "http://127.0.0.1:4101/v1", "api_key_env": "K"})
    assert (m.provider, m.model_id) == ("custom", "opus")  # v12 / kiko-full route it the same way
