# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Tk-free logic of the key / ping cells and the Export / Import wizard, with a fake server."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import client, exchange, modelinfo  # noqa: E402

M_OK = {"key_ref": "keystore:ANTHROPIC_API_KEY", "key_present": True, "key_hint": "WXYZ",
        "last_ping_at": "2026-11-28T10:00:00+00:00", "last_ping_ok": True, "last_ping_ms": 340, "last_ping_error": None}
M_BAD = {"key_ref": "GEMINI_API_KEY", "key_present": False, "key_hint": None,
         "last_ping_at": "2026-11-28T10:00:00+00:00", "last_ping_ok": False, "last_ping_ms": 40012,
         "last_ping_error": "no answer"}
M_NONE = {"key_ref": None, "key_present": False, "key_hint": None, "last_ping_at": None, "last_ping_ok": None}


class ModelInfo(unittest.TestCase):
    def test_key_cell(self):
        self.assertEqual(modelinfo.key_cell(M_OK), ("keystore:ANTHROPIC_API_KEY", "\u2713", "\u2026WXYZ"))
        self.assertEqual(modelinfo.key_cell(M_BAD), ("GEMINI_API_KEY", "\u2717", ""))
        self.assertEqual(modelinfo.key_cell(M_NONE), ("no key set", "", ""))
        self.assertEqual(modelinfo.key_cell({}), ("no key set", "", ""))

    def test_ping_text(self):
        t = modelinfo.ping_text(M_OK)
        self.assertTrue(t.startswith("last checked ") and t.endswith(" - \u2713 340 ms"), t)
        self.assertTrue(modelinfo.ping_text(M_BAD).endswith(" - \u2717 no answer"))
        self.assertEqual(modelinfo.ping_text(M_NONE), "never checked")

    def test_ref_dialog_rules(self):
        self.assertEqual(modelinfo.split_ref("keystore:A_B"), ("keystore", "A_B"))
        self.assertEqual(modelinfo.split_ref("GEMINI_API_KEY"), ("bare", "GEMINI_API_KEY"))
        self.assertEqual(modelinfo.split_ref(None), ("bare", ""))
        self.assertEqual(modelinfo.build_ref("bare", " A_KEY "), ("A_KEY", ""))
        self.assertEqual(modelinfo.build_ref("env", "A_KEY"), ("env:A_KEY", ""))
        self.assertEqual(modelinfo.build_ref("dotenv", "A_KEY"), ("dotenv:A_KEY", ""))
        for bad in ("", "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789", "a b", "x" * 65):
            ref, why = modelinfo.build_ref("bare", bad)
            self.assertEqual(ref, "")
            self.assertTrue(why)
            self.assertNotIn(bad.strip() or "\0", why)  # a key-like text is never echoed

    def test_ping_lines(self):
        self.assertEqual(modelinfo.ping_result_line("a", {"ok": True, "ms": 12}), "a: ping ok, 12 ms")
        self.assertIn("no answer", modelinfo.ping_result_line("a", {"ok": False, "error": "no answer"}))
        self.assertIn("monthly cap", modelinfo.ping_error_line("a", 409, "cap_reached", "x"))
        self.assertEqual(modelinfo.ping_error_line("a", 500, "", "boom"), "a: ping error - boom")
        m = dict(M_NONE)
        modelinfo.merge_ping(m, {"ok": False, "ms": 5, "error": "e", "at": "2026-11-28T11:00:00+00:00"})
        self.assertIs(m["last_ping_ok"], False)


REPORT = {"format": "yaml", "dry_run": True, "applied": False, "backup": None,
          "added": [{"name": "newbie", "model": "groq/llama", "roles": ["HAIKU"]}],
          "changed": [{"name": "fast", "fields": ["priority", "api_base"]}], "unchanged": ["ultra"],
          "removed": ["old"], "losses": ["context window"], "errors": []}


class Diff(unittest.TestCase):
    def test_render_diff(self):
        lines = exchange.render_diff(REPORT)
        tags = [t for t, _ in lines]
        self.assertEqual(tags, ["head", "add", "chg", "same", "del", "loss"])
        self.assertIn("1 added, 1 changed, 1 unchanged, 1 not in the file", lines[0][1])
        self.assertIn("newbie  ->  groq/llama  [HAIKU]  (added disabled)", lines[1][1])
        self.assertIn("priority, api_base", lines[2][1])
        self.assertIn("only with the delete option", lines[4][1])

    def test_errors_and_applied(self):
        lines = exchange.render_diff({"errors": ["line 3: unknown key"], "added": [], "changed": []})
        self.assertEqual(lines[0], ("err", "ERROR: line 3: unknown key"))
        self.assertEqual(lines[1], ("note", "Nothing was written."))
        done = exchange.render_diff(dict(REPORT, applied=True, dry_run=False, backup="kiko.db.bak"))
        self.assertIn("Applied", done[0][1])
        self.assertTrue(any("deleted" in t for k, t in done if k == "del"))
        self.assertEqual(done[-1], ("note", "Backup of the database: kiko.db.bak"))

    def test_can_apply(self):
        self.assertTrue(exchange.can_apply(REPORT))
        self.assertFalse(exchange.can_apply(dict(REPORT, errors=["x"])))
        self.assertFalse(exchange.can_apply({"added": [], "changed": [], "removed": ["old"], "errors": []}))
        self.assertTrue(exchange.can_apply({"added": [], "changed": [], "removed": ["old"], "errors": []}, prune=True))
        self.assertFalse(exchange.can_apply(None))

    def test_doctor_groups_by_severity(self):
        rep = {"summary": {"models": 3, "enabled": 2, "keys_missing": 1, "errors": 1, "warnings": 1},
               "live_ping": True,
               "problems": [{"model": "a", "code": "never_pinged", "severity": "info", "message": "never pinged"},
                            {"model": "b", "code": "key_missing", "severity": "error", "message": "key X not found"},
                            {"model": "c", "code": "ping_failed", "severity": "warning", "message": "no answer"}]}
        lines = exchange.render_doctor(rep)
        self.assertEqual([t for t, _ in lines], ["head", "error", "error", "warning", "warning", "info", "info"])
        self.assertIn("(live ping done)", lines[0][1])
        self.assertEqual(lines[1][1], "ERROR (1)")
        self.assertEqual(exchange.render_doctor({"summary": {}, "problems": []})[-1], ("ok", "No problems found."))

    def test_guess_format(self):
        self.assertEqual(exchange.guess_format("C:\\x\\kiko-models.XML"), "xml")
        self.assertEqual(exchange.guess_format("/a/config.yaml"), "litellm")
        self.assertEqual(exchange.guess_format("kiko-models.yml"), "yaml")
        self.assertEqual(exchange.guess_format("a.txt"), "")


class FakeServer:
    def __init__(self):
        self.calls = []
        self.fail_import = None

    def api(self):
        def get_raw(path, t):
            self.calls.append(("GET", path))
            return b"<kiko/>"

        def post_raw(path, data, t):
            self.calls.append(("POST", path, data))
            if self.fail_import is not None:
                raise self.fail_import
            return json.dumps(dict(REPORT, dry_run="dry_run=1" in path, applied="dry_run=0" in path)).encode()

        def get_json(path, t):
            self.calls.append(("GETJ", path, t))
            return {"summary": {}, "problems": []}

        return exchange.Api(get_raw, post_raw, get_json)


class WizardLogic(unittest.TestCase):
    def setUp(self):
        self.srv = FakeServer()
        self.w = exchange.Wizard(self.srv.api())

    def test_steps(self):
        self.assertEqual(self.w.pages(), ["choose", "export"])
        self.w.mode = "import"
        self.assertEqual(self.w.next(), "import")
        self.assertEqual(self.w.next(), "import")  # no further step
        self.assertEqual(self.w.back(), "choose")

    def test_export_url(self):
        self.assertEqual(self.w.api.export("litellm"), b"<kiko/>")
        self.assertEqual(self.srv.calls[-1], ("GET", "/kiko/v1/export?format=litellm"))

    def test_import_flow_dry_run_then_apply_with_options(self):
        self.w.fmt = "yaml"
        with self.assertRaises(ValueError):
            self.w.dry_run(False, False)
        self.w.load_file(b"models: []")
        rep = self.w.dry_run(True, False)
        self.assertEqual(rep["added"][0]["name"], "newbie")
        self.assertEqual(self.srv.calls[-1][1], "/kiko/v1/import?format=yaml&dry_run=1&allow_retarget=1")
        rep = self.w.apply(True, False)
        self.assertEqual(self.srv.calls[-1][1], "/kiko/v1/import?format=yaml&dry_run=0&allow_retarget=1")
        self.assertTrue(rep["applied"])
        with self.assertRaises(ValueError):  # applied once; a new preview is needed
            self.w.apply(True, False)
        self.w.dry_run(False, True)
        self.assertTrue(self.srv.calls[-1][1].endswith("&prune=1"))

    def test_refusal_body_is_the_report(self):
        body = {"errors": ["line 2: unknown key"], "added": [], "changed": []}
        self.srv.fail_import = client.ApiError("bad", 400, "invalid", body)
        self.w.load_file(b"x")
        self.assertEqual(self.w.dry_run(False, False)["errors"], ["line 2: unknown key"])
        self.srv.fail_import = client.ApiError("boom", 500)
        self.assertEqual(self.w.dry_run(False, False), {"errors": ["boom"]})

    def test_doctor_ping_uses_the_long_timeout(self):
        self.w.api.doctor()
        self.assertEqual(self.srv.calls[-1][1:], ("/kiko/v1/doctor", exchange.DOCTOR_TIMEOUT))
        self.w.api.doctor(True)
        self.assertEqual(self.srv.calls[-1][1:], ("/kiko/v1/doctor?ping=1", exchange.DOCTOR_PING_TIMEOUT))


if __name__ == "__main__":
    unittest.main()
