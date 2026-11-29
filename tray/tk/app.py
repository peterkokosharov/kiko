# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Sonnet, claude-opus-5-5
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The tkinter window (ttk.Notebook, one tab per kiko web-UI panel) and the optional Tk 9 tray icon.

Network calls run in ONE worker thread; results reach the Tk loop through a queue drained with ``after``.
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk
from typing import Any

from . import backendsui, backendsview, checkdrop, client, edit, exchange, icons, keydialog, model, modelinfo, wizard

INTERVAL_MS = 5000
TREES = {  # tab -> (columns, row builder, widths)
    "Models": (("alias", "target", "roles", "enabled", "context", "max out", "key name", "key found", "health", "last check", "state"),
               model.model_rows),
    "Requests": (("ok", "time", "model", "route", "latency", "error"), model.request_rows),
    "Classes": (("class", "models", "enabled", "aliases"), model.class_rows),
}
TAGS = {  # tab -> row colouring (each table has its own rule)
    "Models": lambda r: {"bad": "bad", "ok": "ok"}.get(r[-1], ""),
    "Requests": lambda r: {"ERR": "bad", "ok": "ok"}.get(r[0], ""),
    "Classes": lambda r: "",
}
# Panels of the older SPA (web-ui/) for which kiko-lite has no endpoint yet: shown as a note only.
MISSING = {"Costs": "costs / monthly cap (old web-ui /api/billing)",
           "Aliases": "alias globs (old web-ui /api/aliases)",
           "Settings": "settings (old web-ui /api/settings)",
           "Responses": "stored responses / text logs (old web-ui /api/responses, /api/logs)"}


def poll(base: str, key: str) -> tuple[dict[str, Any] | None, str]:
    """One blocking round: (status, "") or (None, "down" | "auth" | "nodata").

    "down" = /health does not answer; "auth" = /health ok but the panels refused the key; "nodata" = /health ok
    but the panels could not be read."""
    try:
        return client.fetch_status(base, key), ""
    except client.AuthNeeded:
        problem = "auth"
    except client.Unreachable:
        problem = "nodata"
    return (None, problem) if client.health(base) else (None, "down")


def icon_size(root: tk.Misc) -> int:
    """Tray icon size for the screen DPI (Tk scaling = pixels per point): 16, 24 or 32 px."""
    try:
        dpi = float(root.tk.call("tk", "scaling")) * 72
    except (tk.TclError, ValueError):
        dpi = 96.0
    if dpi <= 108:
        return 16
    return 24 if dpi <= 156 else 32


def make_icon(root: tk.Misc, state: str, size: int = 16) -> tk.PhotoImage:
    """The kiko icon with a state badge (pre-rendered, anti-aliased, see icons.py); state may also be icons.PLAIN."""
    return tk.PhotoImage(master=root, data="".join(icons.ICONS[(state, size)]), format="png")


class App:
    def __init__(self, root: tk.Tk, base: str, key: str = "", chain: Any = None, token: str = "") -> None:
        """chain: optional kiko_tray_core.ChainOwner; None = no Start/Stop. key: client key (panels);
        token: management token (/kiko/v1/*: classes, Edit models); "" = use the key."""
        self.root, self.base, self.key = root, base.rstrip("/"), key
        self.token = token or key
        self.edit_done: queue.Queue[str] = queue.Queue()  # result line of a finished Save (from its thread)
        self.chain = chain
        self.q: queue.Queue[tuple[dict[str, Any] | None, str]] = queue.Queue()
        self.notes: queue.Queue[str] = queue.Queue()  # one-line results of Start/Stop
        self.wake = threading.Event()
        self.stop = threading.Event()
        px = icon_size(root)
        self.icons = {s: make_icon(root, s, px) for s in model.COLORS}
        self.window_icon = make_icon(root, icons.PLAIN, 32)  # kept referenced so Tk does not drop it
        try:
            root.iconphoto(True, self.window_icon)
        except tk.TclError:
            pass
        self.trees: dict[str, ttk.Treeview] = {}
        self.has_tray = False
        self.edit_classes: list[str] = []
        self.last_status: dict[str, Any] | None = None
        self.edit_models: dict[str, dict[str, Any]] = {}  # /kiko/v1/models by name: key_ref, key_present, last_ping_*
        self.ping_busy: set[str] = set()  # models whose Ping is running (row shows "pinging ...")
        self.ping_done: queue.Queue[tuple[str, str, dict[str, Any] | None]] = queue.Queue()
        self.wiz: wizard.Wizard | None = None
        # schema v13 (variant A): the model list in server order, backends, accounts; jobs = (done, result)
        self.models_list: list[dict[str, Any]] = []
        self.backends_data: list[dict[str, Any]] = []
        self.accounts_data: dict[str, Any] | None = None
        self.jobs: queue.Queue[tuple[Any, Any]] = queue.Queue()
        self.tray_menu: tk.Menu | None = None
        self._acc_cache: dict[str, Any] = {}
        self._acc_bar_cache: dict[str, Any] = {}
        self._build_window(root, chain)
        self._setup_tray()
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        threading.Thread(target=self._worker, daemon=True).start()
        root.after(200, self._drain)

    def _build_window(self, root: tk.Tk, chain: Any) -> None:
        """Banner, menus, the notebook with its tabs, and the Refresh / Start / Stop buttons."""
        root.title("kiko-lite")
        root.geometry("1000x500")
        self.banner = tk.StringVar(value="waiting for kiko-lite ...")
        ttk.Label(root, textvariable=self.banner).pack(fill="x", padx=6, pady=3)
        menubar = tk.Menu(root)
        ex = tk.Menu(menubar, tearoff=0)
        ex.add_command(label="Export / Import wizard ...", command=self.open_wizard)
        menubar.add_cascade(label="Export / Import", menu=ex)
        self.acc_menu = tk.Menu(menubar, tearoff=0)  # the manual account switch (also in the tray menu)
        menubar.add_cascade(label="Accounts", menu=self.acc_menu)
        root.configure(menu=menubar)
        nb = ttk.Notebook(root)
        self.nb = nb
        nb.pack(fill="both", expand=True, padx=6, pady=3)
        self.server_tree = self._tree(nb, "Status", ("field", "value"))
        for name, (cols, _) in TREES.items():
            self.trees[name] = self._tree(nb, name, cols)
        self._edit_tab(nb)
        self.models_panel = backendsui.ModelsPanel(nb, self)  # variant A: compact table + per-model dialog
        nb.add(self.models_panel, text="Model list")
        self.backends_panel = backendsui.BackendsPanel(nb, self)
        nb.add(self.backends_panel, text="Backends")
        for name, text in MISSING.items():
            f = ttk.Frame(nb)
            ttk.Label(f, text=f"Not available: kiko-lite has no endpoint for {text}.").pack(padx=10, pady=10)
            nb.add(f, text=name)
        for t in (self.server_tree, *self.trees.values()):
            t.tag_configure("bad", foreground="#b91c1c")
            t.tag_configure("ok", foreground="#15803d")
        ttk.Button(root, text="Refresh", command=self.wake.set).pack(side="right", padx=6, pady=3)
        if chain is not None:
            ttk.Button(root, text="Stop chain", command=lambda: self.chain_action("stop")).pack(side="right", pady=3)
            ttk.Button(root, text="Start chain", command=lambda: self.chain_action("start")).pack(side="right", pady=3)

    @staticmethod
    def _tree(nb: ttk.Notebook, title: str, cols: tuple[str, ...]) -> ttk.Treeview:
        f = ttk.Frame(nb)
        t = ttk.Treeview(f, columns=cols, show="headings")
        for c in cols:
            t.heading(c, text=c)
            t.column(c, width=70 if c in ("context", "max out") else 110, stretch=True)
        sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        nb.add(f, text=title)
        return t

    # ---- worker / queue -----------------------------------------------------------------------
    def _worker(self) -> None:
        while not self.stop.is_set():
            self.q.put(poll(self.base, self.key))
            try:  # all class names for the roles drop-down (a class without models would not show otherwise)
                data = client.get_json(self.base, "/kiko/v1/classes", self.token)
                self.edit_classes = [c["name"] for c in data.get("classes", []) if isinstance(c, dict) and c.get("name")]
            except (client.Unreachable, client.AuthNeeded, AttributeError):
                pass
            try:  # key_ref / key present / last ping of every model (the web-UI status has none of it)
                data = client.get_json(self.base, "/kiko/v1/models", self.token)
                self.edit_models = {str(m["name"]): m for m in data.get("models", [])
                                    if isinstance(m, dict) and m.get("name")}
                self.models_list = [m for m in data.get("models", []) if isinstance(m, dict) and m.get("name")]
            except (client.Unreachable, client.AuthNeeded, AttributeError):
                pass
            for path, attr, key in (("/kiko/v1/backends", "backends_data", "backends"),
                                    ("/kiko/v1/accounts", "accounts_data", None)):
                try:  # v13 routes; an older kiko answers 404 and the tabs stay empty
                    data = client.get_json(self.base, path, self.token)
                    setattr(self, attr, [b for b in data.get(key, []) if isinstance(b, dict)] if key else data)
                except (client.Unreachable, client.AuthNeeded, AttributeError):
                    pass
            self.wake.wait(INTERVAL_MS / 1000)
            self.wake.clear()

    def _drain(self) -> None:
        try:
            latest = None
            while True:
                try:
                    latest = self.q.get_nowait()
                except queue.Empty:
                    break
            try:
                while True:
                    self._ping_finished(*self.ping_done.get_nowait())
            except queue.Empty:
                pass
            try:
                self._edit_saved(self.edit_done.get_nowait())
                latest = None  # a poll queued during the save may predate it; the save woke a fresh one
            except queue.Empty:
                pass
            try:
                while True:
                    done, result = self.jobs.get_nowait()
                    done(result)
            except queue.Empty:
                pass
            if latest is not None:
                self.show(*latest)
                self._v13_refresh()
            try:
                self.banner.set(f"{self.base}  |  {self.notes.get_nowait()}")
            except queue.Empty:
                pass
        finally:
            self.root.after(200, self._drain)

    def show(self, status: dict[str, Any] | None, problem: str) -> None:
        state = model.overall_state(status, problem)
        tip = model.tooltip(state, status, self.base, problem)
        self.banner.set(f"{self.base}  |  {tip}")
        self._tray_update(state, tip)
        if status is None:
            return
        self.last_status = status
        self._edit_refresh(status)
        self._fill(self.server_tree, model.server_rows(status), lambda r: "")
        for name, (_, build) in TREES.items():
            self._fill(self.trees[name], build(status), TAGS[name])

    @staticmethod
    def _fill(tree: ttk.Treeview, rows: list[tuple[str, ...]], tag: Any) -> None:
        tree.delete(*tree.get_children())
        for r in rows:
            tree.insert("", "end", values=r, tags=(tag(r),))

    # ---- "Edit models" tab --------------------------------------------------------------------
    def _edit_tab(self, nb: ttk.Notebook) -> None:
        """Roles as a drop-down with a check box per class, Enabled as a check box per model; nothing is written before Save."""
        self.edit_state: edit.EditState | None = None
        self.edit_sig = ""  # the poll the panel was built from
        self.edit_rows: dict[str, tuple[checkdrop.CheckDrop, tk.BooleanVar]] = {}
        self.edit_msg = tk.StringVar(value="")
        f = ttk.Frame(nb)
        nb.add(f, text="Edit models")
        bar = ttk.Frame(f)
        bar.pack(side="bottom", fill="x", padx=4, pady=4)
        ttk.Button(bar, text="Save changes", command=self.edit_save).pack(side="left")
        ttk.Button(bar, text="Cancel", command=self.edit_cancel).pack(side="left", padx=6)
        ttk.Label(bar, textvariable=self.edit_msg).pack(side="left", padx=6)
        canvas = tk.Canvas(f, highlightthickness=0)
        sb = ttk.Scrollbar(f, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.edit_body = ttk.Frame(canvas)
        canvas.create_window((0, 0), window=self.edit_body, anchor="nw")
        self.edit_body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        self.edit_busy = False

    def _edit_refresh(self, status: dict[str, Any]) -> None:
        """Rebuild the panel from the poll, but only while the user has no unsaved edit (a poll must not eat them), no
        roles list is open (the user is choosing) and the poll differs from what the panel shows (rows keep their
        keyboard focus; many models are not rebuilt every 5 s)."""
        if self.edit_busy or any(dd.popup is not None for dd, _ in self.edit_rows.values()):
            return
        if self.edit_state is not None and self._edit_collect():
            return
        classes = [c for c in {m.get("class") for m in model._items(status, "models")} if c]
        classes = sorted(set(classes) | set(self.edit_classes))
        sig = repr(([(m.get("alias"), m.get("class"), m.get("roles"), m.get("enabled"))
                     for m in model._items(status, "models")], classes,
                    sorted((n, modelinfo.key_cell(m), modelinfo.ping_text(m)) for n, m in self.edit_models.items()),
                    sorted(self.ping_busy)))  # only what the panel shows
        if self.edit_state is not None and sig == self.edit_sig:
            return
        self.edit_sig = sig
        self.edit_state = edit.EditState(model._items(status, "models"), classes)
        for w in self.edit_body.winfo_children():
            w.destroy()
        self.edit_rows.clear()
        for c, h in enumerate(("model", "enabled", "roles", "key", "", "ping", "")):
            ttk.Label(self.edit_body, text=h, foreground="#6b7280").grid(row=0, column=c, sticky="w", padx=6)
        for r, (alias, e) in enumerate(self.edit_state.entries.items(), start=1):
            ttk.Label(self.edit_body, text=alias).grid(row=r, column=0, sticky="nw", padx=6, pady=3)
            var = tk.BooleanVar(value=e.enabled)
            ttk.Checkbutton(self.edit_body, text="enabled", variable=var).grid(row=r, column=1, sticky="nw", padx=6)
            self._key_ping_cells(r, alias)
            lb = checkdrop.CheckDrop(self.edit_body, self.edit_state.classes, e.roles, e.primary,
                                     on_change=lambda a=alias: self._edit_roles_changed(a),
                                     on_refuse=lambda why, a=alias: self.edit_msg.set(f"{a}: {why}"))
            lb.grid(row=r, column=2, sticky="nw", padx=6, pady=3)
            self.edit_rows[alias] = (lb, var)

    def _key_ping_cells(self, r: int, alias: str) -> None:
        """KEY (icon, key_ref, present mark, hint) + Key button, PING text + Ping button of one row."""
        info = self.edit_models.get(alias, {})
        ref, mark, hint = modelinfo.key_cell(info)
        kf = ttk.Frame(self.edit_body)
        kf.grid(row=r, column=3, sticky="nw", padx=6, pady=3)
        ttk.Label(kf, text="\U0001F511").pack(side="left")
        ttk.Label(kf, text=ref).pack(side="left", padx=3)
        if mark:
            ttk.Label(kf, text=mark, foreground="#15803d" if mark == "✓" else "#b91c1c",
                      font=("TkDefaultFont", 10, "bold")).pack(side="left")
        if hint:
            ttk.Label(kf, text=hint, foreground="#6b7280").pack(side="left", padx=3)
        ttk.Button(self.edit_body, text="Key ...", width=7,
                   command=lambda a=alias: self.open_key_dialog(a)).grid(row=r, column=4, sticky="nw", padx=2, pady=2)
        busy = alias in self.ping_busy
        pt = "pinging ..." if busy else modelinfo.ping_text(info)
        bad = not busy and info.get("last_ping_ok") is False
        ttk.Label(self.edit_body, text=pt, foreground="#b91c1c" if bad else "", wraplength=300,
                  justify="left").grid(row=r, column=5, sticky="nw", padx=6, pady=3)
        b = ttk.Button(self.edit_body, text="Ping", width=6, command=lambda a=alias: self.ping_model(a))
        b.grid(row=r, column=6, sticky="nw", padx=2, pady=2)
        if busy:
            b.state(["disabled"])

    # ---- Key / Ping buttons -------------------------------------------------------------------
    def open_key_dialog(self, alias: str) -> None:
        base, tok = self.base, self.token

        def submit(ref: str) -> str:
            try:
                client.post_json(base, f"/kiko/v1/models/{alias}/key_ref", {"key_ref": ref}, tok, timeout=15.0)
            except client.Unreachable as e:
                return str(e)  # the server's 400 text (it never echoes the input)
            except client.AuthNeeded:
                return "the management token was refused"
            return ""

        def done(_source: str) -> None:
            self.edit_msg.set(f"{alias}: key reference set")
            self.edit_sig = ""  # rebuild with the new key at the next poll
            self.wake.set()

        keydialog.KeyDialog(self.root, alias, self.edit_models.get(alias, {}).get("key_ref"), submit, done)

    def ping_model(self, alias: str) -> None:
        if alias in self.ping_busy:
            return
        self.ping_busy.add(alias)
        self.edit_msg.set(f"{alias}: pinging ... (up to 40 s)")
        self._edit_refresh_now()
        base, tok = self.base, self.token

        def work() -> None:
            try:
                rep = client.post_json(base, f"/kiko/v1/models/{alias}/ping", {}, tok, timeout=60.0)
                self.ping_done.put((alias, modelinfo.ping_result_line(alias, rep), rep))
            except client.ApiError as e:
                self.ping_done.put((alias, modelinfo.ping_error_line(alias, e.status, e.code, str(e)), None))
            except (client.Unreachable, client.AuthNeeded) as e:
                self.ping_done.put((alias, f"{alias}: ping error - {e}", None))

        threading.Thread(target=work, daemon=True).start()

    def _ping_finished(self, alias: str, text: str, rep: dict[str, Any] | None) -> None:
        self.ping_busy.discard(alias)
        if rep is not None and alias in self.edit_models:
            modelinfo.merge_ping(self.edit_models[alias], rep)
        self.edit_msg.set(text)
        self._edit_refresh_now()
        self.wake.set()

    def _edit_refresh_now(self) -> None:
        if self.last_status is not None:
            self._edit_refresh(self.last_status)

    # ---- Export / Import ----------------------------------------------------------------------
    def open_wizard(self) -> None:
        if self.wiz is not None and self.wiz.winfo_exists():
            self.wiz.lift()
            return
        self.wiz = wizard.Wizard(self.root, exchange.Api.for_server(self.base, self.token))

    def _edit_roles_changed(self, alias: str) -> None:
        """A tick in a drop-down: take it into the state and show the primary role the save would send first."""
        st = self.edit_state
        if st is None or alias not in self.edit_rows:
            return
        lb = self.edit_rows[alias][0]
        if not st.set_roles(alias, lb.selected()):
            lb.set_selected(st.entries[alias].roles, st.entries[alias].primary)

    def _edit_collect(self) -> bool:
        """Copy the widgets into the edit state; True when something differs from the stored state. An empty role
        selection is refused here (the box goes back to the stored roles) with a message."""
        st = self.edit_state
        if st is None:
            return False
        for alias, (lb, var) in self.edit_rows.items():
            why = st.set_roles(alias, lb.selected())
            if why:
                self.edit_msg.set(f"{alias}: {why}")
            lb.set_selected(st.entries[alias].roles, st.entries[alias].primary)
            st.set_enabled(alias, var.get())
        return st.dirty()

    def edit_cancel(self) -> None:
        if self.edit_busy:
            return  # a save is running; its result line follows
        if self.edit_state is not None:
            self.edit_state.reset()
        self.edit_state = None  # the next poll rebuilds the panel from the DB
        self.edit_msg.set("cancelled; nothing was written")
        self.wake.set()

    def edit_save(self) -> None:
        if self.edit_busy:
            return  # one save at a time; the running one owns the edit state
        if self.edit_state is None or not self._edit_collect():
            self.edit_msg.set("nothing changed")
            return
        state, base, key = self.edit_state, self.base, self.token
        self.edit_busy = True
        self.edit_msg.set("saving ... (enabling a model pings it first)")

        def work() -> None:
            n, errs = state.save(lambda path, body: client.post_json(base, path, body, key))
            text = f"{n} model{'s' if n != 1 else ''} changed" + (f"; {' | '.join(errs)}" if errs else "")
            self.edit_done.put(text)  # Tk is only touched from the Tk thread (_drain)
            self.wake.set()

        threading.Thread(target=work, daemon=True).start()

    def _edit_saved(self, text: str) -> None:
        self.edit_busy = False
        self.edit_state = None
        self.edit_msg.set(text)
        self.wake.set()

    # ---- window / tray ------------------------------------------------------------------------
    def open_window(self) -> None:
        self.root.deiconify()
        self.root.lift()

    def close_window(self) -> None:
        if self.has_tray:
            self.root.withdraw()  # keep living in the tray
        else:
            self.quit()

    def chain_action(self, action: str) -> None:
        """Start/Stop of the installed chain (kiko_chain.py run mode as our child / --stop of that child) in a thread; the banner shows the result."""
        if self.chain is None:
            return
        self.banner.set(f"{action} chain ...")

        def work() -> None:
            ok, msg = self.chain.run(action)
            self.notes.put(f"{action}: {'ok' if ok else 'FAILED'} {msg}".strip())
            self.wake.set()

        threading.Thread(target=work, daemon=True).start()

    def copy_token(self) -> None:
        tok = self.key
        if tok:
            self.root.clipboard_clear()
            self.root.clipboard_append(tok)
            self.banner.set("API token copied to the clipboard")

    def open_web(self) -> None:
        webbrowser.open(self.base + "/ui")

    def quit(self) -> None:
        if self.chain is not None:
            self.chain.quit()  # ends the chain this tray started (never a foreign one)
        self.stop.set()
        self.wake.set()
        if self.has_tray:
            try:
                self.root.tk.call("tk", "systray", "destroy")
            except tk.TclError:
                pass
        self.root.destroy()

    # ---- schema v13: Model list, Backends, Accounts -----------------------------------------------------

    def run(self, work: Any, done: Any) -> None:
        """``work()`` off the Tk thread; ``done(result or exception)`` back on it (through ``jobs``)."""
        def job() -> None:
            try:
                res: Any = work()
            except Exception as e:  # the server's message (client.ApiError) or unreachable
                res = e
            self.jobs.put((done, res))
            self.wake.set()  # a fresh poll shows the change

        threading.Thread(target=job, daemon=True).start()

    def note(self, text: str) -> None:
        self.notes.put(text)

    def _v13_refresh(self) -> None:
        try:
            self.models_panel.update_data(self.models_list, self.backends_data)
            self.backends_panel.update_data(self.backends_data)
            backendsui.account_submenus(self.acc_menu, self.accounts_data, self.switch_account, self._acc_bar_cache)
            if self.tray_menu is not None:
                backendsui.account_submenus(self.tray_menu, self.accounts_data, self.switch_account, self._acc_cache)
        except tk.TclError:
            pass

    def switch_account(self, vendor: str, backend: str) -> None:
        """The manual account switch (tray menu / Accounts menu); the server logs it. Nothing switches by itself."""
        path, body = backendsview.switch_request(vendor, backend)
        self.run(lambda: client.post_json(self.base, path, body, self.token),
                 lambda res: self.note(f"account {vendor}: {res}" if isinstance(res, Exception)
                                       else f"account {vendor} -> {backend}"))

    def open_tab(self, panel: Any) -> None:
        self.open_window()
        try:
            self.nb.select(panel)
        except tk.TclError:
            pass

    def _setup_tray(self) -> None:
        """Tk 9: ``tk systray create|configure|exists|destroy``. Tk 8.6 has none: no tray, window only."""
        try:
            self.root.tk.call("tk", "systray", "exists")
        except tk.TclError:
            return
        menu = tk.Menu(self.root, tearoff=0)
        self.tray_menu = menu  # "<Vendor> account >" submenus are inserted at the top on each poll
        menu.add_command(label="Models...", command=lambda: self.open_tab(self.models_panel))
        menu.add_command(label="Backends...", command=lambda: self.open_tab(self.backends_panel))
        menu.add_command(label="Open window", command=self.open_window)
        menu.add_command(label="Open web UI in browser", command=self.open_web)
        if self.chain is not None:
            menu.add_separator()
            menu.add_command(label="Start chain", command=lambda: self.chain_action("start"))
            menu.add_command(label="Stop chain", command=lambda: self.chain_action("stop"))
        if self.key:
            menu.add_command(label="Copy API token", command=self.copy_token)
        menu.add_separator()
        menu.add_command(label="Quit", command=self.quit)
        # Start/Stop go through kiko_chain.py of the installed chain (see chain_action); standalone: not offered.

        def popup() -> None:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

        try:
            self.root.tk.call("tk", "systray", "create", "-image", str(self.icons["unknown"]),
                              "-text", "kiko-lite", "-button1", self.root.register(self.open_window),
                              "-button3", self.root.register(popup))
        except tk.TclError:
            return
        self.has_tray = True

    def _tray_update(self, state: str, tip: str) -> None:
        if self.has_tray:
            try:
                self.root.tk.call("tk", "systray", "configure", "-image", str(self.icons[state]), "-text", tip[:127])
            except tk.TclError:
                pass
