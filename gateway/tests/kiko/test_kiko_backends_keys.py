# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Key references with profile paths (docs/design/2026-11-28-backends-and-routing.md sec. 1.4): triples, the bare
NAME invariant, profile-folder lookup with the legacy fallback, the gateway's lookup by full path (env ignored),
and the local key move with read-back. A fake keystore; no value is ever printed."""
import pytest
from kikolib import factory

from kiko_lite import keys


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
    factory.register("keystore", "fake-keys", probe=lambda: (True, "test"), load=lambda: s, priority=1)
    monkeypatch.setenv("KIKO_KEYSTORE_IMPL", "fake-keys")
    return s


V_PROFILE = "nvapi-PROFILEVALUE-0000000000000WXYZ"
V_LEGACY = "nvapi-LEGACYVALUE-00000000000000LGCY"


def test_format_and_names():
    assert keys.format_key_ref("keystore", "N", "free") == "/free/N"
    assert keys.format_key_ref("env", "N") == "env:N" and keys.format_key_ref(None, "N") == "N"
    assert keys.ref_name("/work/A_KEY") == "A_KEY" and keys.ref_profile("/work/A_KEY") == "work"
    assert keys.ref_profile("keystore:A_KEY") is None and keys.ref_name("bad ref") is None


def test_effective_ref_keeps_the_profile_and_falls_back_to_the_backend():
    row = {"api_key_env": "NVIDIA_API_KEY", "key_ref": "/free/NVIDIA_API_KEY"}
    assert keys.effective_key_ref(row) == "/free/NVIDIA_API_KEY"
    row = {"api_key_env": "NVIDIA_API_KEY", "key_ref": None}
    assert keys.effective_key_ref(row, "/free/NVIDIA_API_KEY") == "/free/NVIDIA_API_KEY"
    row = {"api_key_env": "NVIDIA_API_KEY", "key_ref": "/free/OTHER_KEY"}  # stale: NAME differs
    assert keys.effective_key_ref(row) == "NVIDIA_API_KEY"


def test_profile_folder_first_then_legacy(store, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "env-value-must-be-ignored-0000")
    st = keys.key_status("/free/NVIDIA_API_KEY")
    assert st["present"] is False  # env is never read for a path ref
    store.set("NVIDIA_API_KEY", V_LEGACY)  # legacy target KIKO/KIKO_IDENTITY/NAME
    st = keys.key_status("/free/NVIDIA_API_KEY")
    assert st == {"present": True, "source": "store", "hint": "LGCY", "no_answer": False, "legacy": True}
    store.set("FREE/NVIDIA_API_KEY", V_PROFILE)
    st = keys.key_status("/free/NVIDIA_API_KEY")
    assert st["legacy"] is False and st["hint"] == "WXYZ"
    assert keys.key_status("/work/NVIDIA_API_KEY")["hint"] == "LGCY"  # another profile: its own folder, then legacy


def test_gateway_lookup_by_full_path(store, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "env-value")
    store.set("FREE/NVIDIA_API_KEY", V_PROFILE)
    store.set("WORK/NVIDIA_API_KEY", "work-value-0000000000000000")
    lookup = keys.path_secret(lambda name: "chain:" + name)
    assert lookup("/free/NVIDIA_API_KEY") == V_PROFILE
    assert lookup("/work/NVIDIA_API_KEY") == "work-value-0000000000000000"  # same NAME, two profiles
    assert lookup("/personal/NVIDIA_API_KEY") is None  # nothing there, no legacy entry, env ignored
    assert lookup("NVIDIA_API_KEY") == "chain:NVIDIA_API_KEY"  # a bare NAME: the old chain


def test_move_legacy_key_with_read_back(store):
    assert keys.move_legacy_key("free", "GROQ_API_KEY") == "missing"
    store.set("GROQ_API_KEY", V_LEGACY)
    assert keys.move_legacy_key("free", "GROQ_API_KEY") == "moved"
    assert store.get("FREE/GROQ_API_KEY") == V_LEGACY and store.get("GROQ_API_KEY") is None
    assert keys.move_legacy_key("free", "GROQ_API_KEY") == "already"


def test_move_keeps_the_legacy_entry_when_the_copy_fails(store, monkeypatch):
    store.set("GROQ_API_KEY", V_LEGACY)
    monkeypatch.setattr(keys, "profile_set", lambda *a: False)
    assert keys.move_legacy_key("free", "GROQ_API_KEY") == "failed"
    assert store.get("GROQ_API_KEY") == V_LEGACY


def test_wcm_target_names():
    from kikolib import keystore
    assert keys._profile_target(keystore.WcmStore(), "free", "nvidia_api_key") == ("wcm", "KIKO/FREE/NVIDIA_API_KEY")
    kind, addr = keys._profile_target(keystore.KeychainStore(), "work", "X")
    assert (kind, addr) == ("keychain", ("KIKO/WORK", "X"))
    assert keys._profile_target(keystore.SecretToolStore(), "personal", "X")[1] == ["kiko-identity", "X",
                                                                                   "profile", "PERSONAL"]
