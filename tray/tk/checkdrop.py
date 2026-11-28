# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""A drop-down multi-select: a compact field showing the ticked items as text; a click opens a list under it with a
check box per item. ``CheckModel`` is the Tk-free logic (selection, text, refusal of an empty selection);
``CheckDrop`` is the widget (Toplevel without a frame, positioned under the field, kept inside the screen).

Closing: click outside, Esc, Enter, focus loss, or a click on the field again. Keys: Up/Down move, Space toggles.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

MAX_ROWS = 8  # more items than this: the list scrolls
NOT_EMPTY = "a model keeps at least one role"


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
                 width: int = 24) -> None:
        super().__init__(parent)
        self.model = CheckModel(items, selected, primary)
        self.on_change, self.on_refuse = on_change, on_refuse
        self.var = tk.StringVar(value=self.model.text())
        self.button = ttk.Button(self, textvariable=self.var, width=width, command=self.toggle_popup)
        self.button.pack(fill="x")
        self.button.bind("<Down>", lambda _e: self.open())
        self.popup: tk.Toplevel | None = None
        self.rows: list[tk.Checkbutton] = []
        self.vars: list[tk.BooleanVar] = []
        self.cursor = 0
        self._canvas: tk.Canvas | None = None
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
    def toggle_popup(self) -> None:
        self.close() if self.popup else self.open()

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
        self._canvas = None
        if n > MAX_ROWS:
            canvas = self._canvas = tk.Canvas(outer, highlightthickness=0, background="white")
            sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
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
            cb.bind("<MouseWheel>", self._wheel)
            self.rows.append(cb)
            self.vars.append(v)
        top.update_idletasks()
        rh = self.rows[0].winfo_reqheight()
        w = max(body.winfo_reqwidth(), self.button.winfo_width()) + (18 if self._canvas else 0)
        h = rh * min(n, MAX_ROWS) + 2
        if self._canvas is not None:
            self._canvas.configure(scrollregion=(0, 0, body.winfo_reqwidth(), rh * n))
        x, y = self.button.winfo_rootx(), self.button.winfo_rooty() + self.button.winfo_height()
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        if y + h > sh:  # no room below: open above the field
            y = max(0, self.button.winfo_rooty() - h)
        x = max(0, min(x, sw - w))
        top.geometry(f"{w}x{h}+{x}+{y}")
        top.deiconify()
        top.focus_force()
        self.cursor = 0
        self._paint()
        for key, fn in (("<Escape>", self.close), ("<Return>", self.close), ("<KP_Enter>", self.close),
                        ("<Up>", lambda: self._step(-1)), ("<Down>", lambda: self._step(1)),
                        ("<space>", lambda: self._toggle_item(self.cursor))):
            top.bind(key, lambda _e, fn=fn: (fn(), "break")[1])
        top.bind("<FocusOut>", lambda _e: self.after(60, self._lost_focus))
        top.bind("<MouseWheel>", self._wheel)
        self._bind_id = self.winfo_toplevel().bind("<ButtonPress-1>", self._outside, add="+")

    def _wheel(self, e: tk.Event) -> None:
        if self._canvas is not None:
            self._canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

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
                self.winfo_toplevel().unbind("<ButtonPress-1>", self._bind_id)
        except tk.TclError:
            pass
        self._bind_id = ""
        self.rows, self.vars = [], []
        try:
            top.destroy()
        except tk.TclError:
            pass
        try:
            self.button.focus_set()
        except tk.TclError:
            pass
