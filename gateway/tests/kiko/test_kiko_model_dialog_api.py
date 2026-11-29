# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The routes behind the tray's model dialog (Add / Edit / Delete): create and update with the dialog's fields,
the confidential_ok rule (a model may only lower its backend's value), the delete guard for the last enabled model
of a role (409 last_of_role unless forced) and GET /kiko/v1/key_status (present only, never the value)."""
import json

import pytest

from kiko_lite import model_api

from .test_kiko_backends_api import NV_VALUE, api, call, store  # noqa: F401 (fixtures)


def _nvidia(api):
    status, _ = call(api.port, "/kiko/v1/backends/nvidia", "POST", {"key_ref": "/free/NVIDIA_API_KEY",
                                                                       "allow_env_keys": False})
    assert status == 200


def test_add_edit_delete_a_whole_record(api, store):
    store.set("FREE/NVIDIA_API_KEY", NV_VALUE)
    _nvidia(api)
    status, body = call(api.port, "/kiko/v1/models", "POST", {
        "alias": "nemo", "backend": "nvidia", "upstream_model": "nvidia/nemotron-ultra", "roles": ["CODER", "EYES"],
        "key_ref": "/free/NVIDIA_API_KEY", "context_window": 128000, "max_output": 8000})
    assert status == 201, body
    assert body["enabled"] is False and body["backend"] == "nvidia" and body["upstream_model"] == "nvidia/nemotron-ultra"
    assert body["roles"] == ["CODER", "EYES"] and body["class"] == "CODER"
    assert body["key_ref"] == "/free/NVIDIA_API_KEY" and body["key_present"] is True
    assert body["own_key_ref"] == "/free/NVIDIA_API_KEY"         # the model's own key (the dialog shows its NAME)
    st2, other = call(api.port, "/kiko/v1/models", "POST", {"alias": "inherits", "backend": "nvidia",
                                                            "upstream_model": "m2", "roles": ["EYES"]})
    assert st2 == 201 and other["own_key_ref"] is None and other["key_ref"] == "/free/NVIDIA_API_KEY"
    assert body["context_window"] == 128000 and body["max_output"] == 8000
    assert NV_VALUE not in json.dumps(body)
    # edit: rename, new upstream (the model is disabled), roles, context cleared, max out changed
    status, body = call(api.port, "/kiko/v1/models/nemo", "POST", {
        "alias": "nemo2", "upstream_model": "nvidia/nemotron-super", "roles": ["EYES", "CODER", "REVIEWER"],
        "context_window": None, "max_output": 4096})
    assert status == 200, body
    assert body["name"] == "nemo2" and body["upstream_model"] == "nvidia/nemotron-super"
    assert body["class"] == "CODER" and set(body["roles"]) == {"CODER", "EYES", "REVIEWER"}
    assert body["context_window"] is None and body["max_output"] == 4096 and body["enabled"] is False
    assert api.db.get_model("nemo") is None
    status, body = call(api.port, "/kiko/v1/models/nemo2/delete", "POST", {})
    assert status == 200 and body == {"name": "nemo2", "deleted": True}
    assert api.db.get_model("nemo2") is None


@pytest.mark.parametrize("body,code", [
    ({"alias": "x", "backend": "nvidia", "upstream_model": ""}, "bad_request"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "a b"}, "bad_request"),
    ({"alias": "x y", "backend": "nvidia", "upstream_model": "m"}, "bad_name"),
    ({"alias": "x", "backend": "nope", "upstream_model": "m"}, "unknown_backend"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "m", "roles": ["NOPE"]}, "bad_request"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "m", "roles": []}, "bad_request"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "m", "context_window": -5}, "bad_request"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "m", "key_ref": "NVIDIA_API_KEY"}, "key_source_not_allowed"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "m", "key_ref": "/work/NVIDIA_API_KEY"},
     "key_profile_mismatch"),
    ({"alias": "x", "backend": "nvidia", "upstream_model": "m", "enabled": True}, "bad_request"),
])
def test_create_refuses_bad_values_with_a_reason(api, body, code):
    _nvidia(api)
    status, reply = call(api.port, "/kiko/v1/models", "POST", body)
    assert status == 400 and reply["error"]["code"] == code and reply["error"]["message"]
    assert api.db.get_model("x") is None and api.db.get_model("x y") is None


def test_confidential_ok_may_only_lower_the_backends_value(api):
    status, _ = call(api.port, "/kiko/v1/backends", "POST", {"name": "opencode", "from_catalogue": True})
    assert status == 201
    base = {"backend": "opencode", "upstream_model": "big-pickle", "roles": ["REVIEWER"]}
    status, body = call(api.port, "/kiko/v1/models", "POST", {"alias": "p1", "confidential_ok": True, **base})
    assert status == 400 and body["error"]["code"] == "not_confidential"
    assert api.db.get_model("p1") is None                       # rolled back
    status, body = call(api.port, "/kiko/v1/models", "POST", {"alias": "p1", "confidential_ok": False, **base})
    assert status == 201 and body["confidential_ok"] is False
    status, body = call(api.port, "/kiko/v1/models/p1", "POST", {"confidential_ok": True})
    assert status == 400 and body["error"]["code"] == "not_confidential"
    assert api.db.get_model("p1")["confidential_ok"] == 0      # unchanged
    # a model that says confidential_ok on a confidential backend cannot be moved to one that is not
    status, body = call(api.port, "/kiko/v1/models/opus", "POST", {"confidential_ok": True})
    assert status == 200 and body["confidential_ok"] is True
    status, body = call(api.port, "/kiko/v1/models/opus", "POST", {"backend": "opencode", "upstream_model": "x"})
    assert status == 400 and body["error"]["code"] == "not_confidential"
    assert api.db.get_model("opus")["backend"] == "claude-comp"


def test_delete_refuses_the_last_enabled_model_of_a_role_unless_forced(api):
    assert api.db.get_model("opus")["enabled"]
    status, body = call(api.port, "/kiko/v1/models/opus/delete", "POST", {})
    assert status == 409 and body["error"]["code"] == "last_of_role"
    assert "OPUS" in body["error"]["message"] and api.db.get_model("opus") is not None
    assert model_api.last_role_holders(api.db, "opus") == ["OPUS"]
    # a second enabled OPUS model: the delete goes through
    call(api.port, "/kiko/v1/models", "POST", {"alias": "opus-b", "backend": "claude-comp", "upstream_model": "opus",
                                               "roles": ["OPUS"]})
    api.db.set_enabled("opus-b", True)
    assert model_api.last_role_holders(api.db, "opus") == []
    status, body = call(api.port, "/kiko/v1/models/opus/delete", "POST", {})
    assert status == 200 and api.db.get_model("opus") is None
    # forced: the last one goes too
    status, body = call(api.port, "/kiko/v1/models/opus-b/delete", "POST", {"force": True})
    assert status == 200 and api.db.get_model("opus-b") is None
    status, body = call(api.port, "/kiko/v1/models/opus-b/delete", "POST", {})
    assert status == 404


def test_a_disabled_model_is_deleted_without_force(api):
    api.db.set_enabled("opus", False)
    assert model_api.last_role_holders(api.db, "opus") == []
    status, _ = call(api.port, "/kiko/v1/models/opus/delete", "POST", {})
    assert status == 200


def test_key_status_says_present_never_the_value(api, store):
    store.set("FREE/NVIDIA_API_KEY", NV_VALUE)
    status, body = call(api.port, "/kiko/v1/key_status?ref=/free/NVIDIA_API_KEY")
    assert status == 200 and body == {"key_ref": "/free/NVIDIA_API_KEY", "present": True, "legacy": False}
    status, body = call(api.port, "/kiko/v1/key_status?ref=keystore:/free/NVIDIA_API_KEY")
    assert status == 200 and body["key_ref"] == "/free/NVIDIA_API_KEY" and body["present"] is True
    status, body = call(api.port, "/kiko/v1/key_status?ref=/free/OTHER_KEY")
    assert status == 200 and body["present"] is False
    status, body = call(api.port, "/kiko/v1/key_status?ref=" + NV_VALUE)
    assert status == 400 and body["error"]["code"] == "bad_key_ref" and NV_VALUE not in json.dumps(body)
    status, body = call(api.port, "/kiko/v1/key_status")
    assert status == 400


@pytest.mark.parametrize("method,path,body", [("GET", "/kiko/v1/key_status?ref=X", None),
                                              ("POST", "/kiko/v1/models/opus/delete", {"force": True})])
def test_new_routes_need_the_token(api, method, path, body):
    status, reply = call(api.port, path, method, body, headers={"Content-Type": "application/json"})
    assert status == 401 and reply["error"]["code"] == "unauthorized"
    assert api.db.get_model("opus") is not None
