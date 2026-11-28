# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The "Model list" and "Backends" tabs and the Accounts menu in a withdrawn Tk window (no dialog opened, no
focus taken, no input sent). Skipped where Tk cannot open a window.
Run from the repo root: python -I -m unittest discover -s tray/tk/tests -t tray
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import app as tkapp  # noqa: E402

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_TK = True
except Exception:  # no display / no Tk
    HAVE_TK = False

MODELS = [{"name": "opus", "alias": "opus", "backend": "claude-comp", "last_ping_ok": True,
           "last_ping_at": "2026-11-28T12:04:00+00:00", "last_ping_ms": 18},
          {"name": "nemo", "alias": "nemo", "backend": "nvidia", "last_ping_ok": False, "last_ping_error": "HTTP 401"}]
BACKENDS = [{"name": "claude-comp", "kind": "cli_gateway", "profile": "WORK", "port": 4100, "managed": True,
             "enabled": True, "status": "ok"},
            {"name": "nvidia", "kind": "provider", "profile": "FREE", "base_url": "https://integrate.api.nvidia.com/v1",
             "enabled": True, "status": "auth_failed", "status_error": "HTTP 401"}]
ACCOUNTS = {"accounts": [{"vendor": "anthropic", "active": "claude-comp", "backends": [
    {"name": "claude-comp", "profile": "WORK", "status": "ok", "enabled": True},
    {"name": "claude-personal", "profile": "PERSONAL", "status": None, "enabled": True}]}]}


@unittest.skipUnless(HAVE_TK, "Tk cannot open a window here")
class BackendTabs(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        with mock.patch.object(tkapp.threading, "Thread"):
            self.app = tkapp.App(self.root, "http://127.0.0.1:9", key="client-key", token="mgmt-token")
        self.app.has_tray = False
        self.app.models_list, self.app.backends_data, self.app.accounts_data = MODELS, BACKENDS, ACCOUNTS
        self.app._v13_refresh()

    def tearDown(self):
        self.app.stop.set()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.root.destroy()

    def test_tables_filled(self):
        t = self.app.models_panel.tree
        rows = [t.item(i, "values") for i in t.get_children()]
        self.assertEqual([r[0] for r in rows], ["opus", "nemo"])
        self.assertIn("bad", t.item(t.get_children()[1], "tags"))
        self.app.models_panel.search.set("nem")
        self.assertEqual(len(t.get_children()), 1)
        b = self.app.backends_panel.tree
        self.assertEqual([b.item(i, "values")[0] for i in b.get_children()], ["claude-comp", "nvidia"])

    def test_accounts_menu_and_switch(self):
        menu = self.app.acc_menu
        self.assertEqual(menu.entrycget(0, "label"), "Anthropic account")
        sub = self.root.nametowidget(menu.entrycget(0, "menu"))
        self.assertEqual(sub.entrycget(1, "label"), "claude-personal (PERSONAL)")
        self.app._v13_refresh()  # same data: not rebuilt
        self.assertEqual(menu.index("end"), 0)
        with mock.patch.object(self.app, "run") as run:
            self.app.switch_account("anthropic", "claude-personal")
        self.assertTrue(run.called)
        with mock.patch.object(tkapp.client, "post_json", return_value={"active": "claude-personal"}) as post:
            run.call_args[0][0]()
        post.assert_called_once_with("http://127.0.0.1:9", "/kiko/v1/accounts/anthropic/active",
                                     {"backend": "claude-personal", "source": "tray"}, "mgmt-token")


if __name__ == "__main__":
    unittest.main()
