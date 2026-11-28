# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The roles drop-down: Tk-free logic (CheckModel) plus the widget in a real Tk window (skipped without one).

Run from the repo root: python -I -m unittest discover -s tray/tk/tests -t tray
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tk import checkdrop  # noqa: E402
from tk.checkdrop import CheckModel  # noqa: E402

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_TK = True
except Exception:  # no display / no Tk
    HAVE_TK = False

ITEMS = ["OPUS", "EYES", "HAIKU"]


class Place(unittest.TestCase):
    AREA = (1280, 0, 2560, 760)  # a second monitor right of the primary one, taskbar at the bottom

    def test_opens_below_the_field_on_the_monitor_of_the_field(self):
        self.assertEqual(checkdrop.place(1500, 100, 120, 200, 150, self.AREA), (1500, 120))

    def test_kept_inside_the_right_edge_of_its_own_monitor_not_the_primary(self):
        self.assertEqual(checkdrop.place(2500, 100, 120, 200, 150, self.AREA), (2360, 120))
        self.assertEqual(checkdrop.place(1270, 100, 120, 200, 150, self.AREA), (1280, 120))

    def test_opens_above_when_no_room_below_and_never_over_the_taskbar(self):
        self.assertEqual(checkdrop.place(1500, 700, 720, 200, 150, self.AREA), (1500, 550))
        self.assertEqual(checkdrop.place(1500, 100, 120, 200, 700, self.AREA), (1500, 60))  # fits nowhere: clamped


class Model(unittest.TestCase):
    def test_text_has_the_primary_first_then_item_order(self):
        self.assertEqual(CheckModel(ITEMS, {"EYES", "OPUS"}, "EYES").text(), "EYES, OPUS")
        self.assertEqual(CheckModel(ITEMS, {"HAIKU", "OPUS"}, "HAIKU").text(), "HAIKU, OPUS")
        self.assertEqual(CheckModel(ITEMS, {"HAIKU", "EYES"}, "OPUS").text(), "EYES, HAIKU")  # primary not ticked

    def test_toggle_ticks_and_unticks(self):
        m = CheckModel(ITEMS, {"OPUS"}, "OPUS")
        self.assertEqual(m.toggle("EYES"), "")
        self.assertEqual(m.chosen, {"OPUS", "EYES"})
        self.assertEqual(m.toggle("OPUS"), "")
        self.assertEqual(m.text(), "EYES")

    def test_the_last_one_cannot_be_unticked(self):
        m = CheckModel(ITEMS, {"OPUS"}, "OPUS")
        self.assertIn("at least one", m.toggle("OPUS"))
        self.assertEqual(m.chosen, {"OPUS"})

    def test_unknown_items_are_ignored(self):
        m = CheckModel(ITEMS, {"OPUS", "X"}, "OPUS")
        self.assertEqual(m.chosen, {"OPUS"})
        self.assertTrue(m.toggle("X"))


@unittest.skipUnless(HAVE_TK, "Tk cannot open a window here")
class Widget(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("+50+50")
        self.refused, self.changed = [], []
        self.w = checkdrop.CheckDrop(self.root, ITEMS, {"OPUS"}, "OPUS", on_change=lambda: self.changed.append(1),
                                     on_refuse=self.refused.append)
        self.w.pack()
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_open_toggle_text_close(self):
        self.w.open()
        self.root.update()
        self.assertIsNotNone(self.w.popup)
        self.assertEqual(len(self.w.rows), 3)
        self.assertGreaterEqual(self.w.popup.winfo_rooty(), self.w.button.winfo_rooty() + self.w.button.winfo_height() - 1)
        self.w.rows[1].invoke()  # tick EYES
        self.assertEqual(self.w.var.get(), "OPUS, EYES")
        self.assertEqual(self.w.selected(), {"OPUS", "EYES"})
        self.assertEqual(self.changed, [1])
        self.w.close()
        self.assertIsNone(self.w.popup)

    def test_unticking_the_last_is_refused_and_shown(self):
        self.w.open()
        self.root.update()
        self.w.rows[0].invoke()
        self.assertEqual(self.w.selected(), {"OPUS"})
        self.assertTrue(self.w.vars[0].get())  # box goes back to ticked
        self.assertEqual(len(self.refused), 1)
        self.assertEqual(self.changed, [])

    def test_keyboard_and_closing(self):
        self.w.open()
        self.root.update()
        pop = self.w.popup
        pop.event_generate("<Down>")
        pop.event_generate("<space>")
        self.root.update()
        self.assertEqual(self.w.selected(), {"OPUS", "EYES"})
        pop.event_generate("<Escape>")
        self.root.update()
        self.assertIsNone(self.w.popup)
        self.w.open()
        self.w.popup.event_generate("<Return>")
        self.root.update()
        self.assertIsNone(self.w.popup)

    def test_click_outside_closes(self):
        self.w.open()
        self.root.update()
        other = tk.Label(self.root, text="x")
        other.pack()
        self.root.update()
        other.event_generate("<ButtonPress-1>")
        self.root.update()
        self.assertIsNone(self.w.popup)

    def test_a_click_on_the_field_closes_an_open_list_even_after_focus_loss_closed_it(self):
        # A real click activates the main window first: FocusOut closes the list, then the button command runs.
        self.w.open()
        self.root.update()
        self.w._pressed()  # <ButtonPress-1> on the field while the list is open
        self.w.close()  # what the FocusOut handler does before the release
        self.w.toggle_popup()  # the button command on release
        self.assertIsNone(self.w.popup)
        self.w._pressed()  # next click with the list closed opens it
        self.w.toggle_popup()
        self.assertIsNotNone(self.w.popup)
        self.w.close()
        self.w.toggle_popup()  # keyboard (Space on the field): no press recorded, plain toggle
        self.assertIsNotNone(self.w.popup)

    def test_destroying_the_widget_with_the_list_open_leaves_no_toplevel_or_binding(self):
        self.w.open()
        self.root.update()
        before = self.root.bind("<ButtonPress-1>")
        self.assertTrue(before)
        self.w.destroy()
        self.root.update()
        self.assertEqual(self.root.bind("<ButtonPress-1>"), "")
        self.assertEqual([c for c in self.root.winfo_children() if isinstance(c, tk.Toplevel)], [])

    def test_the_scrollbar_width_comes_from_the_scrollbar(self):
        w = checkdrop.CheckDrop(self.root, [f"C{i}" for i in range(30)], {"C0"}, "C0")
        w.pack()
        self.root.update()
        w.open()
        self.root.update()
        rows_w = w.rows[0].master.winfo_reqwidth()
        self.assertGreaterEqual(w.popup.winfo_width(), rows_w + w._scrollbar.winfo_reqwidth())
        w.close()

    def test_many_items_scroll_and_stay_on_screen(self):
        w = checkdrop.CheckDrop(self.root, [f"C{i}" for i in range(30)], {"C0"}, "C0")
        w.pack()
        self.root.update()
        w.open()
        self.root.update()
        self.assertIsNotNone(w._canvas)
        p = w.popup
        self.assertLessEqual(p.winfo_rooty() + p.winfo_height(), p.winfo_screenheight())
        w.close()


if __name__ == "__main__":
    unittest.main()
