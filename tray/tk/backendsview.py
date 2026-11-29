# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Tk-free logic of the backends work (docs/design/2026-11-28-backends-and-routing.md, UX variant A).

* the compact Models table (Alias | Backend | Status | Last check) with search and a Backend filter;
* the per-model dialog (tabs General, Key, Limits, Test): form state -> management API bodies;
* the Backends panel rows and the backend dialog body;
* the Accounts switch of the tray menu (from ``GET /kiko/v1/accounts``).

Key values never pass here: the Key tab sets only a reference (``/<profile>/NAME``, ``env:NAME`` ...).
"""
from __future__ import annotations

import re
from typing import Any

from . import modelinfo

MODEL_COLS = ("alias", "backend", "status", "last check")
BACKEND_COLS = ("name", "kind", "profile", "base / port", "managed", "status")
ALIAS = re.compile(r"[A-Za-z0-9._:-]{1,64}\Z")
KINDS = ("provider", "openai_compat", "local_proxy", "cli_gateway")
PROFILES = ("", "WORK", "PERSONAL", "FREE")


def _clock(iso: Any) -> str:
    return modelinfo._clock(iso) if iso else ""


def status_text(m: dict[str, Any]) -> str:
    """"ok 12:01", "down: not logged in" (a red status always shows its reason), "never checked"."""
    if m.get("backend_status") == "down":
        return "down: backend"
    ok = m.get("last_ping_ok")
    at = _clock(m.get("last_ping_at"))
    if ok is None:
        return m.get("status") or "never checked"
    if ok:
        return f"ok {at}".strip()
    return f"down: {m.get('last_ping_error') or 'no answer'}"[:80]


def model_rows(models: list[dict[str, Any]]) -> list[tuple[str, str, str, str]]:
    """The compact table, one row per model (``GET /kiko/v1/models``), in the server's order."""
    out = []
    for m in models:
        last = _clock(m.get("last_ping_at"))
        if last and m.get("last_ping_ms") is not None:
            last += f" {m['last_ping_ms']}ms"
        out.append((str(m.get("alias") or m.get("name") or ""), str(m.get("backend") or "-"), status_text(m), last))
    return out


def filter_rows(rows: list[tuple[str, ...]], search: str = "", backend: str = "") -> list[tuple[str, ...]]:
    """Type-to-search over every column (case-insensitive), plus the Backend filter ("" = all)."""
    s = search.strip().lower()
    return [r for r in rows if (not backend or r[1] == backend) and (not s or any(s in c.lower() for c in r))]


def backend_names(backends: list[dict[str, Any]]) -> list[str]:
    return [str(b["name"]) for b in backends if b.get("name")]


class ModelForm:
    """The per-model dialog. ``original`` is the ``GET /kiko/v1/models`` row (None = Add)."""

    def __init__(self, original: dict[str, Any] | None = None) -> None:
        o = original or {}
        self.original = original
        self.values: dict[str, Any] = {
            "alias": o.get("alias") or o.get("name") or "", "backend": o.get("backend") or "",
            "upstream_model": o.get("upstream_model") or "", "roles": list(o.get("roles") or []),
            "key_ref": o.get("key_ref") or "", "context_window": o.get("context_window"),
            "max_output": o.get("max_output"), "confidential_ok": o.get("confidential_ok", True)}

    def set(self, name: str, value: Any) -> None:
        self.values[name] = value

    def problems(self) -> list[str]:
        v = self.values
        out = []
        if not ALIAS.match(str(v["alias"])):
            out.append("Alias: 1 to 64 letters, digits, '.', '_', ':' or '-' (no '/')")
        if not v["backend"]:
            out.append("Backend: choose one")
        if not str(v["upstream_model"]).strip() or any(c.isspace() for c in str(v["upstream_model"])):
            out.append("Upstream model: an id without spaces")
        if not v["roles"]:
            out.append("Roles: at least one")
        ref = str(v["key_ref"] or "").strip()
        if ref.startswith("/"):
            parts = ref.split("/")
            if len(parts) != 3 or parts[1].lower() not in ("work", "personal", "free") or                     not modelinfo.NAME_RE.match(parts[2]):
                out.append("Key: a path is /<profile>/NAME (profile work, personal or free), never the key itself")
        elif ref:
            _, why = modelinfo.build_ref(*modelinfo.split_ref(ref))
            if why:
                out.append("Key: " + why)
        for f in ("context_window", "max_output"):
            x = v[f]
            if x not in (None, "") and (not str(x).isdigit() or int(x) <= 0):
                out.append(f"Limits: {f.replace('_', ' ')} must be a positive whole number")
        return out

    def _norm(self) -> dict[str, Any]:
        v = dict(self.values)
        for f in ("context_window", "max_output"):
            v[f] = int(v[f]) if v[f] not in (None, "") else None
        v["key_ref"] = str(v["key_ref"] or "").strip() or None
        v["upstream_model"] = str(v["upstream_model"]).strip()
        return v

    def create_body(self) -> dict[str, Any]:
        v = self._norm()
        body = {k: v[k] for k in ("alias", "backend", "upstream_model", "roles")}
        for k in ("key_ref", "context_window", "max_output"):
            if v[k] is not None:
                body[k] = v[k]
        if v["confidential_ok"] is False:
            body["confidential_ok"] = False
        return body

    def update_body(self) -> dict[str, Any]:
        """Only what changed (``POST /kiko/v1/models/{name}``); a changed backend / upstream disables the model."""
        o = ModelForm(self.original)._norm()
        v = self._norm()
        return {k: v[k] for k in ("alias", "backend", "upstream_model", "roles", "key_ref", "context_window",
                                  "max_output", "confidential_ok") if v[k] != o[k]}

    def retargets(self) -> bool:
        b = self.update_body()
        return "backend" in b or "upstream_model" in b


def backend_rows(backends: list[dict[str, Any]]) -> list[tuple[str, ...]]:
    out = []
    for b in backends:
        base = str(b.get("base_url") or "")
        if b.get("kind") in ("cli_gateway", "local_proxy") and b.get("port"):
            base = f"127.0.0.1:{b['port']}"
        else:
            base = re.sub(r"^https?://", "", base)[:40]
        prof = (b.get("profile") or "-") + ("" if b.get("confidential_ok", True) else " !c")
        managed = "-"
        if b.get("managed"):
            managed = "auto" if b.get("autostart") else "yes"
        st = b.get("status") or "-"
        if st != "ok" and b.get("status_error"):
            st = f"{st}: {b['status_error']}"[:60]
        elif st == "ok" and b.get("status_at"):
            st = f"ok {_clock(b['status_at'])}" + (f" {b['status_ms']}ms" if b.get("status_ms") is not None else "")
        if not b.get("enabled", True):
            st = "disabled"
        out.append((str(b.get("name")), str(b.get("kind")), prof, base, managed, st))
    return out


def backend_body(values: dict[str, Any], original: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[str]]:
    """(body, problems) for ``POST /kiko/v1/backends`` (Add: with name) or ``.../{name}`` (Edit: changed fields)."""
    problems = []
    v = dict(values)
    if original is None and not re.match(r"[a-z][a-z0-9-]{0,31}\Z", str(v.get("name") or "")):
        problems.append("Name: lower case letters, digits or '-', starting with a letter")
    if v.get("kind") not in KINDS:
        problems.append("Kind: choose one")
    if v.get("profile") not in PROFILES:
        problems.append("Profile: WORK, PERSONAL, FREE or empty")
    if v.get("port") not in (None, "") and not str(v.get("port")).isdigit():
        problems.append("Port: a number")
    body: dict[str, Any] = {}
    for k in ("kind", "base_url", "key_ref", "profile", "launcher", "port", "note"):
        x = v.get(k)
        if x in ("", None):
            x = None
        elif k == "port":
            x = int(x)
        if original is None or x != original.get(k):
            if original is None and x is None:
                continue
            body[k] = x
    for k in ("confidential_ok", "allow_env_keys", "managed", "autostart", "enabled"):
        if k in v and (original is None or bool(v[k]) != bool(original.get(k))):
            body[k] = bool(v[k])
    if original is None:
        body["name"] = v.get("name")
    return body, problems


def account_menu(accounts: dict[str, Any] | None) -> list[tuple[str, list[tuple[str, str, bool, bool]]]]:
    """``[(vendor, [(backend, label, active, enabled), ...]), ...]`` for the tray's account submenus."""
    out = []
    for a in (accounts or {}).get("accounts", []) if isinstance(accounts, dict) else []:
        items = []
        for b in a.get("backends", []):
            label = f"{b['name']} ({b.get('profile') or '-'})" + ("" if b.get("enabled") else " - disabled")
            if b.get("status") and b.get("status") != "ok":
                label += f" - {b['status']}"
            items.append((b["name"], label, b["name"] == a.get("active"), bool(b.get("enabled"))))
        out.append((str(a.get("vendor")), items))
    return out


def switch_request(vendor: str, backend: str) -> tuple[str, dict[str, Any]]:
    return f"/kiko/v1/accounts/{vendor}/active", {"backend": backend, "source": "tray"}
