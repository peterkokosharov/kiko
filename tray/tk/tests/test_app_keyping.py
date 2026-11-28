# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Key / Ping columns, the Key dialog and the Export / Import window in real Tk, all windows withdrawn, no input
devices, no focus grabbing (event_generate / invoke only). Skipped where Tk cannot open a window."""
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import app as tkapp  # noqa: E402
from tk import client, exchange, keydialog, wizard  # noqa: E402

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False

STATUS = {"models": [{"alias": "opus", "class": "OPUS", "roles": ["OPUS"], "enabled": True},
                     {"alias": "fast", "class": "HAIKU", "roles": ["HAIKU"], "enabled": False}]}
MODELS = {"opus": {"name": "opus", "key_ref": "keystore:ANTHROPIC_API_KEY", "key_present": True, "key_hint": "WXYZ",
                   "last_ping_at": "2026-11-28T10:00:00+00:00", "last_ping_ok": True, "last_ping_ms": 340},
          "fast": {"name": "fast", "key_ref": None, "key_present": False, "last_ping_at": None, "last_ping_ok": None}}


def labels(widget):
    out = []
    for w in widget.winfo_children():
        if w.winfo_class() in ("TLabel", "Label"):
            out.append(str(w.cget("text")))
        out += labels(w)
    return out


def buttons(widget):
    out = {}
    for w in widget.winfo_children():
        if w.winfo_class() == "TButton":
            out.setdefault(str(w.cget("text")), []).append(w)
        for k, v in buttons(w).items():
            out.setdefault(k, []).extend(v)
    return out


class Base(unittest.TestCase):
    def pump(self, until, limit=5.0):
        end = time.monotonic() + limit
        while time.monotonic() < end and not until():
            self.root.update()
            time.sleep(0.02)


@unittest.skipUnless(HAVE_TK, "Tk cannot open a window here")
class KeyPing(Base):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        with mock.patch.object(tkapp.threading, "Thread"):
            self.app = tkapp.App(self.root, "http://127.0.0.1:9", key="client-key", token="mgmt-token")
        self.app.has_tray = False
        self.app.edit_models = {k: dict(v) for k, v in MODELS.items()}
        self.app.last_status = STATUS
        self.app._edit_refresh(STATUS)

    def tearDown(self):
        self.app.stop.set()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.root.destroy()

    def test_cells_show_key_ref_mark_hint_and_ping(self):
        texts = labels(self.app.edit_body)
        for want in ("keystore:ANTHROPIC_API_KEY", "✓", "…WXYZ", "no key set", "never checked"):
            self.assertIn(want, texts)
        self.assertTrue(any(t.startswith("last checked ") and t.endswith("✓ 340 ms") for t in texts))
        self.assertEqual(len(buttons(self.app.edit_body)["Ping"]), 2)
        self.assertEqual(len(buttons(self.app.edit_body)["Key ..."]), 2)

    def test_ping_runs_off_the_tk_thread_shows_pinging_and_the_result(self):
        seen, gate = [], threading.Event()

        def post(base, path, body, key="", timeout=60.0):
            seen.append((threading.current_thread() is threading.main_thread(), path, key))
            gate.wait(5)
            return {"name": "fast", "ok": False, "ms": 40012, "error": "no answer", "at": "2026-11-28T10:05:00+00:00"}

        with mock.patch.object(client, "post_json", post):
            self.app.ping_model("fast")
            self.assertIn("pinging ...", labels(self.app.edit_body))
            self.app.ping_model("fast")  # a second click: ignored
            gate.set()
            self.pump(lambda: not self.app.ping_busy)
            self.app._drain()
        self.assertEqual(seen, [(False, "/kiko/v1/models/fast/ping", "mgmt-token")])
        self.assertIn("fast: ping failed - no answer", self.app.edit_msg.get())
        self.assertTrue(any("✗ no answer" in t for t in labels(self.app.edit_body)))
        self.assertNotIn("pinging ...", labels(self.app.edit_body))

    def test_cap_reached_is_explained(self):
        def post(base, path, body, key="", timeout=60.0):
            raise client.ApiError("cap", 409, "cap_reached")

        with mock.patch.object(client, "post_json", post):
            self.app.ping_model("fast")
            self.pump(lambda: not self.app.ping_done.empty())
            self.app._drain()
        self.assertIn("monthly cap is reached", self.app.edit_msg.get())
        self.assertFalse(self.app.ping_busy)

    def test_key_dialog_sets_the_reference_and_shows_a_400_unechoed(self):
        calls = []

        def post(base, path, body, key="", timeout=60.0):
            calls.append((path, body, key))
            if len(calls) == 1:
                raise client.ApiError("not a valid key reference", 400, "bad_request")
            return {"name": "fast", "key_ref": body["key_ref"], "key_present": True}

        with mock.patch.object(client, "post_json", post), mock.patch.object(
                keydialog.KeyDialog, "__init__", wraps=keydialog.KeyDialog.__init__, autospec=True):
            self.app.open_key_dialog("fast")
            dlg = [w for w in self.root.winfo_children() if isinstance(w, keydialog.KeyDialog)][0]
            dlg.withdraw()
            dlg.source.set("keystore")
            dlg.name.set("bad name")  # refused locally, no call
            dlg.ok()
            self.assertEqual(calls, [])
            self.assertIn("not a valid NAME", dlg.msg.get())
            dlg.name.set("GEMINI_API_KEY")
            dlg.ok()
            self.pump(lambda: dlg.msg.get() != "")
            self.assertEqual(dlg.msg.get(), "not a valid key reference")  # server text, no echo of the input
            dlg.ok()
            self.pump(lambda: dlg.closed)
        self.assertEqual(calls[1], ("/kiko/v1/models/fast/key_ref", {"key_ref": "keystore:GEMINI_API_KEY"}, "mgmt-token"))
        self.assertEqual(self.app.edit_msg.get(), "fast: key reference set")


@unittest.skipUnless(HAVE_TK, "Tk cannot open a window here")
class WizardWindow(Base):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.calls = []

        def post_raw(path, data, t):
            self.calls.append(path)
            return (b'{"dry_run":%s,"applied":%s,"added":[{"name":"n","model":"m","roles":["HAIKU"]}],'
                    b'"changed":[],"unchanged":[],"removed":[],"losses":[],"errors":[]}'
                    % (b"true" if "dry_run=1" in path else b"false", b"false" if "dry_run=1" in path else b"true"))

        api = exchange.Api(lambda p, t: b"<kiko/>", post_raw,
                           lambda p, t: {"summary": {"models": 1}, "problems": [
                               {"model": "a", "code": "key_missing", "severity": "error", "message": "no key"}]})
        self.tmp = TemporaryDirectory()
        self.save_to = str(Path(self.tmp.name) / "out.xml")
        self.open_from = str(Path(self.tmp.name) / "in.yaml")
        Path(self.open_from).write_bytes(b"models: []")
        self.asked = {}

        def ask_save(**kw):
            self.asked["save"] = kw
            return self.save_to

        self.w = wizard.Wizard(self.root, api, ask_save=ask_save, ask_open=lambda **kw: self.open_from)
        self.w.withdraw()

    def tearDown(self):
        self.w.close()
        self.root.destroy()
        self.tmp.cleanup()

    def text(self, t):
        return t.get("1.0", "end")

    def test_export_saves_with_the_default_name(self):
        self.w.fmt.set("litellm")
        self.w.next()
        self.w.do_export()
        self.assertEqual(self.asked["save"]["initialfile"], "config.yaml")
        self.pump(lambda: not self.w.busy and "written" in self.w.msg.get())
        self.assertEqual(Path(self.save_to).read_bytes(), b"<kiko/>")

    def test_import_preview_then_apply(self):
        self.w.mode.set("import")
        self.w.fmt.set("yaml")
        self.w.next()
        self.w.pick_file()
        self.assertIn("in.yaml", self.w.file_var.get())
        self.w.retarget.set(True)
        self.w.do_preview()
        self.pump(lambda: "Preview" in self.text(self.w.diff))
        self.assertIn("+ n  ->  m", self.text(self.w.diff))
        self.assertEqual(self.calls, ["/kiko/v1/import?format=yaml&dry_run=1&allow_retarget=1"])
        self.assertFalse(self.w.apply_btn.instate(["disabled"]))
        self.w.do_apply()
        self.pump(lambda: "Applied" in self.text(self.w.diff))
        self.assertEqual(self.calls[-1], "/kiko/v1/import?format=yaml&dry_run=0&allow_retarget=1")
        self.assertTrue(self.w.apply_btn.instate(["disabled"]))

    def test_changing_an_option_disables_apply_until_a_new_preview(self):
        self.w.mode.set("import")
        self.w.next()
        self.w.pick_file()
        self.w.do_preview()
        self.pump(lambda: not self.w.apply_btn.instate(["disabled"]))
        self.w.prune.set(True)
        self.w._options_changed()
        self.assertTrue(self.w.apply_btn.instate(["disabled"]))

    def test_doctor_shows_problems_by_severity(self):
        self.w.mode.set("doctor")
        self.w.next()
        self.w.ping_all.set(True)
        self.w.do_doctor()
        self.assertIn("pinging all", self.w.msg.get())
        self.pump(lambda: "ERROR (1)" in self.text(self.w.doctor_text))
        self.assertIn("a: no key", self.text(self.w.doctor_text))

    def test_back_and_next_are_ignored_while_busy(self):
        self.w.busy = True
        self.w.next()
        self.assertEqual(self.w.logic.step, 0)


if __name__ == "__main__":
    unittest.main()
