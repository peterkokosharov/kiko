# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The "Edit models" tab inside the real Tk window: polls keep unsaved edits, Save runs off the Tk thread and
reports through the queue, a second Save / Cancel while saving is refused, management calls use the token.

Skipped where Tk cannot open a window. Run from the repo root: python -I -m unittest discover -s tray/tk/tests -t tray
"""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import app as tkapp  # noqa: E402
from tk import client  # noqa: E402

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_TK = True
except Exception:  # no display / no Tk
    HAVE_TK = False

STATUS = {"models": [
    {"alias": "opus", "class": "OPUS", "roles": ["OPUS"], "enabled": True},
    {"alias": "fast", "class": "HAIKU", "roles": ["HAIKU"], "enabled": False},
]}


@unittest.skipUnless(HAVE_TK, "Tk cannot open a window here")
class EditTab(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        with mock.patch.object(tkapp.threading, "Thread"):  # no poll worker: the test feeds the status itself
            self.app = tkapp.App(self.root, "http://127.0.0.1:9", key="client-key", token="mgmt-token")
        self.app.has_tray = False
        self.app._edit_refresh(STATUS)

    def tearDown(self):
        self.app.stop.set()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)  # the pending _drain
        self.root.destroy()

    def pump(self, until, limit=5.0):
        end = time.monotonic() + limit
        while time.monotonic() < end and not until():
            self.root.update()
            time.sleep(0.02)

    def test_a_poll_does_not_overwrite_an_unsaved_edit(self):
        self.app.edit_rows["fast"][1].set(True)
        self.app._edit_refresh(STATUS)  # the next poll still says disabled
        self.assertTrue(self.app.edit_rows["fast"][1].get())
        self.assertEqual(self.app.edit_state.dirty_aliases(), ["fast"])

    def test_roles_drop_down_ticks_are_kept_and_the_last_role_is_refused(self):
        dd = self.app.edit_rows["opus"][0]
        self.assertEqual(dd.var.get(), "OPUS")
        dd.model.toggle("HAIKU")
        dd.on_change()  # as a tick in the popup would
        self.assertEqual(dd.var.get(), "OPUS, HAIKU")
        self.app._edit_refresh(STATUS)  # a poll keeps the unsaved tick
        self.assertEqual(self.app.edit_rows["opus"][0].selected(), {"OPUS", "HAIKU"})
        self.assertEqual(self.app.edit_state.entries["opus"].roles, {"OPUS", "HAIKU"})
        dd.model.toggle("HAIKU")
        dd.on_change()
        self.assertIn("at least one", dd.model.toggle("OPUS"))
        self.assertEqual(self.app.edit_state.dirty_aliases(), [])  # nothing written, state back to stored

    def test_the_field_shows_the_primary_the_save_would_send(self):
        status = {"models": [{"alias": "opus", "class": "OPUS", "roles": ["OPUS", "HAIKU"], "enabled": True}]}
        self.app.edit_classes = ["EYES"]
        self.app.edit_state = None
        self.app._edit_refresh(status)
        dd = self.app.edit_rows["opus"][0]
        self.assertEqual(dd.var.get(), "OPUS, HAIKU")
        dd.model.toggle("EYES")
        dd.on_change()
        dd.model.toggle("OPUS")  # the stored primary goes: the next stored role becomes primary
        dd.on_change()
        self.assertEqual(self.app.edit_state.entries["opus"].primary, "HAIKU")
        self.assertEqual(dd.model.primary, "HAIKU")
        self.assertEqual(dd.var.get(), "HAIKU, EYES")
        self.assertEqual(self.app.edit_state.plan()[0][1], {"roles": ["HAIKU", "EYES"], "primary": "HAIKU"})

    def test_a_poll_leaves_an_open_drop_down_alone(self):
        dd = self.app.edit_rows["opus"][0]
        dd.open()
        self.root.update()
        changed = {"models": [dict(STATUS["models"][0], enabled=False), STATUS["models"][1]]}
        self.app._edit_refresh(changed)  # nothing edited yet, but the user is choosing
        self.assertIs(self.app.edit_rows["opus"][0], dd)
        self.assertIsNotNone(dd.popup)
        dd.close()
        self.app._edit_refresh(changed)  # closed: the next poll rebuilds
        self.assertIsNot(self.app.edit_rows["opus"][0], dd)
        self.assertFalse(self.app.edit_rows["opus"][1].get())

    def test_an_unchanged_poll_does_not_rebuild_the_rows(self):
        dd = self.app.edit_rows["opus"][0]
        dd.button.focus_set()
        self.app._edit_refresh(STATUS)
        self.assertIs(self.app.edit_rows["opus"][0], dd)  # keyboard focus and widgets survive the 5 s poll
        self.assertTrue(dd.winfo_exists())

    def test_save_runs_off_the_tk_thread_uses_the_token_and_reports_through_the_queue(self):
        seen = []
        gate = threading.Event()

        def post(base, path, body, key="", timeout=60.0):
            seen.append((threading.current_thread() is threading.main_thread(), path, body, key))
            gate.wait(5)
            return {}

        self.app.edit_rows["fast"][1].set(True)
        with mock.patch.object(client, "post_json", post):
            self.app.edit_save()
            self.assertTrue(self.app.edit_busy)
            self.app.edit_save()  # a second click while the first save runs: refused, no second save
            self.app.edit_cancel()  # Cancel while saving: refused (it would claim nothing was written)
            self.assertIn("saving", self.app.edit_msg.get())
            gate.set()
            self.pump(lambda: not self.app.edit_busy)
        self.assertFalse(self.app.edit_busy)
        self.assertEqual(seen, [(False, "/kiko/v1/models/fast/enabled", {"enabled": True}, "mgmt-token")])
        self.assertEqual(self.app.edit_msg.get(), "1 model changed")

    def test_a_refused_enable_is_reported(self):
        def post(base, path, body, key="", timeout=60.0):
            raise client.Unreachable("fast did not answer a test request (no answer); left disabled")

        self.app.edit_rows["fast"][1].set(True)
        with mock.patch.object(client, "post_json", post):
            self.app.edit_save()
            self.pump(lambda: not self.app.edit_busy)
        self.assertIn("0 models changed; fast: fast did not answer", self.app.edit_msg.get())


if __name__ == "__main__":
    unittest.main()
