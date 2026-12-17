# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""A line-preserving editor for ``logs.ini`` (``configparser`` would drop every comment).

It changes only the line of the key it sets, appends a new key at the end of its section, appends a new section at
the end of the file, and never reorders anything. ``write_checked`` validates the result with ``parse_text`` first
(refused = file untouched), keeps ``logs.ini.bak`` and replaces the file atomically.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from pathlib import Path

from .config import parse_text
from .model import LogConfig

_SECTION = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_KEY = re.compile(r"^(\s*)([^\s=:#;\[][^=:]*?)(\s*[=:]\s*)(.*)$")


def _split(text: str) -> tuple[list[str], str]:
    eol = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n").split("\n"), eol


def _join(lines: list[str], eol: str) -> str:
    return eol.join(lines)


def _section_range(lines: list[str], section: str) -> tuple[int, int] | None:
    """(header index, index after the last line of the section) or None."""
    start = None
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m and start is not None:
            return start, i
        if m and m.group(1).strip() == section:
            start = i
    return (start, len(lines)) if start is not None else None


def _last_content(lines: list[str], start: int, end: int) -> int:
    """Index of the last key or continuation line of a section (the header when it has none)."""
    last = start
    for i in range(start + 1, end):
        stripped = lines[i].strip()
        if stripped and not stripped.startswith(("#", ";")):
            last = i
    return last


def _key_line(lines: list[str], start: int, end: int, key: str) -> int | None:
    for i in range(start + 1, end):
        m = _KEY.match(lines[i])
        if m and m.group(2).strip() == key and not lines[i].lstrip().startswith(("#", ";")):
            return i
    return None


def set_key(text: str, section: str, key: str, value: str) -> str:
    """Set ``key = value`` in ``[section]`` (the section is created at the end of the file when missing)."""
    lines, eol = _split(text)
    rng = _section_range(lines, section)
    if rng is None:
        return add_section(text, section, {key: value})
    start, end = rng
    at = _key_line(lines, start, end, key)
    if at is None:
        lines.insert(_last_content(lines, start, end) + 1, f"{key} = {value}")
        return _join(lines, eol)
    m = _KEY.match(lines[at])
    assert m is not None
    lines[at] = f"{m.group(1)}{m.group(2)}{m.group(3)}{value}"
    drop = at + 1                       # an indented continuation of the old value goes with it
    while drop < end and lines[drop][:1] in (" ", "\t") and lines[drop].strip() and \
            not lines[drop].strip().startswith(("#", ";")):
        drop += 1
    del lines[at + 1:drop]
    return _join(lines, eol)


def remove_key(text: str, section: str, key: str) -> str:
    lines, eol = _split(text)
    rng = _section_range(lines, section)
    at = _key_line(lines, *rng, key) if rng else None
    if at is not None:
        del lines[at]
    return _join(lines, eol)


def add_section(text: str, section: str, pairs: Mapping[str, str]) -> str:
    """Append ``[section]`` with ``pairs`` at the end of the file (after one blank line)."""
    lines, eol = _split(text)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines:
        lines.append("")
    lines.append(f"[{section}]")
    lines.extend(f"{k} = {v}" for k, v in pairs.items())
    lines.append("")
    return _join(lines, eol)


def has_section(text: str, section: str) -> bool:
    return _section_range(_split(text)[0], section) is not None


def remove_section(text: str, section: str) -> str:
    """Remove the header and the keys of ``[section]`` (and one blank line after them); comments above the next
    section stay with that section."""
    lines, eol = _split(text)
    rng = _section_range(lines, section)
    if rng is None:
        return text
    start, end = rng
    stop = _last_content(lines, start, end) + 1
    if stop < len(lines) and not lines[stop].strip():
        stop += 1
    del lines[start:stop]
    return _join(lines, eol)


def write_checked(path: Path, new_text: str, app: str = "") -> LogConfig:
    """Validate ``new_text``; only then keep ``<path>.bak`` and replace ``path`` atomically. Raises LogConfigError
    (file untouched) when the result is not a valid configuration."""
    cfg = parse_text(new_text, str(path), path.resolve().parent, app)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    if path.exists():
        bak = path.with_name(path.name + ".bak")
        bak.write_bytes(path.read_bytes())
    tmp.write_bytes(new_text.encode("utf-8"))
    try:
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return cfg


def edit_file(path: Path, edit: Callable[[str], str], app: str = "") -> LogConfig:
    """Read ``path`` (missing = empty), apply ``edit`` to its text, ``write_checked`` the result."""
    text = path.read_bytes().decode("utf-8") if path.exists() else ""
    return write_checked(path, edit(text), app)
