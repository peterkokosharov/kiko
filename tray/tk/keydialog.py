# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The "Key ..." dialog: where does this model's key live (source + NAME). Sets only the reference, never a value.

``submit(key_ref) -> str`` runs in a thread and returns "" when stored, else the server's error text (shown as it
is - the server never echoes a key-like text, and this dialog does not either).
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

from . import modelinfo

HELP = {"bare": "NAME alone: environment, then the OS keystore, then the kiko .env",
        "env": "environment variable NAME only", "keystore": "the OS keystore (Credential Manager) only",
        "dotenv": "the kiko .env file only"}


class KeyDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, alias: str, key_ref: str | None, submit: Callable[[str], str],
                 on_done: Callable[[str], None] | None = None) -> None:
        super().__init__(master)
        self.title(f"Key of {alias}")
        self.resizable(False, False)
        self.submit, self.on_done = submit, on_done
        src, name = modelinfo.split_ref(key_ref)
        self.source, self.name = tk.StringVar(value=src), tk.StringVar(value=name)
        self.msg = tk.StringVar(value="")
        self.res: queue.Queue[str] = queue.Queue()
        self.busy = self.closed = False
        f = ttk.Frame(self, padding=10)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Source").grid(row=0, column=0, sticky="w")
        self.combo = ttk.Combobox(f, textvariable=self.source, values=modelinfo.SOURCES, state="readonly", width=12)
        self.combo.grid(row=0, column=1, sticky="w", padx=6, pady=3)
        self.help = ttk.Label(f, text=HELP[src], foreground="#6b7280")
        self.help.grid(row=1, column=0, columnspan=2, sticky="w")
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self.help.configure(text=HELP.get(self.source.get(), "")))
        ttk.Label(f, text="Name").grid(row=2, column=0, sticky="w")
        self.entry = ttk.Entry(f, textvariable=self.name, width=34)
        self.entry.grid(row=2, column=1, sticky="w", padx=6, pady=3)
        ttk.Label(f, text="The NAME of the key (e.g. ANTHROPIC_API_KEY), never the key itself.",
                  foreground="#6b7280").grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Label(f, textvariable=self.msg, foreground="#b91c1c", wraplength=380, justify="left").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=4)
        bar = ttk.Frame(f)
        bar.grid(row=5, column=0, columnspan=2, sticky="e")
        self.ok_btn = ttk.Button(bar, text="Set", command=self.ok)
        self.ok_btn.pack(side="left", padx=4)
        ttk.Button(bar, text="Cancel", command=self.close).pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._tick = self.after(100, self._drain)

    def ok(self) -> None:
        if self.busy:
            return
        ref, why = modelinfo.build_ref(self.source.get(), self.name.get())
        if why:
            self.msg.set(why)
            return
        self.busy = True
        self.msg.set("")
        self.ok_btn.state(["disabled"])

        def work() -> None:
            try:
                self.res.put(self.submit(ref))
            except Exception as e:
                self.res.put(str(e) or type(e).__name__)

        threading.Thread(target=work, daemon=True).start()

    def _drain(self) -> None:
        if self.closed:
            return
        try:
            err = self.res.get_nowait()
        except queue.Empty:
            self._tick = self.after(100, self._drain)
            return
        self.busy = False
        if err:
            self.msg.set(err)  # the server's text, as it is
            self.ok_btn.state(["!disabled"])
            self._tick = self.after(100, self._drain)
            return
        if self.on_done:
            self.on_done(self.source.get())
        self.close()

    def close(self) -> None:
        self.closed = True
        try:
            self.after_cancel(self._tick)
        except (tk.TclError, AttributeError):
            pass
        self.destroy()
