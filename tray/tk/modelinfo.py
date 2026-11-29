# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Key and ping columns of the "Edit models" tab (no Tk): text for the cells, the key_ref dialog rules and the
ping result lines. Data = ``GET /kiko/v1/models`` (key_ref, key_present, key_hint, last_ping_*); never a key value."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

SOURCES = ("bare", "env", "keystore", "dotenv")  # bare = NAME alone: env, then keystore, then .env
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")  # NOSONAR ASCII on purpose: Python's \w and \d also match non-ASCII letters and digits


def key_cell(m: dict[str, Any]) -> tuple[str, str, str]:
    """(key_ref text, present mark, hint text) of one /kiko/v1/models row. Mark: check / cross / "" (no key_ref)."""
    ref = m.get("key_ref")
    if not ref:
        return "no key set", "", ""
    hint = m.get("key_hint")
    return str(ref), ("✓" if m.get("key_present") else "✗"), (f"…{hint}" if hint else "")


def split_ref(ref: str | None) -> tuple[str, str]:
    """key_ref -> (source, name) for the dialog; unknown / empty -> ("bare", "")."""
    if not ref:
        return "bare", ""
    src, sep, name = str(ref).partition(":")
    if sep and src in SOURCES[1:]:
        return src, name
    return "bare", str(ref)


def build_ref(source: str, name: str) -> tuple[str, str]:
    """(key_ref, "") or ("", reason). The name is checked here too, so a typo never costs a round trip; a text that
    looks like a key value is refused WITHOUT being echoed (the server does the same)."""
    name = name.strip()
    if source not in SOURCES:
        return "", "choose a source"
    if not name:
        return "", "type the key NAME (not the key itself)"
    if not NAME_RE.match(name):
        return "", "that is not a valid NAME (letters, digits, _; at most 64; it must not be the key value)"
    return (name if source == "bare" else f"{source}:{name}"), ""


def _clock(iso: Any) -> str:
    try:
        dt = datetime.fromisoformat(str(iso))
    except ValueError:
        return "?"
    if dt.tzinfo is not None:
        dt = dt.astimezone()
    return dt.strftime("%H:%M" if dt.date() == datetime.now(dt.tzinfo).date() else "%Y-%m-%d %H:%M")


def ping_text(m: dict[str, Any]) -> str:
    """"last checked 12:00 - ✓ 340 ms", "last checked 12:00 - ✗ <error>" or "never checked"."""
    at = m.get("last_ping_at")
    if not at or m.get("last_ping_ok") is None:
        return "never checked"
    if m.get("last_ping_ok"):
        ms = m.get("last_ping_ms")
        res = "✓" + (f" {int(ms)} ms" if isinstance(ms, (int, float)) else "")
    else:
        res = "✗ " + str(m.get("last_ping_error") or "no answer")
    return f"last checked {_clock(at)} - {res}"


def ping_result_line(alias: str, reply: dict[str, Any]) -> str:
    """One status line from a POST .../ping reply."""
    if reply.get("ok"):
        return f"{alias}: ping ok, {reply.get('ms', '?')} ms"
    return f"{alias}: ping failed - {reply.get('error') or 'no answer'}"


def ping_error_line(alias: str, status: int, code: str, message: str) -> str:
    if status == 409 and code == "cap_reached":
        return f"{alias}: not pinged - the monthly cap is reached (nothing was sent)"
    return f"{alias}: ping error - {message}"


def merge_ping(m: dict[str, Any], reply: dict[str, Any]) -> None:
    """Show a fresh ping at once (the next poll brings the stored values)."""
    m["last_ping_at"], m["last_ping_ok"] = reply.get("at"), bool(reply.get("ok"))
    m["last_ping_ms"], m["last_ping_error"] = reply.get("ms"), reply.get("error")
