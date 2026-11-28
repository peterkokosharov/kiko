# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Routing over backends (docs/design/2026-11-28-backends-and-routing.md sec. 2): alias, account aliases that follow
the manual switch, pinned aliases, full ids without fall-through, legacy class routing with profile-pure chains,
FREE and confidential_ok = 0 never in a WORK chain, ANTHROPIC_DEFAULT_*_MODEL ignored, /v1/models, and the gateway
end to end against a fake upstream (which key goes to which base). No network."""
import io
import json

import pytest
from kikolib import factory
from kikolib import http as khttp
from kikolib import retry, server

from kiko_lite import backends as B
from kiko_lite import db as kdb
from kiko_lite.resolver import Catalog, DBResolver, build_db_app

COMP, PERS = "http://127.0.0.1:4100/v1", "http://127.0.0.1:4101/v1"
SECRETS = {"CGW_TOKEN": "TOK-COMP-0000000000", "CGW_TOKEN_CLAUDE_PERSONAL": "TOK-PERS-0000000000",
           "NVIDIA_API_KEY": "NV-SECRET-0000000000", "OPENROUTER_API_KEY": "OR-SECRET-000000000"}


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
    factory.register("keystore", "fake-routing", probe=lambda: (True, "test"), load=lambda: s, priority=1)
    monkeypatch.setenv("KIKO_KEYSTORE_IMPL", "fake-routing")
    s.set("FREE/OPENCODE_API_KEY", "OC-SECRET-0000000000")
    return s


def build(tmp_path):
    db = kdb.Database(tmp_path / "kiko.db")
    db.set_provider("cgw", COMP, "CGW_TOKEN")
    for alias, cls in (("haiku", "HAIKU"), ("sonnet", "SONNET"), ("opus", "OPUS")):
        db.upsert_model(alias, f"cgw/{alias}", "CGW_TOKEN", COMP, cls, 100, 0, 0, 0, status="ok")
    db.create_backend("claude-personal", B.catalogue_fields("claude-personal"), home=tmp_path / "home")
    db.update_backend("claude-personal", {"enabled": True})
    db.create_model("opus-personal", "claude-personal", "opus", roles=["OPUS"])
    db.create_model("sonnet-personal", "claude-personal", "sonnet", roles=["SONNET"])
    for a in ("opus-personal", "sonnet-personal"):
        db.set_enabled(a, True)
        db.set_status(a, "ok")  # as after a good ping (status ranks before priority, as in v12)
    db.upsert_model("nemo", "nvidia/nemotron-x", "NVIDIA_API_KEY", None, "OPUS", 200, status="ok")
    db.create_backend("opencode", B.catalogue_fields("opencode"))
    db.create_model("pickle", "opencode", "big-pickle", roles=["OPUS"], priority=300)
    db.set_enabled("pickle", True)
    return db


@pytest.fixture
def setup(tmp_path, store):
    db = build(tmp_path)
    cat = Catalog(db, 0.0)
    return db, DBResolver(cat, {})


def switch(db, backend):
    db.set_setting("account.active.anthropic", backend)


def test_alias_and_account_alias_follow_the_switch(setup):
    db, res = setup
    assert res("opus") == ("db/opus", "opus")
    switch(db, "claude-personal")
    assert res("opus") == ("db/opus-personal", "opus")  # the row with the same upstream on the active account
    assert res("OPUS") == ("db/opus-personal", "opus")  # case-insensitive alias
    assert res("opus-personal") == ("db/opus-personal", "opus")  # pinned
    switch(db, "claude-comp")
    assert res("opus-personal") == ("db/opus-personal", "opus")  # pinned aliases do not follow


def test_full_id_ignores_the_switch(setup):
    db, res = setup
    switch(db, "claude-personal")
    assert res("claude-comp/opus") == ("db/opus", "opus")
    assert res("claude-personal/opus") == ("db/opus-personal", "opus")


def test_account_alias_missing_on_the_active_account_is_404(setup):
    db, res = setup
    switch(db, "claude-personal")
    with pytest.raises(Exception) as e:
        res("haiku")
    assert e.value.status == 404 and "model_not_on_active_account" in str(e.value.message)


def test_known_backend_never_falls_through(setup):
    db, res = setup
    for model in ("claude-personal/unknown", "claude-personal/opus-unknown", "claude-comp/claude-opus-4"):
        with pytest.raises(Exception) as e:
            res.candidates(model)
        assert e.value.status == 404 and "model_not_found" in str(e.value.message), model
    assert res("nvidia/some-unlisted-model") == ("nvidia", "some-unlisted-model")  # built-in provider, as before


def test_disabled_backend_is_409(setup):
    db, res = setup
    db.update_backend("claude-personal", {"enabled": False})
    for model in ("opus-personal", "claude-personal/opus"):
        with pytest.raises(Exception) as e:
            res(model)
        assert e.value.status == 409 and "backend_disabled" in str(e.value.message)
    assert ("db/opus-personal", "opus") not in res.candidates("claude-opus-4")


def test_class_routing_only_the_active_account_and_profile_pure(setup):
    db, res = setup
    assert res.candidates("claude-opus-4-1") == [("db/opus", "opus")]  # WORK chain: no FREE nemo, no opencode
    switch(db, "claude-personal")
    assert res.candidates("claude-opus-4-1") == [("db/opus-personal", "opus")]  # PERSONAL chain only
    db.set_status("opus-personal", "error")
    assert res.candidates("claude-opus-4-1") == [("db/opus-personal", "opus")]  # never falls into FREE or WORK


def test_free_and_not_confidential_never_in_a_work_chain(setup):
    db, res = setup
    db.upsert_model("opus-leaky", "cgw/opus", "CGW_TOKEN", COMP, "OPUS", 1, status="ok")
    db.update_model("opus-leaky", {"confidential_ok": False})
    db.set_enabled("opus-leaky", True)
    db.set_status("opus", "error")
    chain = res.candidates("claude-opus-4")
    assert chain == [("db/opus", "opus")]  # opus-leaky (confidential_ok 0) and nemo (FREE) are not in it
    db.update_backend("claude-comp", {"enabled": False})
    switch(db, "claude-comp")
    chain = res.candidates("claude-opus-4")  # comp disabled: the best left is FREE -> a FREE chain, never mixed
    assert chain and all(t[0] in ("db/nemo", "db/pickle") for t in chain)


def test_reviewer_class_reaches_free_rows(setup):
    db, res = setup
    db.set_roles("nemo", ["OPUS", "REVIEWER"])
    assert res.candidates("kiko-reviewer")[0] == ("db/nemo", "nemotron-x")


def test_env_default_model_is_ignored(tmp_path, store):
    db = build(tmp_path)
    for alias in ("opus", "opus-personal", "nemo", "pickle"):
        db.set_enabled(alias, False)
    res = DBResolver(Catalog(db, 0.0), {"ANTHROPIC_DEFAULT_OPUS_MODEL": "sonnet"})
    assert res("claude-opus-4") is None  # v12 would have sent it to "sonnet"


def test_explicit_full_id_of_a_free_or_not_confidential_backend_is_allowed(setup):
    db, res = setup
    assert res("opencode/big-pickle") == ("db/pickle", "big-pickle")


def test_list_models_has_aliases_full_ids_and_meta(setup):
    db, res = setup
    ids = res.list_models()
    for i in ("opus", "opus-personal", "claude-comp/opus", "claude-personal/opus", "opencode/big-pickle", "nemo",
              "nvidia/nemotron-x", "opus"):
        assert i in ids, i
    assert res.model_meta("claude-personal/opus") == {"owned_by": "claude-personal", "kiko_backend":
                                                      "claude-personal", "kiko_upstream": "opus",
                                                      "kiko_alias": "opus-personal"}


# ---- end to end through the gateway ------------------------------------------------------------------------------

class FakeHttp:
    def __init__(self):
        self.calls = []
        self.status = {}

    def request(self, method, url, headers=None, body=None, timeout=0, stream=False):
        sent = json.loads(body) if body else {}
        self.calls.append({"url": url, "auth": {k.lower(): v for k, v in (headers or {}).items()}.get(
            "authorization"), "model": sent.get("model")})
        code = next((c for part, c in self.status.items() if part in url), 200)
        data = ({"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 1, "completion_tokens": 1}} if code == 200
                else {"error": {"message": "usage limit reached"}})
        return khttp.Response(code, "x", khttp.Headers([("content-type", "application/json")]),
                              io.BytesIO(json.dumps(data).encode()))

    def close(self):
        pass


@pytest.fixture
def wired(tmp_path, store, monkeypatch):
    for var in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.delenv(var, raising=False)
    db = build(tmp_path)
    db.upsert_model("or-free", "openrouter/meta/llama-x:free", "OPENROUTER_API_KEY", None, "SONNET", 500)
    fake = FakeHttp()
    policy = retry.RetryPolicy(attempts=1, base_delay=0.01, max_delay=0.02, budget=1.0, jitter=False)
    app = build_db_app(db, "master", secret=SECRETS.get, env={}, ttl=0.0, http=fake, policy=policy,
                       ping_interval=0.2, upstream_timeout=2.0)
    srv = server.Server(app, port=0).start()
    client = khttp.StdlibBackend()

    def post(model):
        body = {"model": model, "max_tokens": 10, "messages": [{"role": "user", "content": "hi"}]}
        r = client.request("POST", srv.url + "/v1/messages", {"x-api-key": "master", "content-type":
                           "application/json"}, json.dumps(body).encode())
        return r.status, json.loads(r.read() or b"{}")

    def get(path):
        r = client.request("GET", srv.url + path, {"x-api-key": "master"}, None)
        return r.status, json.loads(r.read() or b"{}")

    class W:
        pass

    w = W()
    w.db, w.fake, w.post, w.get = db, fake, post, get
    yield w
    client.close()
    srv.stop()


def test_e2e_switch_moves_opus_to_the_personal_gateway_with_its_token(wired):
    assert wired.post("opus")[0] == 200
    assert wired.fake.calls[-1] == {"url": COMP + "/chat/completions", "auth": "Bearer " + SECRETS["CGW_TOKEN"],
                                    "model": "opus"}
    switch(wired.db, "claude-personal")
    assert wired.post("opus")[0] == 200
    assert wired.fake.calls[-1]["url"] == PERS + "/chat/completions"
    assert wired.fake.calls[-1]["auth"] == "Bearer " + SECRETS["CGW_TOKEN_CLAUDE_PERSONAL"]


def test_e2e_nothing_switches_on_a_429(wired):
    wired.fake.status = {":4100": 429}
    status, _ = wired.post("opus")
    assert status >= 400
    assert wired.db.settings()["account.active.anthropic"] == "claude-comp"
    assert all(c["url"].startswith(COMP) for c in wired.fake.calls)  # no hop to the personal account


def test_e2e_path_key_by_full_path_and_openrouter_lifted(wired):
    assert wired.post("opencode/big-pickle")[0] == 200
    call = wired.fake.calls[-1]
    assert call["url"] == "https://opencode.ai/inference/openai/v1/chat/completions"
    assert call["auth"] == "Bearer OC-SECRET-0000000000" and call["model"] == "big-pickle"
    assert wired.post("or-free")[0] == 200
    call = wired.fake.calls[-1]
    assert call["url"] == "https://openrouter.ai/api/v1/chat/completions" and call["model"] == "meta/llama-x:free"


def test_e2e_full_id_errors(wired):
    status, body = wired.post("claude-personal/nope")
    assert status == 404 and "model_not_found" in json.dumps(body)
    wired.db.update_backend("claude-personal", {"enabled": False})
    status, body = wired.post("claude-personal/opus")
    assert status == 409 and "backend_disabled" in json.dumps(body)
    assert all(not c["url"].startswith(PERS) for c in wired.fake.calls)


def test_e2e_models_listing_fields(wired):
    status, body = wired.get("/v1/models")
    assert status == 200
    by_id = {m["id"]: m for m in body["data"]}
    assert by_id["claude-personal/opus"]["owned_by"] == "claude-personal"
    assert by_id["claude-personal/opus"]["kiko_upstream"] == "opus"
    assert by_id["opus"]["kiko_alias"] == "opus" and by_id["opus"]["kiko_backend"] == "claude-comp"
    assert all(v not in json.dumps(body) for v in SECRETS.values())


def test_alias_equal_to_a_keyword_keeps_class_routing_unless_it_is_an_account_alias(tmp_path, store):
    db = kdb.Database(tmp_path / "k.db")
    db.upsert_model("sonnet", "nvidia/slow", "NVIDIA_API_KEY", None, "SONNET", 100, status="ok")
    db.upsert_model("better", "nvidia/fast", "NVIDIA_API_KEY", None, "SONNET", 10, status="ok")
    db.upsert_model("kimi-sonnet", "nvidia/kimi", "NVIDIA_API_KEY", None, "SONNET", 200, status="ok")
    res = DBResolver(Catalog(db, 0.0), {})
    assert res("sonnet") == ("db/better", "fast")  # v12: the class wins for a keyword alias
    assert res("kimi-sonnet") == ("db/kimi-sonnet", "kimi")  # contains a keyword: the alias (rule 1)
