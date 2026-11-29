# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Schema v11 (key_ref + last ping), key references, ping / key_ref / export / import / doctor routes, the exchange
library (kiko XML, kiko YAML, LiteLLM proxy config) and the doctor report
(docs/design/2026-11-28-kiko-models-keys-ping-exchange.md).

Offline: temp DB files only, the OS keystore is replaced by a dict, pings are stubs. No key value may appear in any
response, export or log line."""
import http.client
import json
import logging
import sqlite3
import time

import pytest

from kiko_lite import catalog_xml, cli, doctor, exchange, keys, management
from kiko_lite import db as kdb
from kiko_lite.resolver import build_db_app
from kikolib import server
from kiko_lite import yaml_lite

TOKEN = "management-token-abcdef123456"
AUTH = {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN}
# Values that must never leave the process (only their last 4 characters as the hint).
GEMINI_VALUE = "gem-value-SECRET-0001-WXYZ"
STORE_VALUE = "store-value-SECRET-0002-QRST"
STORE: dict = {}


@pytest.fixture(autouse=True)
def fake_keystore(monkeypatch):
    """The OS keystore is a dict here; the real one (and the host's env keys) never answer."""
    STORE.clear()
    monkeypatch.setattr(keys.keystore, "get_secret", lambda name, env=None: STORE.get(name))
    for name in ("GEMINI_API_KEY", "NVIDIA_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY",
                 "CGW_TOKEN", "DASHSCOPE_API_KEY", "ACME_KEY"):
        monkeypatch.delenv(name, raising=False)


def fill(d):
    d.upsert_model("fast", "gemini/gemini-flash-lite-latest", "GEMINI_API_KEY", model_class="HAIKU", status="ok",
                   roles=["HAIKU", "TUTOR"], price_in=0.3, price_out=2.5, price_cache=0.03,
                   context_window=1_048_576, max_output=65_536, display_name="Gemini Flash-Lite")
    d.upsert_model("ultra", "nvidia/nvidia/nemotron-3-ultra-550b-a55b", "NVIDIA_API_KEY", model_class="OPUS",
                   priority=50, context_window=1_000_000, max_output=65_536, status="ok", thinking="off",
                   timeout=600, toolshim="on")
    d.upsert_model("codestral", "mistral/codestral-latest", "MISTRAL_API_KEY", model_class="CODER",
                   price_in=0.3, price_out=0.9, status="unknown")
    d.upsert_model("local", "acme/m1", "ACME_KEY", "http://127.0.0.1:4100/v1", "OPUS", priority=70,
                   status="ok")
    d.upsert_model("off", "gemini/gemini-x", "GEMINI_API_KEY", model_class="SONNET", enabled=False)


def mkdb(tmp_path, name="kiko.db"):
    d = kdb.Database(tmp_path / name)
    d.set_provider("acme", "http://127.0.0.1:4100/v1", "ACME_KEY")
    fill(d)
    return d


# ---- 1. schema v11 --------------------------------------------------------------------------------------------

def make_v10(path):
    """A real v10 file: built by today's code path, then the v11 columns dropped and user_version set to 10."""
    d = kdb.Database(path)
    d.set_provider("acme", "http://127.0.0.1:4100/v1", "ACME_KEY")
    fill(d)
    con = sqlite3.connect(path)
    con.execute("UPDATE models SET api_key_env='sk-legacyVALUE1234567890abcdefXYZ' WHERE alias='off'")
    for col in ("key_ref", "last_ping_at", "last_ping_ok", "last_ping_ms", "last_ping_error"):
        con.execute(f"ALTER TABLE models DROP COLUMN {col}")
    con.execute("PRAGMA user_version=10")
    con.commit()
    con.close()


def test_schema_v11_migrates_a_v10_file_without_data_loss(tmp_path):
    p = tmp_path / "kiko.db"
    make_v10(p)
    before = {r["alias"]: r for r in kdb.Database(p, readonly=True).models()}
    d = kdb.Database(p)
    assert d.schema_version() == kdb.SCHEMA_VERSION >= 11
    rows = {r["alias"]: r for r in d.models()}
    assert set(rows) == set(before)
    for alias, old in before.items():
        for k, v in old.items():
            assert rows[alias][k] == v, (alias, k)
        assert rows[alias]["last_ping_at"] is None and rows[alias]["last_ping_ok"] is None
    # today's resolution written down: the key NAME; a broken (value-shaped) name keeps NULL
    assert rows["fast"]["key_ref"] == "GEMINI_API_KEY"
    assert rows["local"]["key_ref"] == "ACME_KEY"
    assert rows["off"]["key_ref"] is None
    kdb.Database(p)  # a second open changes nothing
    assert {r["alias"]: r["key_ref"] for r in kdb.Database(p).models()} == {a: r["key_ref"] for a, r in rows.items()}


def test_db_key_ref_and_ping_store(tmp_path):
    d = mkdb(tmp_path)
    assert d.get_model("fast")["key_ref"] == "GEMINI_API_KEY"  # a new row starts with its key NAME
    assert d.set_key_ref("fast", "keystore:GOOGLE_API_KEY") is True
    row = d.get_model("fast")
    assert row["key_ref"] == "keystore:GOOGLE_API_KEY" and row["api_key_env"] == "GOOGLE_API_KEY"
    assert d.set_key_ref("nope", "env:X_KEY") is False
    with pytest.raises(ValueError):
        d.set_key_ref("fast", "sk-abcdefghijklmnopqrstuvwxyz123456")
    assert d.record_ping("fast", True, 412, None, ts="2026-11-28T10:00:00+00:00")
    row = d.get_model("fast")
    assert (row["last_ping_ok"], row["last_ping_ms"], row["last_ping_error"]) == (1, 412, None)
    assert d.record_ping("fast", False, 40000, "no answer")
    row = d.get_model("fast")
    assert (row["last_ping_ok"], row["last_ping_ms"], row["last_ping_error"]) == (0, 40000, "no answer")
    assert row["last_ping_at"] > "2026-11-28T10:00:00+00:00"
    # an upsert keeps the ref unless it names one; a changed key NAME makes a stale ref fall back to the name
    d.upsert_model("fast", "gemini/gemini-flash-lite-latest", "GOOGLE_API_KEY", model_class="HAIKU")
    assert d.get_model("fast")["key_ref"] == "keystore:GOOGLE_API_KEY"
    d.upsert_model("fast", "gemini/gemini-flash-lite-latest", "GEMINI_API_KEY", model_class="HAIKU")
    assert keys.effective_key_ref(d.get_model("fast")) == "GEMINI_API_KEY"


# ---- 2. key references ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,want", [
    ("GEMINI_API_KEY", (None, None, "GEMINI_API_KEY")),
    ("env:OPENAI_API_KEY", ("env", None, "OPENAI_API_KEY")),
    ("keystore:anthropic_key", ("keystore", None, "anthropic_key")),
    (" dotenv:X_KEY ", ("dotenv", None, "X_KEY")),
    ("/free/NVIDIA_API_KEY", ("keystore", "free", "NVIDIA_API_KEY")),  # v13: profile paths (triples)
    ("keystore:/WORK/OPENAI_API_KEY", ("keystore", "work", "OPENAI_API_KEY")),
])
def test_key_ref_forms(text, want):
    assert keys.parse_key_ref(text) == want


@pytest.mark.parametrize("bad", ["", "env:", "vault:X", "kiko/anthropic", "has space", "env:1ABC", "/home/X",
                                 "/free/", "/free/a/b", "env:/free/X", "/free/sk-abcdefghijklmnopqrstuvwxyz123456",
                                 "sk-abcdefghijklmnopqrstuvwxyz123456", "keystore:" + "A" * 65])
def test_key_ref_refused(bad):
    with pytest.raises(ValueError):
        keys.parse_key_ref(bad)


def test_key_status_honours_the_source_and_gives_only_a_hint(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_VALUE)
    STORE["NVIDIA_API_KEY"] = STORE_VALUE
    STORE["SHORT_KEY"] = "abc123"
    env_file = {"DOT_KEY": "dot-value-SECRET-0003-LMNO"}
    st = keys.key_status("GEMINI_API_KEY", env_file)
    assert st == {"present": True, "source": "env", "hint": "WXYZ", "no_answer": False, "legacy": False}
    assert keys.key_status("keystore:NVIDIA_API_KEY", env_file)["hint"] == "QRST"
    assert keys.key_status("keystore:GEMINI_API_KEY", env_file)["present"] is False  # it is in env, not the store
    assert keys.key_status("env:NVIDIA_API_KEY", env_file)["present"] is False
    assert keys.key_status("dotenv:DOT_KEY", env_file)["source"] == "dotenv"
    assert keys.key_status("SHORT_KEY", env_file) == {"present": True, "source": "store", "hint": None,
                                                     "no_answer": False, "legacy": False}
    assert keys.key_status("MISSING_KEY", env_file)["present"] is False


# ---- 3. management API ------------------------------------------------------------------------------------------

def _call(srv, path, method="GET", body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=20)
    try:
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        c.request(method, path, body=data, headers=AUTH if headers is None else headers)
        r = c.getresponse()
        raw = r.read()
        ctype = r.getheader("Content-Type") or ""
        return r.status, (json.loads(raw) if "json" in ctype else raw)
    finally:
        c.close()


@pytest.fixture
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_VALUE)
    STORE["NVIDIA_API_KEY"] = STORE_VALUE
    db = mkdb(tmp_path)
    app = build_db_app(db, None, secret=lambda n: None, auth=False)
    api = management.install(app, db, tmp_path / "kiko.db", 4000, token=TOKEN)
    calls = []

    def pinger(alias, timeout=None):
        calls.append(alias)
        time.sleep(0.01)
        return (alias != "codestral"), ("answered" if alias != "codestral" else "no answer key=" + GEMINI_VALUE)

    api.pinger = pinger
    api.capped = lambda: None
    api.calls = calls
    s = server.Server(app, port=0).start()
    yield s, api
    s.stop()


NEW_ROUTES = [("GET", "/kiko/v1/export?format=xml"), ("POST", "/kiko/v1/import?format=xml"),
              ("GET", "/kiko/v1/doctor"), ("POST", "/kiko/v1/models/fast/ping"),
              ("POST", "/kiko/v1/models/fast/key_ref")]


@pytest.mark.parametrize("method,path", NEW_ROUTES)
def test_new_routes_need_the_token(srv, method, path):
    s, _ = srv
    status, body = _call(s, path, method, body=b"{}", headers={"Content-Type": "application/json"})
    assert status == 401 and body["error"]["code"] == "unauthorized"
    status, body = _call(s, path, method, body=b"{}",
                         headers={"Content-Type": "application/json", "Authorization": "Bearer wrong"})
    assert status == 401


def test_models_list_has_key_ref_presence_hint_and_ping_fields(srv):
    s, api = srv
    api.db.set_key_ref("ultra", "keystore:NVIDIA_API_KEY")
    status, body = _call(s, "/kiko/v1/models")
    assert status == 200, body
    by = {m["name"]: m for m in body["models"]}
    assert by["fast"]["key_ref"] == "GEMINI_API_KEY" and by["fast"]["key_present"] is True
    assert by["fast"]["key_hint"] == "WXYZ"
    assert by["ultra"]["key_ref"] == "keystore:NVIDIA_API_KEY" and by["ultra"]["key_hint"] == "QRST"
    assert by["codestral"]["key_present"] is False and by["codestral"]["key_hint"] is None
    for m in body["models"]:
        assert {"key_ref", "key_present", "key_hint", "last_ping_at", "last_ping_ok", "last_ping_ms",
                "last_ping_error", "name", "class", "roles", "enabled", "status"} <= set(m)
    text = json.dumps(body)
    assert GEMINI_VALUE not in text and STORE_VALUE not in text


def test_ping_runs_stores_and_returns_the_result(srv):
    s, api = srv
    status, body = _call(s, "/kiko/v1/models/fast/ping", "POST", body={})
    assert status == 200, body
    assert body["name"] == "fast" and body["ok"] is True and body["error"] is None and body["ms"] >= 0
    row = api.db.get_model("fast")
    assert row["last_ping_ok"] == 1 and row["last_ping_at"] == body["at"]
    status, body = _call(s, "/kiko/v1/models/codestral/ping", "POST", body={})
    assert status == 200 and body["ok"] is False
    assert GEMINI_VALUE not in json.dumps(body) and "REDACTED" in body["error"]
    assert GEMINI_VALUE not in (api.db.get_model("codestral")["last_ping_error"] or "")
    status, body = _call(s, "/kiko/v1/models/nope/ping", "POST", body={})
    assert status == 404
    status, body = _call(s, "/kiko/v1/models/bad%20name/ping", "POST", body={})
    assert status in (400, 404)
    _, listing = _call(s, "/kiko/v1/models")
    by = {m["name"]: m for m in listing["models"]}
    assert by["fast"]["last_ping_ok"] is True and by["codestral"]["last_ping_ok"] is False


def test_ping_sets_the_health_status(srv):
    """A successful ping sets status ok (the tray's Status column); a failed one leaves the status alone (a rate
    limit must not evict a healthy model from routing, as the health prober does)."""
    s, api = srv
    api.db.set_status("fast", "unknown")
    api.db.set_status("codestral", "ok")
    changes = []
    api.on_change = lambda: changes.append(1)
    status, body = _call(s, "/kiko/v1/models/fast/ping", "POST", body={})
    assert status == 200 and body["ok"] is True
    row = api.db.get_model("fast")
    assert row["status"] == "ok" and row["last_check"] == body["at"]
    status, body = _call(s, "/kiko/v1/models/codestral/ping", "POST", body={})
    assert status == 200 and body["ok"] is False
    assert api.db.get_model("codestral")["status"] == "ok"
    assert len(changes) == 1
    _, listing = _call(s, "/kiko/v1/models")
    by = {m["name"]: m for m in listing["models"]}
    assert by["fast"]["status"] == "ok" and by["codestral"]["status"] == "ok"
    _call(s, "/kiko/v1/models/fast/ping", "POST", body={})  # unchanged status: no catalog reload
    assert len(changes) == 1


def test_ping_of_a_paid_model_is_refused_while_the_cap_is_reached(srv):
    s, api = srv
    api.capped = lambda: "Monthly spending cap of 1.00 USD reached"
    status, body = _call(s, "/kiko/v1/models/codestral/ping", "POST", body={})
    assert status == 409 and body["error"]["code"] == "cap_reached"
    assert api.db.get_model("codestral")["last_ping_at"] is None and "codestral" not in api.calls
    status, body = _call(s, "/kiko/v1/models/ultra/ping", "POST", body={})  # no price: free, pinged
    assert status == 200


def test_enable_stores_its_ping(srv):
    s, api = srv
    status, _ = _call(s, "/kiko/v1/models/off/enabled", "POST", body={"enabled": True})
    assert status == 200
    assert api.db.get_model("off")["last_ping_ok"] == 1


def test_set_key_ref_validates_and_never_echoes_a_value(srv):
    s, api = srv
    status, body = _call(s, "/kiko/v1/models/ultra/key_ref", "POST", body={"key_ref": "keystore:NVIDIA_API_KEY"})
    assert status == 200, body
    assert body == {"name": "ultra", "key_ref": "keystore:NVIDIA_API_KEY", "key_present": True}
    assert api.db.get_model("ultra")["api_key_env"] == "NVIDIA_API_KEY"
    for bad in ("sk-abcdefghijklmnopqrstuvwxyz1234567890", "vault:X", 5, None):
        status, body = _call(s, "/kiko/v1/models/ultra/key_ref", "POST", body={"key_ref": bad})
        assert status == 400, bad
        assert "abcdefghijklmnopqrstuvwxyz" not in json.dumps(body)
    status, _ = _call(s, "/kiko/v1/models/nope/key_ref", "POST", body={"key_ref": "env:X_KEY"})
    assert status == 404


def test_no_key_value_in_any_response_or_log_line(srv, caplog):
    s, api = srv
    caplog.set_level(logging.DEBUG)
    out = []
    for method, path in [("GET", "/kiko/v1/models"), ("POST", "/kiko/v1/models/fast/ping"),
                         ("GET", "/kiko/v1/doctor"), ("GET", "/kiko/v1/doctor?ping=1"),
                         ("GET", "/kiko/v1/export?format=xml"), ("GET", "/kiko/v1/export?format=yaml"),
                         ("GET", "/kiko/v1/export?format=litellm"), ("GET", "/kiko/v1/keys")]:
        status, body = _call(s, path, method, body=b"{}" if method == "POST" else None)
        assert status == 200, (path, body)
        out.append(body if isinstance(body, bytes) else json.dumps(body).encode())
    blob = b"\n".join(out) + caplog.text.encode()
    for v in (GEMINI_VALUE, STORE_VALUE):
        assert v.encode() not in blob
        assert v[:-4].encode() not in blob  # not even the part before the hint


def test_export_endpoint_formats(srv):
    s, _ = srv
    status, body = _call(s, "/kiko/v1/export?format=xml")
    assert status == 200 and body.startswith(b"<?xml")
    status, body = _call(s, "/kiko/v1/export?format=yaml")
    assert status == 200 and yaml_lite.load(body.decode())["kiko_models"]["version"] == 1
    status, body = _call(s, "/kiko/v1/export?format=litellm")
    assert status == 200 and "model_list" in yaml_lite.load(body.decode())
    status, body = _call(s, "/kiko/v1/export?format=csv")
    assert status == 400


def test_import_endpoint_dry_run_first_then_apply(srv, tmp_path):
    s, api = srv
    other = kdb.Database(tmp_path / "other.db")
    other.upsert_model("newbie", "groq/llama-4-scout", "GROQ_API_KEY", model_class="HAIKU")
    other.upsert_model("fast", "gemini/gemini-flash-lite-latest", "GEMINI_API_KEY", model_class="HAIKU",
                       roles=["HAIKU"], priority=5)
    data = exchange.export(other.models(), "yaml")
    before = (tmp_path / "kiko.db").read_bytes()
    status, body = _call(s, "/kiko/v1/import?format=yaml", "POST", body=data)  # dry run is the default
    assert status == 200, body
    assert body["dry_run"] is True and body["applied"] is False
    assert [a["name"] for a in body["added"]] == ["newbie"]
    assert [c["name"] for c in body["changed"]] == ["fast"]
    assert sorted(body["removed"]) == ["codestral", "local", "off", "ultra"]
    assert api.db.get_model("newbie") is None and (tmp_path / "kiko.db").read_bytes() == before
    status, body = _call(s, "/kiko/v1/import?format=yaml&dry_run=0", "POST", body=data)
    assert status == 200 and body["applied"] is True and body["backup"]
    assert api.db.get_model("newbie")["enabled"] == 0  # new models start disabled
    assert api.db.get_model("fast")["priority"] == 5
    assert api.db.get_model("ultra") is not None  # removals only with prune=1
    status, body = _call(s, "/kiko/v1/import?format=yaml&dry_run=0&prune=1", "POST", body=data)
    assert status == 200 and sorted(body["removed"]) == ["codestral", "local", "off", "ultra"]
    assert api.db.get_model("ultra") is None
    status, body = _call(s, "/kiko/v1/import?format=yaml", "POST", body=b"kiko_models:\n  version: 1\n  oops: 2\n")
    assert status == 400 and any("line 3" in e for e in body["errors"])


# ---- 4. exchange -------------------------------------------------------------------------------------------------

def entries_of(parsed):
    assert not parsed.errors, parsed.errors
    return {e.alias: {k: v for k, v in vars(e).items() if k != "errors"} for e in parsed.entries}


def test_xml_export_has_key_ref_and_last_ping_and_old_files_still_import(tmp_path):
    d = mkdb(tmp_path)
    plain = catalog_xml.export_xml(d.models())
    assert b"<key_ref>" not in plain and b"<last_ping" not in plain  # an unchanged DB exports as before
    d.set_key_ref("ultra", "keystore:NVIDIA_API_KEY")
    d.record_ping("fast", True, 300, None, ts="2026-11-28T10:00:00+00:00")
    xml = catalog_xml.export_xml(d.models())
    assert b"<key_ref>keystore:NVIDIA_API_KEY</key_ref>" in xml
    assert b'<last_ping at="2026-11-28T10:00:00+00:00" ok="true" ms="300"' in xml
    got = entries_of(exchange.parse(xml, "xml", d.class_names(), {"acme"}))
    assert got["ultra"]["key_ref"] == "keystore:NVIDIA_API_KEY" and got["fast"]["key_ref"] is None
    assert got == entries_of(exchange.parse(plain, "xml", d.class_names(), {"acme"})) | {
        "ultra": got["ultra"]}
    xsd = (catalog_xml.Path(__file__).resolve().parents[3] / "docs" / "schema" / "kiko-models.xsd").read_text()
    assert 'name="key_ref"' in xsd and 'name="last_ping"' in xsd


def test_round_trip_xml_yaml_xml(tmp_path):
    a = mkdb(tmp_path)
    a.set_key_ref("ultra", "keystore:NVIDIA_API_KEY")
    classes, custom = a.class_names(), {"acme"}
    xml1 = exchange.export(a.models(), "xml")
    from_xml = exchange.parse(xml1, "xml", classes, custom)
    target = tmp_path / "b.db"
    res = exchange.run_import(target, xml1, "xml", dry_run=False)
    assert res["applied"], res
    b = kdb.Database(target)
    yml = exchange.export(b.models(), "yaml")
    from_yaml = exchange.parse(yml, "yaml", classes, custom)
    want = entries_of(from_xml)
    for e in want.values():
        e["enabled"] = False  # an import adds models disabled
    assert entries_of(from_yaml) == want
    c_path = tmp_path / "c.db"
    exchange.run_import(c_path, yml, "yaml", dry_run=False)
    assert exchange.export(kdb.Database(c_path).models(), "xml") == exchange.export(b.models(), "xml")


def test_yaml_writer_quotes_what_would_change_type():
    text = exchange.dump_yaml({"a": "on", "b": "123", "c": "x: y", "d": "#no", "e": 3.0e-06, "f": None,
                               "g": True, "h": ["no", "plain-text"], "i": "", "j": 'q"uote\\', "k": 1e20})
    assert yaml_lite.load(text) == {"a": "on", "b": "123", "c": "x: y", "d": "#no", "e": 3.0e-06, "f": None,
                                    "g": True, "h": ["no", "plain-text"], "i": "", "j": 'q"uote\\', "k": 1e20}
    assert "3.0e-06" in text  # a float always has a dot (YAML 1.1 readers such as PyYAML need it)


@pytest.mark.parametrize("text,line", [
    ("kiko_models:\n  version: 1\n  models:\n    - id: x\n      model: &a gemini/x\n", 5),
    ("kiko_models:\n  version: 1\n  models:\n    - id: x\n      weird: 1\n", 5),
    ("kiko_models:\n  version: 1\n  models:\n    - id: x\n      roles: !tag [A]\n", 5),
    ("# c\nkiko_models:\n  version: 1\n  colour: red\n", 4),
    ("kiko_models:\n  version: 1\n  models:\n    - id: x\n      price:\n        in: 1\n        euro: 2\n", 7),
    ("kiko_models:\n\tversion: 1\n", 2),
])
def test_yaml_reader_errors_carry_the_line(text, line):
    parsed = exchange.parse(text.encode(), "yaml", list(kdb.CLASSES), ())
    assert parsed.errors and parsed.errors[0].startswith(f"line {line}:"), parsed.errors


def test_litellm_export_is_ready_to_run(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_VALUE)
    d = mkdb(tmp_path)
    d.set_key_ref("ultra", "keystore:NVIDIA_API_KEY")
    text = exchange.export(d.models(), "litellm", classes=d.classes(), custom={"acme"}).decode()
    assert GEMINI_VALUE not in text and not catalog_xml.VALUE_LIKE.search(text)
    head = [ln for ln in text.splitlines() if ln.startswith("#")]
    env_lines = " ".join(head)
    for name in ("GEMINI_API_KEY", "NVIDIA_API_KEY", "MISTRAL_API_KEY", "ACME_KEY", "LITELLM_MASTER_KEY"):
        assert name in env_lines
    assert "off" in env_lines and "disabled" in env_lines  # the left-out model is named in the header
    conf = yaml_lite.load(text)
    assert conf["general_settings"]["master_key"] == "os.environ/LITELLM_MASTER_KEY"
    assert conf["litellm_settings"]["drop_params"] is True and conf["litellm_settings"]["num_retries"] >= 1
    assert conf["router_settings"]["timeout"] > 0 and conf["router_settings"]["routing_strategy"]
    by = {}
    for m in conf["model_list"]:
        by.setdefault(m["model_name"], m)
        assert set(m) <= {"model_name", "litellm_params", "model_info"}
        assert m["litellm_params"]["api_key"].startswith("os.environ/")
    assert "off" not in by
    assert by["fast"]["litellm_params"] == {"model": "gemini/gemini-flash-lite-latest",
                                            "api_key": "os.environ/GEMINI_API_KEY"}
    assert by["fast"]["model_info"]["input_cost_per_token"] == pytest.approx(0.3e-6)
    assert by["fast"]["model_info"]["max_input_tokens"] == 1_048_576
    assert by["ultra"]["litellm_params"]["model"] == "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b"
    assert by["ultra"]["litellm_params"]["api_base"] == "https://integrate.api.nvidia.com/v1"
    assert by["ultra"]["litellm_params"]["timeout"] == 600
    assert by["local"]["litellm_params"] == {"model": "openai/m1", "api_base": "http://127.0.0.1:4100/v1",
                                             "api_key": "os.environ/ACME_KEY"}
    # class groups: "opus" = best OPUS model (ultra, priority 50), the other one as fallback
    assert by["opus"]["litellm_params"]["model"] == by["ultra"]["litellm_params"]["model"]
    assert by["opus"]["model_info"]["kiko_class"] == "OPUS"
    fallbacks = {k: v for f in conf["litellm_settings"]["fallbacks"] for k, v in f.items()}
    assert fallbacks["opus"] == ["local"]


def test_litellm_export_never_writes_a_legacy_key_value(tmp_path):
    d = mkdb(tmp_path)
    value = "AIzaSyLEGACYvalue0123456789abcdefghij"
    con = sqlite3.connect(tmp_path / "kiko.db")
    con.execute("UPDATE models SET api_key_env=? WHERE alias='fast'", (value,))  # a kiko-full row with a VALUE
    con.commit()
    con.close()
    for fmt in exchange.FORMATS:
        text = exchange.export(d.models(), fmt, classes=d.classes(), custom={"acme"}).decode()
        assert value not in text and value[4:20] not in text, fmt
    text = exchange.export(d.models(), "litellm", classes=d.classes(), custom={"acme"}).decode()
    assert "fast (kiko cannot map it" in text  # named in the header as left out


def test_lower_case_key_names_round_trip(tmp_path):
    d = kdb.Database(tmp_path / "kiko.db")
    d.upsert_model("low", "gemini/gemini-x", "gemini_api_key", model_class="HAIKU")
    for fmt in exchange.FORMATS:
        data = exchange.export(d.models(), fmt, classes=d.classes())
        parsed = exchange.parse(data, fmt, d.class_names(), ())
        assert not parsed.errors and parsed.entries[0].key == "gemini_api_key", (fmt, parsed.errors)


def test_set_key_ref_over_a_legacy_value_wipes_it(tmp_path):
    d = mkdb(tmp_path)
    value = "AIzaSyLEGACYvalue0123456789abcdefghij"
    con = sqlite3.connect(tmp_path / "kiko.db")
    con.execute("UPDATE models SET api_key_env=? WHERE alias='fast'", (value,))
    con.commit()
    con.close()
    assert d.set_key_ref("fast", "keystore:GEMINI_API_KEY")
    assert value.encode() not in (tmp_path / "kiko.db").read_bytes()


def test_kiko_litellm_kiko_round_trip_with_documented_losses(tmp_path):
    a = mkdb(tmp_path)
    a.set_key_ref("ultra", "keystore:NVIDIA_API_KEY")
    text = exchange.export(a.models(), "litellm", classes=a.classes(), custom={"acme"})
    back = exchange.parse(text, "litellm", a.class_names(), {"acme"})
    got = entries_of(back)
    assert set(got) == {"fast", "ultra", "codestral", "local"}  # disabled "off" and the class groups are not models
    orig = entries_of(exchange.parse(exchange.export(a.models(), "xml"), "xml", a.class_names(), {"acme"}))
    lost = {"thinking", "toolshim", "enabled"}
    for alias, e in got.items():
        for k, v in e.items():
            if k not in lost:
                assert v == orig[alias][k], (alias, k, v, orig[alias][k])
    assert got["ultra"]["thinking"] is None and got["ultra"]["toolshim"] is None
    # model_info.kiko_model brings the custom provider prefix back (LiteLLM itself sees openai/m1)
    assert got["local"]["provider"] == "acme/m1" and got["local"]["api_base"] == "http://127.0.0.1:4100/v1"


def test_litellm_import_of_a_foreign_config(tmp_path):
    text = """# a colleague's file
model_list:
  - model_name: claude-opus-x
    litellm_params:
      model: anthropic/claude-opus-x
      api_key: os.environ/ANTHROPIC_API_KEY
  - model_name: nemo
    litellm_params:
      model: openai/nvidia/nemotron-3-super-120b-a12b
      api_base: https://integrate.api.nvidia.com/v1
      api_key: os.environ/NVIDIA_API_KEY
      rpm: 6
  - model_name: nemo
    litellm_params:
      model: nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b
      api_key: os.environ/NVIDIA_API_KEY
  - model_name: my-haiku
    litellm_params:
      model: gemini/gemini-flash-lite-latest
      api_key: os.environ/GEMINI_API_KEY
litellm_settings:
  drop_params: true
environment_variables:
  SOMETHING: hidden
"""
    parsed = exchange.parse(text.encode(), "litellm", list(kdb.CLASSES), ())
    got = entries_of(parsed)
    assert got["nemo"]["provider"] == "nvidia/nvidia/nemotron-3-super-120b-a12b" and got["nemo"]["api_base"] is None
    assert got["nemo-2"]["provider"] == "nvidia/nvidia/nemotron-3-ultra-550b-a55b"
    assert got["my-haiku"]["primary"] == "HAIKU"  # found by the class keyword in the name
    assert "claude-opus-x" not in got
    losses = " | ".join(parsed.losses)
    assert "claude-opus-x" in losses and "anthropic" in losses
    assert "rpm" in losses and "nemo-2" in losses and "environment_variables" in losses
    assert "hidden" not in losses


def test_litellm_import_refuses_a_literal_key_without_echoing_it():
    text = ("model_list:\n  - model_name: x\n    litellm_params:\n      model: gemini/gemini-x\n"
            "      api_key: plain-secret-value-123456789\n")
    parsed = exchange.parse(text.encode(), "litellm", list(kdb.CLASSES), ())
    assert parsed.errors and not parsed.entries
    assert "plain-secret-value" not in " ".join(parsed.errors)
    text2 = text.replace("plain-secret-value-123456789", "sk-abcdefghijklmnopqrstuvwxyz0123456789")
    parsed = exchange.parse(text2.encode(), "litellm", list(kdb.CLASSES), ())
    assert parsed.errors and "abcdefghijklmnop" not in " ".join(parsed.errors)


def test_dry_run_import_does_not_write(tmp_path):
    d = mkdb(tmp_path)
    p = tmp_path / "kiko.db"
    other = kdb.Database(tmp_path / "o.db")
    other.upsert_model("zzz", "groq/llama-4-scout", "GROQ_API_KEY", model_class="HAIKU")
    for fmt in ("xml", "yaml", "litellm"):
        data = exchange.export(other.models(), fmt, classes=other.classes())
        before = p.read_bytes()
        res = exchange.run_import(p, data, fmt, dry_run=True)
        assert res["dry_run"] and not res["applied"] and [a["name"] for a in res["added"]] == ["zzz"], res
        assert p.read_bytes() == before and not list(tmp_path.glob("kiko.db.bak-*"))
    assert d.get_model("zzz") is None


def test_import_refuses_a_retarget_unless_allowed(tmp_path):
    d = mkdb(tmp_path)
    p = tmp_path / "kiko.db"
    other = kdb.Database(tmp_path / "o.db")
    other.upsert_model("fast", "gemini/gemini-3.8-flash", "GEMINI_API_KEY", model_class="HAIKU")
    data = exchange.export(other.models(), "yaml")
    res = exchange.run_import(p, data, "yaml", dry_run=False)
    assert res["errors"] and not res["applied"]
    assert d.get_model("fast")["provider"] == "gemini/gemini-flash-lite-latest"
    res = exchange.run_import(p, data, "yaml", dry_run=False, allow_retarget=True)
    assert res["applied"] and d.get_model("fast")["provider"] == "gemini/gemini-3.8-flash"
    assert d.get_model("fast")["enabled"] == 0


# ---- 5. doctor ----------------------------------------------------------------------------------------------------

def test_doctor_report(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_VALUE)
    STORE["NVIDIA_API_KEY"] = STORE_VALUE
    d = mkdb(tmp_path)
    d.set_key_ref("ultra", "env:NVIDIA_API_KEY")  # pinned to env, but the key is in the store
    d.record_ping("fast", True, 120, None)
    d.record_ping("codestral", False, 900, "no answer")
    con = sqlite3.connect(tmp_path / "kiko.db")
    con.execute("UPDATE models SET key_ref=NULL WHERE alias='local'")
    con.execute("INSERT INTO models(alias, provider, api_key_env) VALUES('FAST', 'zzz/q', 'GEMINI_API_KEY')")
    con.commit()
    con.close()
    rep = doctor.report(kdb.Database(tmp_path / "kiko.db"), {})
    json.dumps(rep)  # JSON-ready
    assert rep["schema_version"] == kdb.SCHEMA_VERSION and rep["live_ping"] is False
    codes = {(p["model"], p["code"]) for p in rep["problems"]}
    assert ("FAST", "duplicate_name") in codes and ("FAST", "unknown_provider") in codes
    assert ("local", "missing_key_ref") in codes
    assert ("ultra", "key_not_in_source") in codes
    assert ("codestral", "key_missing") in codes and ("codestral", "ping_failed") in codes
    assert ("local", "key_missing") in codes
    assert ("ultra", "never_pinged") in codes
    by = {m["name"]: m for m in rep["models"]}
    assert by["fast"]["key_present"] is True and by["fast"]["last_ping"]["ok"] is True
    assert [p["code"] for p in by["fast"]["problems"]] == ["duplicate_name"]  # only the FAST row's name clash
    assert rep["summary"]["models"] == 6 and rep["summary"]["errors"] >= 3
    assert GEMINI_VALUE not in json.dumps(rep) and STORE_VALUE not in json.dumps(rep)
    sev = {p["severity"] for p in rep["problems"]}
    assert sev <= {"error", "warning", "info"}


def test_doctor_live_ping_is_bounded_and_stored(tmp_path, monkeypatch):
    import threading
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_VALUE)
    monkeypatch.setenv("MISTRAL_API_KEY", "m" * 20)
    monkeypatch.setenv("ACME_KEY", "a" * 20)
    STORE["NVIDIA_API_KEY"] = STORE_VALUE
    d = mkdb(tmp_path)
    live, peak, lock = [0], [0], threading.Lock()

    def ping(alias):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock:
            live[0] -= 1
        ok = alias != "local"
        d.record_ping(alias, ok, 50, None if ok else "no answer")
        return {"ok": ok, "ms": 50, "error": None if ok else "no answer", "at": "now"}

    rep = doctor.report(d, {}, ping=ping, live=True, concurrency=2)
    assert rep["live_ping"] is True and peak[0] <= 2
    by = {m["name"]: m for m in rep["models"]}
    assert set(a for a, m in by.items() if m["live_ping"]) == {"fast", "ultra", "codestral", "local", "off"}
    assert ("local", "ping_failed") in {(p["model"], p["code"]) for p in rep["problems"]}
    assert d.get_model("local")["last_ping_ok"] == 0


def test_doctor_endpoint_and_cli_json(srv, tmp_path, capsys, monkeypatch):
    s, api = srv
    status, body = _call(s, "/kiko/v1/doctor")
    assert status == 200 and body["live_ping"] is False and "summary" in body
    status, body = _call(s, "/kiko/v1/doctor?ping=1")
    assert status == 200 and body["live_ping"] is True
    assert {"fast", "ultra"} <= set(api.calls)
    assert "codestral" not in api.calls  # no key present: not pinged
    status, _ = _call(s, "/kiko/v1/doctor?ping=7")
    assert status == 400
    code = cli.main(["doctor", "--json", "--db", str(tmp_path / "kiko.db")])
    out = capsys.readouterr().out
    rep = json.loads(out)
    assert code == 0 and rep["summary"]["models"] == 5
    assert GEMINI_VALUE not in out
