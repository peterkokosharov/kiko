# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Edit state of the "Edit models" tab (no Tk): the panel state -> management API updates.

Nothing is written until ``save`` is called; ``cancel`` / ``reset`` drop every change. A model keeps at least one
role; the primary role is the first one of the stored list while it stays selected, else the first selected one
(in class order). Enabling a model is asked of the server, which pings it first and may refuse (the refusal text
is reported and that model stays disabled in the panel).
"""
from __future__ import annotations

from typing import Any, Callable

Poster = Callable[[str, dict[str, Any]], Any]  # (path, body) -> parsed reply; raises on HTTP/connection errors


class Entry:
    def __init__(self, alias: str, roles: list[str], enabled: bool, primary: str) -> None:
        self.alias, self.enabled0, self.primary0 = alias, enabled, primary
        self.roles0 = list(dict.fromkeys(roles)) or [primary]
        self.roles = set(self.roles0)
        self.enabled = enabled

    @property
    def primary(self) -> str:
        """The primary of the current selection: the stored one while still selected, else the first selected."""
        if self.primary0 in self.roles:
            return self.primary0
        return next((r for r in self.roles0 if r in self.roles), min(self.roles) if self.roles else "")

    def role_list(self, classes: list[str]) -> list[str]:
        """Roles to send: primary first, the rest in class order (unknown-to-the-list roles last, sorted)."""
        order = {c: i for i, c in enumerate(classes)}
        rest = sorted((r for r in self.roles if r != self.primary), key=lambda r: (order.get(r, len(order)), r))
        return [self.primary] + rest

    def roles_dirty(self) -> bool:
        return self.roles != set(self.roles0)

    def enabled_dirty(self) -> bool:
        return self.enabled != self.enabled0

    def dirty(self) -> bool:
        return self.roles_dirty() or self.enabled_dirty()


class EditState:
    def __init__(self, status_models: list[dict[str, Any]], classes: list[str]) -> None:
        """status_models: the ``models`` of /ui/api/status (alias, class, roles, enabled); classes: all class names."""
        self.classes = list(classes)
        self.entries: dict[str, Entry] = {}
        for m in status_models:
            if not isinstance(m, dict) or not m.get("alias"):
                continue
            primary = m.get("class") or ""
            roles = [r for r in (m.get("roles") or []) if isinstance(r, str)] or ([primary] if primary else [])
            if not primary and roles:
                primary = roles[0]
            self.entries[str(m["alias"])] = Entry(str(m["alias"]), roles, bool(m.get("enabled")), primary)
        for e in self.entries.values():  # a role the class list does not know is still shown
            for r in e.roles0:
                if r not in self.classes:
                    self.classes.append(r)

    # ---- edits ----------------------------------------------------------------------------------
    def set_roles(self, alias: str, roles: set[str] | list[str]) -> str:
        """Apply a new selection. "" = taken; otherwise the reason it was refused (selection unchanged)."""
        e = self.entries[alias]
        chosen = {r for r in roles if r in self.classes}
        if not chosen:
            return "a model keeps at least one role"
        e.roles = chosen
        return ""

    def set_enabled(self, alias: str, enabled: bool) -> None:
        self.entries[alias].enabled = bool(enabled)

    def dirty_aliases(self) -> list[str]:
        return [a for a, e in self.entries.items() if e.dirty()]

    def dirty(self) -> bool:
        return bool(self.dirty_aliases())

    def reset(self) -> None:
        """Cancel: back to the stored state."""
        for e in self.entries.values():
            e.roles, e.enabled = set(e.roles0), e.enabled0

    # ---- save -----------------------------------------------------------------------------------
    def plan(self) -> list[tuple[str, dict[str, Any]]]:
        """The API calls a save would make, in order: roles first, then enabled (a disable goes before nothing else
        matters; enable last because it pings)."""
        calls: list[tuple[str, dict[str, Any]]] = []
        for alias in self.dirty_aliases():
            e = self.entries[alias]
            if e.roles_dirty():
                calls.append((f"/kiko/v1/models/{alias}/roles",
                              {"roles": e.role_list(self.classes), "primary": e.primary}))
        for alias in self.dirty_aliases():
            e = self.entries[alias]
            if e.enabled_dirty():
                calls.append((f"/kiko/v1/models/{alias}/enabled", {"enabled": e.enabled}))
        return calls

    def save(self, post: Poster) -> tuple[int, list[str]]:
        """Run the plan. Returns (models changed, error lines). Every part that was written becomes the stored state;
        a part that failed (server refusal, e.g. a model that does not answer its ping, or a connection error) is put
        back to the stored value, so the panel shows the truth and the other models are still saved."""
        done: set[tuple[str, str]] = set()
        errors: list[str] = []
        for path, body in self.plan():
            _, _, _, _, alias, part = path.split("/")
            try:
                post(path, body)
                done.add((alias, part))
            except Exception as ex:
                errors.append(f"{alias}: {ex}")
        changed: set[str] = set()
        for alias, e in self.entries.items():
            if (alias, "roles") in done:
                e.roles0, e.primary0 = e.role_list(self.classes), e.primary
                changed.add(alias)
            else:
                e.roles = set(e.roles0)
            if (alias, "enabled") in done:
                e.enabled0 = e.enabled
                changed.add(alias)
            else:
                e.enabled = e.enabled0
        return len(changed), errors
