# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Export / Import wizard logic (no Tk): the API calls, the diff and doctor texts. The window is ``wizard.py``.

``Api`` takes three callables so tests can fake the server:
get_raw(path, timeout) -> bytes, post_raw(path, data, timeout) -> bytes, get_json(path, timeout) -> dict.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from . import client

FORMATS = (("xml", "kiko XML"), ("yaml", "kiko YAML"), ("litellm", "LiteLLM config.yaml"))
DEFAULT_NAMES = {"xml": "kiko-models.xml", "yaml": "kiko-models.yaml", "litellm": "config.yaml"}
EXT_TYPES = {"xml": [("kiko XML", "*.xml")], "yaml": [("YAML", "*.yaml *.yml")], "litellm": [("YAML", "*.yaml *.yml")]}
SEVERITIES = ("error", "warning", "info")
DOCTOR_TIMEOUT = 15.0
DOCTOR_PING_TIMEOUT = 600.0  # about 40 s per 4 models that do not answer


def guess_format(filename: str) -> str:
    """A format preselected from the file name; "" = no idea."""
    n = filename.lower().replace("\\", "/").rsplit("/", 1)[-1]
    if n.endswith(".xml"):
        return "xml"
    if n.endswith((".yaml", ".yml")):
        return "litellm" if n.startswith("config") else "yaml"
    return ""


class Api:
    def __init__(self, get_raw: Callable[[str, float], bytes], post_raw: Callable[[str, bytes, float], bytes],
                 get_json: Callable[[str, float], Any]) -> None:
        self.get_raw, self.post_raw, self.get_json = get_raw, post_raw, get_json

    @classmethod
    def for_server(cls, base: str, token: str) -> "Api":
        return cls(lambda p, t: client.request_raw(base, "GET", p, token, None, timeout=t),
                   lambda p, d, t: client.request_raw(base, "POST", p, token, d, timeout=t),
                   lambda p, t: client.get_json(base, p, token, t))

    def export(self, fmt: str) -> bytes:
        return self.get_raw(f"/kiko/v1/export?format={fmt}", 30.0)

    def import_(self, fmt: str, data: bytes, dry_run: bool, allow_retarget: bool = False,
                prune: bool = False) -> dict[str, Any]:
        """The server's report. A refusal (HTTP 400 with the report in its body) is returned as the report too, so the
        window shows the errors in the same list; any other failure raises."""
        q = f"/kiko/v1/import?format={fmt}&dry_run={1 if dry_run else 0}"
        q += ("&allow_retarget=1" if allow_retarget else "") + ("&prune=1" if prune else "")
        try:
            rep = json.loads(self.post_raw(q, data, 60.0).decode("utf-8"))
        except client.ApiError as e:
            if isinstance(e.body, dict) and "errors" in e.body:
                rep = e.body
            else:
                rep = {"errors": [str(e)]}
        return rep if isinstance(rep, dict) else {"errors": ["unexpected answer"]}

    def doctor(self, ping: bool = False) -> dict[str, Any]:
        return self.get_json("/kiko/v1/doctor" + ("?ping=1" if ping else ""),
                             DOCTOR_PING_TIMEOUT if ping else DOCTOR_TIMEOUT)


def _name(i: Any) -> str:
    return str(i.get("name", "?")) if isinstance(i, dict) else str(i)


def render_diff(rep: dict[str, Any]) -> list[tuple[str, str]]:
    """The import report as (tag, text) lines; tags: head add chg same del loss err note."""
    out: list[tuple[str, str]] = []
    errors = [str(e) for e in rep.get("errors") or []]
    added, changed = rep.get("added") or [], rep.get("changed") or []
    same, removed = rep.get("unchanged") or [], rep.get("removed") or []
    applied = bool(rep.get("applied"))
    out += [("err", f"ERROR: {e}") for e in errors]
    if errors:
        out.append(("note", "Nothing was written."))
    out.append(("head", ("Applied" if applied else "Preview") + f": {len(added)} added, {len(changed)} changed, "
                f"{len(same)} unchanged, {len(removed)} {'deleted' if applied else 'not in the file'}"))
    for a in added:
        roles = ", ".join(a.get("roles") or []) if isinstance(a, dict) else ""
        tgt = a.get("model", "") if isinstance(a, dict) else ""
        out.append(("add", f"+ {_name(a)}  ->  {tgt}" + (f"  [{roles}]" if roles else "") + "  (added disabled)"))
    for c in changed:
        f = ", ".join(str(x) for x in (c.get("fields") or [])) if isinstance(c, dict) else ""
        out.append(("chg", f"~ {_name(c)}  changes: {f or '?'}"))
    out += [("same", f"= {_name(n)}") for n in same]
    out += [("del", f"- {_name(n)}  ({'deleted' if applied else 'deleted only with the delete option'})") for n in removed]
    out += [("loss", f"! lost in this format: {x}") for x in rep.get("losses") or []]
    if applied and rep.get("backup"):
        out.append(("note", f"Backup of the database: {rep['backup']}"))
    return out


def can_apply(rep: dict[str, Any] | None, prune: bool = False) -> bool:
    """Apply is offered after an error-free dry run that would add or change something (or delete, when asked to)."""
    return bool(rep) and not rep.get("errors") and bool(
        rep.get("added") or rep.get("changed") or (prune and rep.get("removed")))


def render_doctor(rep: dict[str, Any]) -> list[tuple[str, str]]:
    """The doctor report as (tag, text) lines, problems grouped by severity (tag = severity, or head / ok)."""
    s = rep.get("summary") or {}
    out: list[tuple[str, str]] = [("head", f"{s.get('models', '?')} models, {s.get('enabled', '?')} enabled, "
                                  f"{s.get('keys_missing', 0)} keys missing, {s.get('errors', 0)} errors, "
                                  f"{s.get('warnings', 0)} warnings" + ("  (live ping done)" if rep.get("live_ping") else ""))]
    probs = [p for p in rep.get("problems") or [] if isinstance(p, dict)]
    for sev in SEVERITIES:
        group = [p for p in probs if p.get("severity", "info") == sev]
        if group:
            out.append((sev, f"{sev.upper()} ({len(group)})"))
            out += [(sev, f"   {p.get('model') or '-'}: {p.get('message', p.get('code', ''))}  [{p.get('code', '')}]")
                    for p in group]
    if not probs:
        out.append(("ok", "No problems found."))
    return out


class Wizard:
    """Step logic. Pages: "choose" (what to do + format), then "export", "import" or "doctor"."""
    MODES = ("export", "import", "doctor")

    def __init__(self, api: Api) -> None:
        self.api = api
        self.mode, self.fmt = "export", "xml"
        self.step = 0
        self.data: bytes | None = None
        self.report: dict[str, Any] | None = None  # the last preview of the current file / format / options

    def pages(self) -> list[str]:
        return ["choose", self.mode]

    def next(self) -> str:
        self.step = min(self.step + 1, 1)
        return self.pages()[self.step]

    def back(self) -> str:
        self.step, self.report = 0, None
        return "choose"

    def load_file(self, data: bytes) -> None:
        self.data, self.report = data, None

    def dry_run(self, retarget: bool, prune: bool) -> dict[str, Any]:
        if self.data is None:
            raise ValueError("pick a file first")
        self.report = self.api.import_(self.fmt, self.data, True, retarget, prune)
        return self.report

    def apply(self, retarget: bool, prune: bool) -> dict[str, Any]:
        if self.data is None or not can_apply(self.report, prune):
            raise ValueError("run the preview first")
        rep = self.api.import_(self.fmt, self.data, False, retarget, prune)
        self.report = None  # an applied import is not applied twice
        return rep
