# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""A drop-down multi-select: a compact field showing the ticked items as text; a click opens a list under it with a
check box per item. ``CheckModel`` is the Tk-free logic (selection, text, refusal of an empty selection);
``CheckDrop`` is the widget (Toplevel without a frame, positioned under the field, kept inside the work area of the
monitor the field is on).

The field is white and shows the ticked roles. The first click (or Tab) only gives it focus: it turns yellow with a
2px border (removed on focus loss). The list opens on a second click while the field has focus, on Enter, Space or
Down. Closing: click outside, Esc, Enter, focus loss, or a click on the field again. Keys: Up/Down move, Space toggles.
``KIKO_TK_NO_FOCUS=1`` (or ``grab_focus=False``) makes open() skip focus_force, so tests never take desktop focus.
"""
from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import ttk
from typing import Callable

_PRESS1 = "<ButtonPress-1>"

MAX_ROWS = 8  # more items than this: the list scrolls
NO_FOCUS = os.environ.get("KIKO_TK_NO_FOCUS") == "1"  # module flag: open() does not call focus_force
IDLE_BG, FOCUS_BG = "white", "#fde047"  # field background: normal / focused (yellow)
RING = "#1f2937"  # colour of the 2px focus rectangle
NOT_EMPTY = "a model keeps at least one role"


def place(x: int, top: int, bottom: int, w: int, h: int, area: tuple[int, int, int, int]) -> tuple[int, int]:
    """Where a w x h list goes for a field whose left edge is x and whose top/bottom edges are top/bottom: below the
    field, else above it, else as high as fits; always inside ``area`` (left, top, right, bottom)."""
    left, atop, right, abottom = area
    if bottom + h <= abottom:
        y = bottom
    elif top - h >= atop:
        y = top - h
    else:
        y = max(atop, abottom - h)
    return max(left, min(x, right - w)), y


def work_area(widget: tk.Misc, x: int, y: int) -> tuple[int, int, int, int]:
    """Work area (without the taskbar) of the monitor that holds point x, y. Windows asks the OS (several monitors,
    any layout); elsewhere the Tk screen size (on X11 the whole virtual screen)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class MonitorInfo(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                            ("dwFlags", wintypes.DWORD)]

            user32 = ctypes.WinDLL("user32")
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.MonitorFromPoint.restype = wintypes.HANDLE
            user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
            user32.GetMonitorInfoW.restype = wintypes.BOOL
            mon = user32.MonitorFromPoint(wintypes.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
            info = MonitorInfo()
            info.cbSize = ctypes.sizeof(info)
            if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                r = info.rcWork
                return r.left, r.top, r.right, r.bottom
        except (OSError, AttributeError, ValueError):
            pass
    return 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()


def click_action(open_at_press: bool, had_focus: bool) -> str:
    """What a mouse click on the field does (decided at press time): "close" an open list, "open" the list when the
    field already had focus, else "focus" (the first click only gives focus)."""
    if open_at_press:
        return "close"
    return "open" if had_focus else "focus"


class CheckModel:
    def __init__(self, items: list[str], selected: set[str] | list[str] = (), primary: str = "",
                 at_least_one: bool = True) -> None:
        self.items = list(items)
        self.chosen = {i for i in selected if i in self.items}
        self.primary = primary
        self.at_least_one = at_least_one

    def toggle(self, item: str) -> str:
        """Tick/untick one item. "" = done; otherwise the reason it was refused (nothing changed)."""
        if item not in self.items:
            return "unknown item"
        if item in self.chosen:
            if self.at_least_one and len(self.chosen) == 1:
                return NOT_EMPTY
            self.chosen.discard(item)
        else:
            self.chosen.add(item)
        return ""

    def ordered(self) -> list[str]:
        """Ticked items: the primary first, the rest in item order."""
        rest = [i for i in self.items if i in self.chosen and i != self.primary]
        return ([self.primary] if self.primary in self.chosen else []) + rest

    def text(self) -> str:
        return ", ".join(self.ordered()) or "(none)"


class CheckDrop(ttk.Frame):
    def __init__(self, parent: tk.Misc, items: list[str], selected: set[str] | list[str], primary: str = "",
                 on_change: Callable[[], None] | None = None, on_refuse: Callable[[str], None] | None = None,
                 width: int = 24, grab_focus: bool | None = None) -> None:
        super().__init__(parent)
        self.model = CheckModel(items, selected, primary)
        self.on_change, self.on_refuse = on_change, on_refuse
        self.var = tk.StringVar(value=self.model.text())
        self.grab_focus = (not NO_FOCUS) if grab_focus is None else grab_focus
        self.button = tk.Label(self, textvariable=self.var, width=width, anchor="w", background=IDLE_BG, relief="solid",
                               borderwidth=1, takefocus=1, highlightthickness=2, highlightbackground=IDLE_BG,
                               highlightcolor=RING, padx=4, pady=2)
        self.button.pack(fill="x")
        self.has_focus = False
        self.button.bind("<FocusIn>", lambda _e: self._look(True))
        self.button.bind("<FocusOut>", lambda _e: self._focus_out())
        for key in ("<Return>", "<KP_Enter>", "<space>", "<Down>"):
            self.button.bind(key, self._key_open)
        # A mouse click on the field first activates the main window, so FocusOut may close the list before the
        # button command runs on release; the state at press time decides (else the click would reopen it).
        self.button.bind(_PRESS1, lambda _e: self._pressed(), add="+")
        self.button.bind("<ButtonRelease-1>", self._release, add="+")
        self._press_open: bool | None = None
        self._press_focused = True
        self.popup: tk.Toplevel | None = None
        self.rows: list[tk.Checkbutton] = []
        self.vars: list[tk.BooleanVar] = []
        self.cursor = 0
        self._canvas: tk.Canvas | None = None
        self._scrollbar: ttk.Scrollbar | None = None
        self._bind_id = ""
        self.bind("<Destroy>", lambda e: self.close() if e.widget is self else None)

    # ---- state ----------------------------------------------------------------------------------
    def selected(self) -> set[str]:
        return set(self.model.chosen)

    def set_selected(self, selected: set[str], primary: str | None = None) -> None:
        self.model.chosen = {i for i in selected if i in self.model.items}
        if primary is not None:
            self.model.primary = primary
        self.refresh()

    def refresh(self) -> None:
        self.var.set(self.model.text())
        for v, item in zip(self.vars, self.model.items):
            v.set(item in self.model.chosen)
        self._paint()

    def _toggle_item(self, idx: int) -> None:
        item = self.model.items[idx]
        why = self.model.toggle(item)
        if why and self.on_refuse:
            self.on_refuse(why)
        self.refresh()
        if not why and self.on_change:
            self.on_change()

    # ---- popup ----------------------------------------------------------------------------------
    def _key_open(self, _e: tk.Event | None = None) -> str:
        self.open()
        return "break"

    def _look(self, focused: bool) -> None:
        self.has_focus = focused
        bg = FOCUS_BG if focused else IDLE_BG
        self.button.configure(background=bg, highlightbackground=RING if focused else IDLE_BG)

    def _focus_out(self) -> None:
        if self.popup is None:  # the list took the focus: the field keeps its look until the list closes
            self._look(False)

    def _pressed(self) -> None:
        self._press_open = self.popup is not None
        self._press_focused = self.has_focus
        self.button.focus_set()  # a label does not take focus on click by itself
        self._look(True)  # also when the app is not active yet (the FocusIn comes later)

    def _release(self, e: tk.Event) -> None:
        if 0 <= e.x < self.button.winfo_width() and 0 <= e.y < self.button.winfo_height():
            self.toggle_popup()
        else:
            self._press_open, self._press_focused = None, True

    def toggle_popup(self) -> None:
        """The click on the field (on release; the state at press time decides). No press recorded = keyboard."""
        pressed, self._press_open = self._press_open, None
        had_focus, self._press_focused = self._press_focused, True
        act = click_action(self.popup is not None if pressed is None else pressed, had_focus)
        if act == "close":
            self.close()
        elif act == "open":
            self.open()

    def open(self) -> None:
        if self.popup or not self.model.items:
            return
        top = self.popup = tk.Toplevel(self)
        top.withdraw()
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        outer = tk.Frame(top, borderwidth=1, relief="solid", background="white")
        outer.pack(fill="both", expand=True)
        body = outer
        n = len(self.model.items)
        self._canvas = self._scrollbar = None
        if n > MAX_ROWS:
            canvas = self._canvas = tk.Canvas(outer, highlightthickness=0, background="white")
            sb = self._scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
            canvas.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            body = tk.Frame(canvas, background="white")
            canvas.create_window((0, 0), window=body, anchor="nw")
        self.rows, self.vars = [], []
        for i, item in enumerate(self.model.items):
            v = tk.BooleanVar(value=item in self.model.chosen)
            cb = tk.Checkbutton(body, text=item, variable=v, anchor="w", takefocus=0, background="white",
                                activebackground="#dbeafe", command=lambda i=i: self._toggle_item(i))
            cb.pack(fill="x")
            cb.bind("<Enter>", lambda _e, i=i: self._move_to(i))
            for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                cb.bind(wheel, self._wheel)
            self.rows.append(cb)
            self.vars.append(v)
        top.update_idletasks()
        rh = self.rows[0].winfo_reqheight()
        sbw = self._scrollbar.winfo_reqwidth() if self._scrollbar is not None else 0  # grows with the DPI scale
        w = max(body.winfo_reqwidth() + sbw, self.button.winfo_width()) + 2
        h = rh * min(n, MAX_ROWS) + 2
        if self._canvas is not None:
            self._canvas.configure(scrollregion=(0, 0, body.winfo_reqwidth(), rh * n))
        bx, btop = self.button.winfo_rootx(), self.button.winfo_rooty()
        x, y = place(bx, btop, btop + self.button.winfo_height(), w, h, work_area(top, bx, btop))
        top.geometry(f"{w}x{h}+{x}+{y}")
        top.deiconify()
        if self.grab_focus:
            top.focus_force()
        self.cursor = 0
        self._paint()
        for key, fn in (("<Escape>", self.close), ("<Return>", self.close), ("<KP_Enter>", self.close),
                        ("<Up>", lambda: self._step(-1)), ("<Down>", lambda: self._step(1)),
                        ("<space>", lambda: self._toggle_item(self.cursor))):
            top.bind(key, lambda _e, fn=fn: (fn(), "break")[1])
        top.bind("<FocusOut>", lambda _e: self.after(60, self._lost_focus))
        for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            top.bind(wheel, self._wheel)
        self._bind_id = self.winfo_toplevel().bind(_PRESS1, self._outside, add="+")

    def _wheel(self, e: tk.Event) -> None:
        if self._canvas is not None:
            up = e.num == 4 or (e.num not in (4, 5) and e.delta > 0)  # X11 wheel = buttons 4/5
            self._canvas.yview_scroll(-1 if up else 1, "units")

    def _lost_focus(self) -> None:
        if self.popup is None:
            return
        try:
            f = self.popup.focus_get()
        except (KeyError, tk.TclError):
            f = None
        if f is None or not str(f).startswith(str(self.popup)):
            self.close()

    def _outside(self, e: tk.Event) -> None:
        if self.popup is None:
            return
        w = str(e.widget)
        if w.startswith(str(self.popup)) or w == str(self.button):
            return  # the button's own command closes it
        self.close()

    def _move_to(self, i: int) -> None:
        self.cursor = i
        self._paint()

    def _step(self, d: int) -> None:
        self.cursor = (self.cursor + d) % len(self.rows)
        self._paint()
        if self._canvas is not None:
            top = min(max(0, self.cursor - MAX_ROWS + 1), len(self.rows) - MAX_ROWS)
            self._canvas.yview_moveto(top / len(self.rows))

    def _paint(self) -> None:
        if self.popup is None:
            return
        for i, cb in enumerate(self.rows):
            item = self.model.items[i]
            prim = item == self.model.primary and item in self.model.chosen
            cb.configure(background="#dbeafe" if i == self.cursor else "white",
                         foreground="#1d4ed8" if prim else "black",
                         text=item + ("  (primary)" if prim else ""))

    def close(self) -> None:
        top, self.popup = self.popup, None
        if top is None:
            return
        try:
            if self._bind_id:
                self.winfo_toplevel().unbind(_PRESS1, self._bind_id)
        except tk.TclError:
            pass
        self._bind_id = ""
        self.rows, self.vars = [], []
        self._canvas = self._scrollbar = None
        try:
            top.destroy()
        except tk.TclError:
            pass
        try:
            self.button.focus_set()
            self._look(True)
        except tk.TclError:
            pass
