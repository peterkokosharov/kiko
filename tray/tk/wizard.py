# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The Export / Import window (a Toplevel with steps). Logic and texts are in ``exchange.py`` (no Tk, tested there).

Every network call runs in a thread; its result reaches the Tk loop through a queue drained with ``after`` (Tk is only
touched from the Tk thread). The file dialogs are injectable (``ask_save`` / ``ask_open``) so tests never open one.
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any, Callable

from . import exchange

_NOT_DISABLED = "!disabled"

TAGS = {"head": {"font": ("TkDefaultFont", 10, "bold")}, "add": {"foreground": "#15803d"},
        "chg": {"foreground": "#b45309"}, "same": {"foreground": "#6b7280"}, "del": {"foreground": "#b91c1c"},
        "loss": {"foreground": "#7c3aed"}, "err": {"foreground": "#b91c1c", "font": ("TkDefaultFont", 10, "bold")},
        "note": {"foreground": "#1d4ed8"}, "warning": {"foreground": "#b45309"}, "info": {"foreground": "#6b7280"},
        "error": {"foreground": "#b91c1c", "font": ("TkDefaultFont", 10, "bold")}, "ok": {"foreground": "#15803d"}}


class Wizard(tk.Toplevel):
    def __init__(self, master: tk.Misc, api: exchange.Api, ask_save: Callable[..., str] | None = None,
                 ask_open: Callable[..., str] | None = None) -> None:
        super().__init__(master)
        self.title("kiko - Export / Import")
        self.geometry("720x480")
        self.logic = exchange.Wizard(api)
        self.api = api
        self.ask_save = ask_save or filedialog.asksaveasfilename
        self.ask_open = ask_open or filedialog.askopenfilename
        self.done: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.busy = False
        self.closed = False
        self.mode = tk.StringVar(value="export")
        self.fmt = tk.StringVar(value="xml")
        self.retarget = tk.BooleanVar(value=False)
        self.prune = tk.BooleanVar(value=False)
        self.ping_all = tk.BooleanVar(value=False)
        self.file_var = tk.StringVar(value="")
        self.msg = tk.StringVar(value="")
        self.pages: dict[str, ttk.Frame] = {}
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=8, pady=6)
        self._choose(body)
        self._export(body)
        self._import(body)
        self._doctor(body)
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=6)
        self.back_btn = ttk.Button(bar, text="Back", command=self.back)
        self.next_btn = ttk.Button(bar, text="Next", command=self.next)
        ttk.Button(bar, text="Close", command=self.close).pack(side="right")
        self.next_btn.pack(side="right", padx=6)
        self.back_btn.pack(side="right")
        ttk.Label(bar, textvariable=self.msg, wraplength=480, justify="left").pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._show("choose")
        self._tick = self.after(150, self._drain)

    # ---- pages --------------------------------------------------------------------------------
    def _page(self, body: ttk.Frame, name: str) -> ttk.Frame:
        f = ttk.Frame(body)
        self.pages[name] = f
        return f

    def _choose(self, body: ttk.Frame) -> None:
        f = self._page(body, "choose")
        ttk.Label(f, text="Step 1 - what do you want to do?", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=4)
        for val, text in (("export", "Export the model list to a file"), ("import", "Import a model list from a file"),
                          ("doctor", "Doctor: check the models, keys and pings")):
            ttk.Radiobutton(f, text=text, value=val, variable=self.mode).pack(anchor="w", padx=14, pady=2)
        self.fmt_box = ttk.LabelFrame(f, text="File format")
        self.fmt_box.pack(anchor="w", fill="x", pady=10)
        for val, text in exchange.FORMATS:
            ttk.Radiobutton(self.fmt_box, text=text, value=val, variable=self.fmt).pack(anchor="w", padx=14, pady=2)
        ttk.Label(f, text="No key value is ever in an exported file; an imported file may not carry one.",
                  foreground="#6b7280").pack(anchor="w")

    def _export(self, body: ttk.Frame) -> None:
        f = self._page(body, "export")
        ttk.Label(f, text="Step 2 - export", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=4)
        self.export_info = ttk.Label(f, text="")
        self.export_info.pack(anchor="w", padx=10)
        ttk.Button(f, text="Export and save as ...", command=self.do_export).pack(anchor="w", padx=10, pady=10)

    def _text(self, parent: ttk.Frame) -> tk.Text:
        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True)
        t = tk.Text(box, wrap="word", height=10, state="disabled", relief="solid", borderwidth=1)
        sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        for tag, cfg in TAGS.items():
            t.tag_configure(tag, **cfg)
        return t

    def _import(self, body: ttk.Frame) -> None:
        f = self._page(body, "import")
        ttk.Label(f, text="Step 2 - import", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=4)
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="Pick file ...", command=self.pick_file).pack(side="left")
        ttk.Label(row, textvariable=self.file_var).pack(side="left", padx=8)
        self.fmt_import = ttk.Label(f, text="")
        self.fmt_import.pack(anchor="w", pady=2)
        opts = ttk.Frame(f)
        opts.pack(anchor="w", pady=2)
        ttk.Checkbutton(opts, text="re-point existing models (allow_retarget; they are changed and disabled)",
                        variable=self.retarget, command=self._options_changed).pack(anchor="w")
        ttk.Checkbutton(opts, text="delete models not in the file", variable=self.prune,
                        command=self._options_changed).pack(anchor="w")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=4)
        self.preview_btn = ttk.Button(row2, text="Preview (dry run)", command=self.do_preview)
        self.preview_btn.pack(side="left")
        self.apply_btn = ttk.Button(row2, text="Apply", command=self.do_apply, state="disabled")
        self.apply_btn.pack(side="left", padx=8)
        self.diff = self._text(f)

    def _doctor(self, body: ttk.Frame) -> None:
        f = self._page(body, "doctor")
        ttk.Label(f, text="Step 2 - doctor", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=4)
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.doctor_btn = ttk.Button(row, text="Run doctor", command=self.do_doctor)
        self.doctor_btn.pack(side="left")
        ttk.Checkbutton(row, text="Ping all (slow: about 40 s per 4 models that do not answer)",
                        variable=self.ping_all).pack(side="left", padx=10)
        self.doctor_text = self._text(f)

    # ---- navigation ---------------------------------------------------------------------------
    def _show(self, page: str) -> None:
        for n, f in self.pages.items():
            f.pack_forget()
        self.pages[page].pack(fill="both", expand=True)
        first = page == "choose"
        self.back_btn.state(["disabled"] if first else [_NOT_DISABLED])
        self.next_btn.state([_NOT_DISABLED] if first else ["disabled"])
        if page == "export":
            self.export_info.configure(text=f"Format: {dict(exchange.FORMATS)[self.logic.fmt]}; "
                                            f"suggested name: {exchange.DEFAULT_NAMES[self.logic.fmt]}")
        if page == "import":
            self.fmt_import.configure(text=f"Format: {dict(exchange.FORMATS)[self.logic.fmt]}")

    def next(self) -> None:
        if self.busy:
            return
        self.logic.mode, self.logic.fmt = self.mode.get(), self.fmt.get()
        self.msg.set("")
        self._show(self.logic.next())

    def back(self) -> None:
        if self.busy:
            return
        self.msg.set("")
        self._show(self.logic.back())

    def close(self) -> None:
        self.closed = True
        try:
            self.after_cancel(self._tick)
        except (tk.TclError, AttributeError):
            pass
        self.destroy()

    # ---- jobs (thread -> queue -> Tk thread) --------------------------------------------------
    def _job(self, label: str, kind: str, fn: Callable[[], Any]) -> None:
        if self.busy:
            return
        self.busy = True
        self.msg.set(label)

        def work() -> None:
            try:
                self.done.put((kind, fn()))
            except Exception as e:  # shown as one line, never a traceback in the window
                self.done.put(("error", f"{type(e).__name__}: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _drain(self) -> None:
        if self.closed:
            return
        try:
            while True:
                kind, val = self.done.get_nowait()
                self.busy = False
                getattr(self, f"_on_{kind}")(val)
        except queue.Empty:
            pass
        self._tick = self.after(150, self._drain)

    def _on_error(self, text: str) -> None:
        self.msg.set(text)

    @staticmethod
    def _fill(t: tk.Text, lines: list[tuple[str, str]]) -> None:
        t.configure(state="normal")
        t.delete("1.0", "end")
        for tag, text in lines:
            t.insert("end", text + "\n", tag)
        t.configure(state="disabled")

    # export
    def do_export(self) -> None:
        fmt = self.logic.fmt
        path = self.ask_save(parent=self, initialfile=exchange.DEFAULT_NAMES[fmt], defaultextension=Path(
            exchange.DEFAULT_NAMES[fmt]).suffix, filetypes=exchange.EXT_TYPES[fmt] + [("all files", "*.*")])
        if not path:
            self.msg.set("export cancelled")
            return
        self._job("exporting ...", "exported", lambda: self._write(path, self.api.export(fmt)))

    @staticmethod
    def _write(path: str, data: bytes) -> str:
        Path(path).write_bytes(data)
        return f"{len(data)} bytes written to {path}"

    def _on_exported(self, text: str) -> None:
        self.msg.set(text)

    # import
    def pick_file(self) -> None:
        path = self.ask_open(parent=self, filetypes=exchange.EXT_TYPES[self.logic.fmt] + [("all files", "*.*")])
        if not path:
            return
        try:
            data = Path(path).read_bytes()
        except OSError as e:
            self.msg.set(f"cannot read the file: {e}")
            return
        self.logic.load_file(data)
        self.file_var.set(f"{Path(path).name} ({len(data)} bytes)")
        guess = exchange.guess_format(path)
        if guess and guess != self.logic.fmt:
            self.msg.set(f"note: the name looks like {dict(exchange.FORMATS)[guess]}, but the chosen format is "
                         f"{dict(exchange.FORMATS)[self.logic.fmt]} (Back changes it)")
        self._fill(self.diff, [])
        self.apply_btn.state(["disabled"])

    def _options_changed(self) -> None:
        self.logic.report = None  # the preview was made with other options
        self.apply_btn.state(["disabled"])

    def do_preview(self) -> None:
        if self.logic.data is None:
            self.msg.set("pick a file first")
            return
        r, p = self.retarget.get(), self.prune.get()
        self._job("checking the file (dry run, nothing is written) ...", "previewed", lambda: self.logic.dry_run(r, p))

    def _on_previewed(self, rep: dict[str, Any]) -> None:
        self._fill(self.diff, exchange.render_diff(rep))
        ok = exchange.can_apply(rep, self.prune.get())
        self.apply_btn.state([_NOT_DISABLED] if ok else ["disabled"])
        if ok:
            self.msg.set("check the list, then Apply")
        else:
            self.msg.set("fix the errors" if rep.get("errors") else "nothing to apply")

    def do_apply(self) -> None:
        r, p = self.retarget.get(), self.prune.get()
        self.apply_btn.state(["disabled"])
        self._job("applying ...", "applied", lambda: self.logic.apply(r, p))

    def _on_applied(self, rep: dict[str, Any]) -> None:
        self._fill(self.diff, exchange.render_diff(rep))
        self.msg.set("import failed - nothing was written" if rep.get("errors") else
                     "imported; new models are disabled - enable them on the Edit models tab (the model is pinged first)")

    # doctor
    def do_doctor(self) -> None:
        ping = self.ping_all.get()
        self._job("pinging all models, please wait (up to about 40 s per 4 models that do not answer) ..." if ping
                  else "checking ...", "doctored", lambda: self.api.doctor(ping))

    def _on_doctored(self, rep: dict[str, Any]) -> None:
        self._fill(self.doctor_text, exchange.render_doctor(rep))
        self.msg.set("done")
