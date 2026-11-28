# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Save logic of the tk "Edit models" tab: panel state -> management API calls (no Tk needed).

Run from the repo root: python -I -m unittest discover -s tray/tk/tests -t tray
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import edit  # noqa: E402

CLASSES = ["OPUS", "SONNET", "HAIKU", "CODER", "EYES"]


def state():
    return edit.EditState([
        {"alias": "opus", "class": "OPUS", "roles": ["OPUS", "EYES"], "enabled": True},
        {"alias": "fast", "class": "HAIKU", "roles": ["HAIKU"], "enabled": False},
        {"alias": "old", "class": "SONNET", "enabled": True},  # server sent no roles
    ], CLASSES)


class Recorder:
    def __init__(self, refuse=()):
        self.calls, self.refuse = [], refuse

    def __call__(self, path, body):
        self.calls.append((path, body))
        if path in self.refuse:
            raise RuntimeError("did not answer a test request")
        return {}


class Dirty(unittest.TestCase):
    def test_clean_at_start_and_nothing_to_save(self):
        s = state()
        self.assertFalse(s.dirty())
        self.assertEqual(s.plan(), [])
        rec = Recorder()
        self.assertEqual(s.save(rec), (0, []))
        self.assertEqual(rec.calls, [])

    def test_missing_roles_fall_back_to_class(self):
        self.assertEqual(state().entries["old"].roles, {"SONNET"})

    def test_edit_then_revert_is_clean(self):
        s = state()
        s.set_roles("opus", {"OPUS"})
        s.set_enabled("fast", True)
        self.assertEqual(s.dirty_aliases(), ["opus", "fast"])
        s.set_roles("opus", {"OPUS", "EYES"})
        s.set_enabled("fast", False)
        self.assertFalse(s.dirty())

    def test_cancel_restores_everything_and_writes_nothing(self):
        s = state()
        s.set_roles("opus", {"CODER"})
        s.set_enabled("opus", False)
        s.reset()
        self.assertFalse(s.dirty())
        self.assertEqual(s.entries["opus"].roles, {"OPUS", "EYES"})
        self.assertTrue(s.entries["opus"].enabled)


class Roles(unittest.TestCase):
    def test_at_least_one_role(self):
        s = state()
        self.assertIn("at least one", s.set_roles("opus", set()))
        self.assertEqual(s.entries["opus"].roles, {"OPUS", "EYES"})
        self.assertFalse(s.dirty())

    def test_unknown_class_ignored_and_empty_after_that_refused(self):
        s = state()
        self.assertNotEqual(s.set_roles("opus", {"NOPE"}), "")

    def test_primary_stays_while_selected_else_first_remaining(self):
        s = state()
        s.set_roles("opus", {"OPUS", "EYES", "CODER"})
        self.assertEqual(s.entries["opus"].primary, "OPUS")
        self.assertEqual(s.entries["opus"].role_list(CLASSES), ["OPUS", "CODER", "EYES"])
        s.set_roles("opus", {"EYES", "CODER"})
        self.assertEqual(s.entries["opus"].primary, "EYES")  # first of the stored order among the rest
        self.assertEqual(s.plan()[0][1], {"roles": ["EYES", "CODER"], "primary": "EYES"})

    def test_role_unknown_to_the_class_list_is_kept_and_shown(self):
        s = edit.EditState([{"alias": "m", "class": "X1", "roles": ["X1"], "enabled": True}], CLASSES)
        self.assertIn("X1", s.classes)


class Save(unittest.TestCase):
    def test_plan_roles_before_enabled_and_only_dirty_parts(self):
        s = state()
        s.set_enabled("fast", True)
        s.set_roles("opus", {"OPUS", "CODER"})
        self.assertEqual(s.plan(), [
            ("/kiko/v1/models/opus/roles", {"roles": ["OPUS", "CODER"], "primary": "OPUS"}),
            ("/kiko/v1/models/fast/enabled", {"enabled": True})])

    def test_save_counts_models_and_cleans_the_panel(self):
        s = state()
        s.set_enabled("fast", True)
        s.set_roles("opus", {"OPUS", "CODER"})
        s.set_enabled("opus", False)
        rec = Recorder()
        self.assertEqual(s.save(rec), (2, []))
        self.assertEqual(len(rec.calls), 3)
        self.assertFalse(s.dirty())
        self.assertEqual(s.save(Recorder()), (0, []))  # a second save has nothing to do

    def test_enable_refused_by_ping_puts_it_back_and_saves_the_rest(self):
        s = state()
        s.set_enabled("fast", True)
        s.set_roles("opus", {"OPUS"})
        rec = Recorder(refuse=("/kiko/v1/models/fast/enabled",))
        n, errs = s.save(rec)
        self.assertEqual(n, 1)
        self.assertEqual(len(errs), 1)
        self.assertIn("fast: did not answer", errs[0])
        self.assertFalse(s.entries["fast"].enabled)
        self.assertFalse(s.dirty())

    def test_failed_roles_revert_but_enable_still_goes(self):
        s = state()
        s.set_roles("opus", {"CODER"})
        s.set_enabled("opus", False)
        n, errs = s.save(Recorder(refuse=("/kiko/v1/models/opus/roles",)))
        self.assertEqual((n, len(errs)), (1, 1))
        self.assertEqual(s.entries["opus"].roles, {"OPUS", "EYES"})
        self.assertFalse(s.entries["opus"].enabled)


if __name__ == "__main__":
    unittest.main()
