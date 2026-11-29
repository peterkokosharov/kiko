# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Tk widgets of UX variant A (docs/design/2026-11-28-backends-and-routing.md sec. 5): the compact "Model list"
tab with a per-model dialog (tabs General, Key, Limits, Test) and the "Backends" tab with its dialog.

All logic is in ``backendsview`` (Tk-free, tested); network calls run through ``app.run(work, done)`` off the Tk
thread. Keyboard: type in Search, Enter = Edit, Del = Delete, F5 = Ping / Test. Key values never pass here.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from . import backendsview as bv
from . import client

_ALL = "(all)"


def _tree(parent: tk.Misc, cols: tuple[str, ...], widths: dict[str, int]) -> ttk.Treeview:
    t = ttk.Treeview(parent, columns=cols, show="headings", height=12, selectmode="browse")
    for c in cols:
        t.heading(c, text=c)
        t.column(c, width=widths.get(c, 120), stretch=True)
    t.pack(fill="both", expand=True, padx=4, pady=2)
    t.tag_configure("bad", foreground="#b91c1c")
    return t


class ModelsPanel(ttk.Frame):
    def __init__(self, master: tk.Misc, app: Any) -> None:
        super().__init__(master)
        self.app = app
        self.models: list[dict[str, Any]] = []
        self.backends: list[dict[str, Any]] = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=3)
        ttk.Label(bar, text="Search").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refill())
        ttk.Entry(bar, textvariable=self.search, width=18).pack(side="left", padx=4)
        ttk.Label(bar, text="Backend").pack(side="left")
        self.backend = tk.StringVar(value=_ALL)
        self.combo = ttk.Combobox(bar, textvariable=self.backend, state="readonly", width=16, values=[_ALL])
        self.combo.pack(side="left", padx=4)
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self.refill())
        for text, cmd in (("Add", self.add), ("Edit", self.edit), ("Delete", self.delete), ("Ping", self.ping)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=2)
        self.tree = _tree(self, bv.MODEL_COLS, {"alias": 170, "backend": 130, "status": 260, "last check": 140})
        self.tree.bind("<Return>", lambda _e: self.edit())
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<Delete>", lambda _e: self.delete())
        self.tree.bind("<F5>", lambda _e: self.ping())
        ttk.Label(self, text="Enter = Edit   Del = Delete   F5 = Ping", foreground="#6b7280").pack(anchor="w", padx=6)

    def update_data(self, models: list[dict[str, Any]], backends: list[dict[str, Any]]) -> None:
        if models == self.models and backends == self.backends:
            return
        self.models, self.backends = models, backends
        self.combo.configure(values=[_ALL] + bv.backend_names(backends))
        self.refill()

    def refill(self) -> None:
        keep = self.selected()
        b = self.backend.get()
        rows = bv.filter_rows(bv.model_rows(self.models), self.search.get(), "" if b == _ALL else b)
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            iid = self.tree.insert("", "end", values=r, tags=("bad",) if r[2].startswith("down") else ())
            if r[0] == keep:
                self.tree.selection_set(iid)

    def selected(self) -> str | None:
        sel = self.tree.selection()
        return str(self.tree.item(sel[0], "values")[0]) if sel else None

    def _row(self, alias: str | None) -> dict[str, Any] | None:
        return next((m for m in self.models if (m.get("alias") or m.get("name")) == alias), None)

    def add(self) -> None:
        ModelDialog(self, self.app, None, self.backends)

    def edit(self) -> None:
        row = self._row(self.selected())
        if row is not None:
            ModelDialog(self, self.app, row, self.backends)

    def delete(self) -> None:
        alias = self.selected()
        if alias and messagebox.askyesno("Delete model", f"Delete model {alias}?", parent=self):
            self.app.run(lambda: client.post_json(self.app.base, f"/kiko/v1/models/{alias}/delete", {},
                                                  self.app.token), lambda res: self.app.note(f"deleted {alias}"))

    def ping(self) -> None:
        alias = self.selected()
        if alias:
            self.app.ping_model(alias)


class ModelDialog(tk.Toplevel):
    """Per-model dialog: General (alias, backend, upstream, roles), Key (reference only), Limits, Test."""

    def __init__(self, master: tk.Misc, app: Any, row: dict[str, Any] | None,
                 backends: list[dict[str, Any]]) -> None:
        super().__init__(master)
        self.app, self.form = app, bv.ModelForm(row)
        self.title(f"Model: {row.get('alias') or row.get('name')}" if row else "Add model")
        self.resizable(False, False)
        v = self.form.values
        self.vars = {k: tk.StringVar(value="" if v[k] is None else str(v[k]))
                     for k in ("alias", "backend", "upstream_model", "key_ref", "context_window", "max_output")}
        self.vars["roles"] = tk.StringVar(value=", ".join(v["roles"]))
        self.conf = tk.BooleanVar(value=v["confidential_ok"] is not False)
        self.msg = tk.StringVar()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=6)
        g, k, lim, t = (ttk.Frame(nb, padding=8) for _ in range(4))
        for frame, text in ((g, "General"), (k, "Key"), (lim, "Limits"), (t, "Test")):
            nb.add(frame, text=text)
        self._field(g, 0, "Alias", ttk.Entry(g, textvariable=self.vars["alias"], width=34))
        self._field(g, 1, "Backend", ttk.Combobox(g, textvariable=self.vars["backend"], state="readonly",
                                                  values=bv.backend_names(backends), width=32))
        self.upstream = ttk.Combobox(g, textvariable=self.vars["upstream_model"], width=32)
        self._field(g, 2, "Upstream", self.upstream)
        self._field(g, 3, "Roles", ttk.Entry(g, textvariable=self.vars["roles"], width=34))
        ttk.Label(g, text="Roles: class names, comma separated (e.g. OPUS, REVIEWER)",
                  foreground="#6b7280").grid(row=4, column=0, columnspan=2, sticky="w")
        self._field(k, 0, "Key ref", ttk.Entry(k, textvariable=self.vars["key_ref"], width=34))
        ttk.Label(k, text="Empty = the backend's key. /<profile>/NAME, keystore:NAME, env:NAME or NAME;\n"
                          "the NAME of the key, never the key itself.", foreground="#6b7280",
                  justify="left").grid(row=1, column=0, columnspan=2, sticky="w")
        self._field(lim, 0, "Context", ttk.Entry(lim, textvariable=self.vars["context_window"], width=14))
        self._field(lim, 1, "Max out", ttk.Entry(lim, textvariable=self.vars["max_output"], width=14))
        ttk.Checkbutton(lim, text="Confidential OK (off = never in a WORK chain)",
                        variable=self.conf).grid(row=2, column=0, columnspan=2, sticky="w")
        self.test_out = tk.StringVar(value="Test the backend: its model ids fill the Upstream list.")
        ttk.Button(t, text="Test backend", command=self.test).grid(row=0, column=0, sticky="w")
        ttk.Label(t, textvariable=self.test_out, wraplength=380, justify="left").grid(row=1, column=0, sticky="w")
        ttk.Label(self, textvariable=self.msg, foreground="#b91c1c", wraplength=420,
                  justify="left").pack(fill="x", padx=8)
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=6)
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        self.ok_btn = ttk.Button(bar, text="OK", command=self.ok)
        self.ok_btn.pack(side="right", padx=4)
        self.bind("<Escape>", lambda _e: self.destroy())

    @staticmethod
    def _field(parent: tk.Misc, row: int, label: str, widget: tk.Widget) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        widget.grid(row=row, column=1, sticky="w", padx=6, pady=2)

    def _collect(self) -> None:
        for k in ("alias", "backend", "upstream_model", "key_ref", "context_window", "max_output"):
            self.form.set(k, self.vars[k].get().strip())
        self.form.set("roles", [r.strip().upper() for r in self.vars["roles"].get().split(",") if r.strip()])
        self.form.set("confidential_ok", bool(self.conf.get()))

    def test(self) -> None:
        name = self.vars["backend"].get()
        if not name:
            self.test_out.set("choose a backend first")
            return
        self.test_out.set(f"testing {name} ...")

        def done(res: Any) -> None:
            if isinstance(res, Exception):
                self.test_out.set(f"failed: {res}")
                return
            ids = res.get("upstream_models") or []
            self.upstream.configure(values=ids)
            self.test_out.set(("ok" if res.get("ok") else f"{res.get('status')}: {res.get('error')}") +
                              (f" - {len(ids)} models" if ids else ""))

        self.app.run(lambda: client.post_json(self.app.base, f"/kiko/v1/backends/{name}/test", {}, self.app.token),
                     done)

    def ok(self) -> None:
        self._collect()
        probs = self.form.problems()
        if probs:
            self.msg.set("\n".join(probs))
            return
        if self.form.original is None:
            path, body = "/kiko/v1/models", self.form.create_body()
        else:
            path, body = f"/kiko/v1/models/{self.form.original.get('alias') or self.form.original['name']}", \
                self.form.update_body()
            if not body:
                self.destroy()
                return
        self.ok_btn.state(["disabled"])

        def done(res: Any) -> None:
            if isinstance(res, Exception):
                self.msg.set(str(res))
                self.ok_btn.state(["!disabled"])
                return
            note = " (disabled: enable it after a ping)" if self.form.original is None or self.form.retargets() else ""
            self.app.note(f"saved model {body.get('alias') or path.rsplit('/', 1)[-1]}{note}")
            self.destroy()

        self.app.run(lambda: client.post_json(self.app.base, path, body, self.app.token), done)


class BackendsPanel(ttk.Frame):
    def __init__(self, master: tk.Misc, app: Any) -> None:
        super().__init__(master)
        self.app = app
        self.backends: list[dict[str, Any]] = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=3)
        ttk.Label(bar, text="Search").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refill())
        ttk.Entry(bar, textvariable=self.search, width=18).pack(side="left", padx=4)
        for text, cmd in (("Add", self.add), ("Edit", self.edit), ("Delete", self.delete), ("Test", self.test),
                          ("Start", lambda: self.action("start")), ("Stop", lambda: self.action("stop"))):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=2)
        self.tree = _tree(self, bv.BACKEND_COLS, {"name": 140, "kind": 110, "profile": 90, "base / port": 230,
                                                  "managed": 70, "status": 220})
        self.tree.bind("<Return>", lambda _e: self.edit())
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        self.tree.bind("<Delete>", lambda _e: self.delete())
        self.tree.bind("<F5>", lambda _e: self.test())
        ttk.Label(self, text="!c = may log or train on data (never in a WORK chain)",
                  foreground="#6b7280").pack(anchor="w", padx=6)

    def update_data(self, backends: list[dict[str, Any]]) -> None:
        if backends != self.backends:
            self.backends = backends
            self.refill()

    def refill(self) -> None:
        keep = self.selected()
        self.tree.delete(*self.tree.get_children())
        for r in bv.filter_rows(bv.backend_rows(self.backends), self.search.get()):
            bad = r[5].startswith(("down", "auth_failed"))
            iid = self.tree.insert("", "end", values=r, tags=("bad",) if bad else ())
            if r[0] == keep:
                self.tree.selection_set(iid)

    def selected(self) -> str | None:
        sel = self.tree.selection()
        return str(self.tree.item(sel[0], "values")[0]) if sel else None

    def _call(self, path: str, body: dict[str, Any], what: str) -> None:
        self.app.run(lambda: client.post_json(self.app.base, path, body, self.app.token),
                     lambda res: self.app.note(f"{what}: {res}" if isinstance(res, Exception) else f"{what}: done"))

    def add(self) -> None:
        BackendDialog(self, self.app, None)

    def edit(self) -> None:
        name = self.selected()
        row = next((b for b in self.backends if b.get("name") == name), None)
        if row is not None:
            BackendDialog(self, self.app, row)

    def delete(self) -> None:
        name = self.selected()
        if name and messagebox.askyesno("Delete backend", f"Delete backend {name}?", parent=self):
            self._call(f"/kiko/v1/backends/{name}/delete", {}, f"delete {name}")

    def test(self) -> None:
        name = self.selected()
        if name:
            self._call(f"/kiko/v1/backends/{name}/test", {}, f"test {name}")

    def action(self, what: str) -> None:
        name = self.selected()
        if name:
            self._call(f"/kiko/v1/backends/{name}/{what}", {}, f"{what} {name}")


class BackendDialog(tk.Toplevel):
    FIELDS = (("name", "Name"), ("base_url", "Base URL"), ("key_ref", "Key ref"), ("launcher", "Launcher"),
              ("port", "Port"), ("note", "Note"))
    FLAGS = (("confidential_ok", "Confidential OK"), ("allow_env_keys", "Allow env keys"), ("managed", "Managed"),
             ("autostart", "Autostart"), ("enabled", "Enabled"))

    def __init__(self, master: tk.Misc, app: Any, row: dict[str, Any] | None) -> None:
        super().__init__(master)
        self.app, self.row = app, row
        self.title(f"Backend: {row['name']}" if row else "Add backend")
        self.resizable(False, False)
        o = row or {"confidential_ok": True, "enabled": True, "kind": "openai_compat"}
        f = ttk.Frame(self, padding=8)
        f.pack(fill="both", expand=True)
        self.vars: dict[str, tk.Variable] = {}
        r = 0
        for key, label in self.FIELDS:
            self.vars[key] = tk.StringVar(value="" if o.get(key) is None else str(o.get(key)))
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=2)
            e = ttk.Entry(f, textvariable=self.vars[key], width=40)
            if key == "name" and row is not None:
                e.state(["disabled"])
            e.grid(row=r, column=1, sticky="w", padx=6)
            r += 1
        for key, values in (("kind", bv.KINDS), ("profile", bv.PROFILES)):
            self.vars[key] = tk.StringVar(value=str(o.get(key) or ""))
            ttk.Label(f, text=key.capitalize()).grid(row=r, column=0, sticky="w", pady=2)
            ttk.Combobox(f, textvariable=self.vars[key], values=values, state="readonly",
                         width=20).grid(row=r, column=1, sticky="w", padx=6)
            r += 1
        for key, label in self.FLAGS:
            self.vars[key] = tk.BooleanVar(value=bool(o.get(key)))
            ttk.Checkbutton(f, text=label, variable=self.vars[key]).grid(row=r, column=0, columnspan=2, sticky="w")
            r += 1
        if (row or {}).get("config_dir"):
            ttk.Label(f, text=f"Config dir: {row['config_dir']} (fixed)", foreground="#6b7280").grid(
                row=r, column=0, columnspan=2, sticky="w")
            r += 1
        self.msg = tk.StringVar()
        ttk.Label(f, textvariable=self.msg, foreground="#b91c1c", wraplength=420, justify="left").grid(
            row=r, column=0, columnspan=2, sticky="w")
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=6)
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="OK", command=self.ok).pack(side="right", padx=4)
        self.bind("<Escape>", lambda _e: self.destroy())

    def ok(self) -> None:
        values = {k: v.get() for k, v in self.vars.items()}
        body, probs = bv.backend_body(values, self.row)
        if probs:
            self.msg.set("\n".join(probs))
            return
        path = "/kiko/v1/backends" if self.row is None else f"/kiko/v1/backends/{self.row['name']}"
        if self.row is not None and not body:
            self.destroy()
            return

        def done(res: Any) -> None:
            if isinstance(res, Exception):
                self.msg.set(str(res))
                return
            self.app.note(f"saved backend {res.get('name') if isinstance(res, dict) else ''}")
            self.destroy()

        self.app.run(lambda: client.post_json(self.app.base, path, body, self.app.token), done)


def account_submenus(menu: tk.Menu, accounts: dict[str, Any] | None,
                     switch: Callable[[str, str], None], cache: dict[str, Any]) -> None:
    """(Re)build "<Vendor> account >" submenus at the top of the tray menu; radio items, manual switch only."""
    entries = bv.account_menu(accounts)
    if cache.get("entries") == entries:
        return
    for sub in cache.get("menus", []):
        try:
            menu.delete(0)
            sub.destroy()
        except tk.TclError:
            pass
    cache["menus"], cache["entries"], cache["vars"] = [], entries, []
    for i, (vendor, items) in enumerate(entries):
        sub = tk.Menu(menu, tearoff=0)
        var = tk.StringVar(master=menu, value=next((n for n, _, active, _ in items if active), ""))
        cache.setdefault("vars", []).append(var)
        for name, label, _active, enabled in items:
            sub.add_radiobutton(label=label, value=name, variable=var, state="normal" if enabled else "disabled",
                                command=lambda v=vendor, n=name: switch(v, n))
        menu.insert_cascade(i, label=f"{vendor.capitalize()} account", menu=sub)
        cache["menus"].append(sub)
