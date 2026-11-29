# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Model rules and routes for the tray's model dialog (Add / Edit / Delete; docs/API-CONTRACT.md).

* ``check_model_confidential``: a model's own ``confidential_ok`` may only lower its backend's value (design
  2026-11-28 sec. 1: "NULL = the backend's value; 0 overrides"). A model that says ``confidential_ok = 1`` on a
  backend that may log or train on data (``confidential_ok = 0``) would enter WORK failover chains: refused with
  ``not_confidential``.
* ``last_role_holders``: the roles for which a model is the only ENABLED model; deleting it would leave class
  routing for those roles without a model, so ``POST .../delete`` refuses (409 ``last_of_role``) unless the body
  says ``{"force": true}``.
* ``GET /kiko/v1/key_status?ref=<key reference>``: is a key stored under that reference (present / legacy only;
  never the value, never a hint).
"""
from __future__ import annotations

import sqlite3
from typing import Any

from kikolib.server import JsonResponse, Request

from . import keys as key_names

_NO_STORE = {"Cache-Control": "no-store"}


def check_model_confidential(con: sqlite3.Connection, alias: str) -> None:
    """BackendRuleError ``not_confidential`` when the stored row of ``alias`` sets confidential_ok = 1 while its
    backend has confidential_ok = 0. Call it inside the write transaction, after the change (it rolls back)."""
    from . import backends as B
    row = con.execute("SELECT m.confidential_ok, b.confidential_ok, b.name FROM models m JOIN backends b"
                      " ON b.name = m.backend WHERE m.alias = ?", (alias,)).fetchone()
    if row is not None and row[0] is not None and int(row[0]) == 1 and not row[1]:
        raise B.BackendRuleError("not_confidential", f"backend {row[2]} may log or train on data (confidential_ok "
                                                     f"off); a model on it cannot set confidential_ok on - leave it "
                                                     f"empty (the backend's value) or off")


def _roles(row: dict[str, Any]) -> list[str]:
    return list(row.get("roles") or [row.get("model_class") or "SONNET"])


def last_role_holders(db: Any, alias: str) -> list[str]:
    """Roles of ``alias`` (in its order, primary first) that no OTHER enabled model has; [] for a disabled or
    unknown model (deleting it changes no routing)."""
    rows = db.models()
    me = next((r for r in rows if r.get("alias") == alias), None)
    if me is None or not me.get("enabled"):
        return []
    others = {c for r in rows if r.get("alias") != alias and r.get("enabled") for c in _roles(r)}
    return [c for c in _roles(me) if c not in others]


def delete_model(api: Any, req: Request) -> JsonResponse:
    """``POST /kiko/v1/models/{name}/delete`` ``{}`` or ``{"force": true}``: 409 ``last_of_role`` while the model is
    the last enabled one of a role (the reply's message names the roles), unless forced."""
    from . import management as M  # late: management imports this module
    name = req.params.get("name", "")
    if not M._NAME.fullmatch(name):
        return M._err(400, "bad_request", M._MSG_BAD_MODEL_NAME)
    body = api._body(req) or {}
    if api.db.get_model(name) is None:
        return M._err(404, "not_found", f"unknown model {name}")
    last = [] if body.get("force") is True else last_role_holders(api.db, name)
    if last:
        word = "role" if len(last) == 1 else "roles"
        return M._err(409, "last_of_role", f"{name} is the last enabled model with the {word} {', '.join(last)}: "
                                           f"after the delete, requests for {', '.join(last)} find no model. "
                                           f"Disable it instead, or delete it anyway")
    if not api.db.delete_model(name):
        return M._err(404, "not_found", f"unknown model {name}")
    api.on_change()
    return JsonResponse({"name": name, "deleted": True})


def key_status(api: Any, req: Request) -> JsonResponse:
    """``GET /kiko/v1/key_status?ref=/free/NVIDIA_API_KEY``: ``{"key_ref", "present", "legacy"}``. 400
    ``bad_key_ref`` for a reference that is not one (the message never repeats the text)."""
    from . import management as M
    try:
        source, profile, name = key_names.parse_key_ref(req.query.get("ref", ""))
    except ValueError as e:
        return M._err(400, "bad_key_ref", str(e))
    ref = key_names.format_key_ref(source, name, profile)
    st = key_names.key_status(ref, api.env_file)
    return JsonResponse({"key_ref": ref, "present": bool(st["present"]), "legacy": bool(st.get("legacy"))},
                        headers=_NO_STORE)
