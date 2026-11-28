# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Variant A logic of the tk tray (no Tk): compact Models table, per-model dialog bodies, Backends rows and body,
the Accounts menu. Run from the repo root: python -I -m unittest discover -s tray/tk/tests -t tray
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import backendsview as bv  # noqa: E402

MODELS = [
    {"name": "opus", "alias": "opus", "backend": "claude-comp", "upstream_model": "opus", "roles": ["OPUS"],
     "last_ping_ok": True, "last_ping_at": "2026-11-28T12:04:00+00:00", "last_ping_ms": 18, "key_ref": "env:CGW_TOKEN",
     "confidential_ok": True},
    {"name": "opus-personal", "alias": "opus-personal", "backend": "claude-personal", "upstream_model": "opus",
     "roles": ["OPUS"], "last_ping_ok": False, "last_ping_error": "not logged in", "confidential_ok": True},
    {"name": "nemo", "alias": "nemo", "backend": "nvidia", "upstream_model": "nvidia/x", "roles": ["REVIEWER"],
     "last_ping_ok": None, "status": "unknown"},
]


class Models(unittest.TestCase):
    def test_rows_and_filter(self):
        rows = bv.model_rows(MODELS)
        self.assertEqual([r[0] for r in rows], ["opus", "opus-personal", "nemo"])
        self.assertTrue(rows[0][2].startswith("ok") and rows[0][3].endswith("18ms"))
        self.assertEqual(rows[1][2], "down: not logged in")  # a red status shows its reason
        self.assertEqual(bv.filter_rows(rows, "NEM"), [rows[2]])
        self.assertEqual(bv.filter_rows(rows, "", "claude-personal"), [rows[1]])
        self.assertEqual(bv.filter_rows(rows, "opus", "nvidia"), [])

    def test_add_body_and_problems(self):
        f = bv.ModelForm()
        self.assertTrue(f.problems())
        for k, v in {"alias": "pickle", "backend": "opencode", "upstream_model": "big-pickle", "roles": ["REVIEWER"],
                     "key_ref": "/free/OPENCODE_API_KEY", "context_window": "200000"}.items():
            f.set(k, v)
        self.assertEqual(f.problems(), [])
        self.assertEqual(f.create_body(), {"alias": "pickle", "backend": "opencode", "upstream_model": "big-pickle",
                                           "roles": ["REVIEWER"], "key_ref": "/free/OPENCODE_API_KEY",
                                           "context_window": 200000})
        f.set("alias", "a/b")
        f.set("key_ref", "/home/X")
        self.assertEqual(len(f.problems()), 2)
        f.set("key_ref", "sk-abcdefghijklmnopqrstuvwxyz0123456789")
        self.assertTrue(any(p.startswith("Key") for p in f.problems()))

    def test_update_body_only_changes(self):
        f = bv.ModelForm(MODELS[0])
        self.assertEqual(f.update_body(), {})
        f.set("alias", "opus-comp")
        f.set("max_output", "64000")
        self.assertEqual(f.update_body(), {"alias": "opus-comp", "max_output": 64000})
        self.assertFalse(f.retargets())
        f.set("backend", "claude-personal")
        self.assertTrue(f.retargets())


class Backends(unittest.TestCase):
    def test_rows(self):
        rows = bv.backend_rows([
            {"name": "claude-comp", "kind": "cli_gateway", "profile": "WORK", "port": 4100, "managed": True,
             "autostart": True, "status": "ok", "status_at": "2026-11-28T12:04:00+00:00", "status_ms": 18,
             "enabled": True, "confidential_ok": True},
            {"name": "opencode", "kind": "openai_compat", "profile": "FREE", "confidential_ok": False,
             "base_url": "https://opencode.ai/inference/openai/v1", "status": "down", "status_error": "HTTP 401",
             "enabled": True}])
        self.assertEqual(rows[0][:5], ("claude-comp", "cli_gateway", "WORK", "127.0.0.1:4100", "auto"))
        self.assertEqual(rows[1][2], "FREE !c")
        self.assertEqual(rows[1][5], "down: HTTP 401")

    def test_body(self):
        body, probs = bv.backend_body({"name": "acme", "kind": "openai_compat", "base_url": "https://a.test/v1",
                                       "profile": "", "confidential_ok": True})
        self.assertEqual(probs, [])
        self.assertEqual(body, {"name": "acme", "kind": "openai_compat", "base_url": "https://a.test/v1",
                                "confidential_ok": True})
        orig = {"name": "acme", "kind": "openai_compat", "base_url": "https://a.test/v1", "profile": None,
                "confidential_ok": True}
        body, _ = bv.backend_body({**orig, "profile": "FREE", "confidential_ok": False}, orig)
        self.assertEqual(body, {"profile": "FREE", "confidential_ok": False})
        self.assertTrue(bv.backend_body({"name": "Bad", "kind": "x"})[1])


class Accounts(unittest.TestCase):
    def test_menu_and_switch(self):
        acc = {"accounts": [{"vendor": "anthropic", "active": "claude-comp", "backends": [
            {"name": "claude-comp", "profile": "WORK", "status": "ok", "enabled": True},
            {"name": "claude-personal", "profile": "PERSONAL", "status": "down", "enabled": False}]}]}
        ((vendor, items),) = bv.account_menu(acc)
        self.assertEqual(vendor, "anthropic")
        self.assertEqual(items[0], ("claude-comp", "claude-comp (WORK)", True, True))
        self.assertEqual(items[1][2:], (False, False))
        self.assertIn("disabled", items[1][1])
        self.assertEqual(bv.account_menu(None), [])
        self.assertEqual(bv.switch_request("anthropic", "claude-personal"),
                         ("/kiko/v1/accounts/anthropic/active", {"backend": "claude-personal", "source": "tray"}))


if __name__ == "__main__":
    unittest.main()
