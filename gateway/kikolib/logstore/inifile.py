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
import stat
from collections.abc import Callable, Mapping
from pathlib import Path

from .. import posix
from .config import parse_text
from .model import LogConfig

_SECTION = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_KEY = re.compile(r"^(\s*)([^\s=:#;\[][^=:]*?)(\s*[=:]\s*)(.*)$")


_NAME = re.compile(r"^[A-Za-z0-9_.\-]+$")
_BAD_VALUE = re.compile(r"[\r\n\[\]]")


def _check(section: str | None = None, key: str | None = None, value: str | None = None) -> None:
    """Refuse text that would break the line structure: names are letters, digits, ``_ . -``; values have no
    line break and no square brackets (they could forge a section header)."""
    for what, name in (("section", section), ("key", key)):
        if name is not None and not _NAME.match(name):
            raise ValueError(f"{what} name {name!r} may only use letters, digits, '_', '.' and '-'")
    if value is not None and _BAD_VALUE.search(value):
        raise ValueError(f"value {value!r} may not contain a line break or square brackets")


def _split(text: str) -> tuple[list[str], str]:
    """The lines and the file's own line ending (the dominant one when mixed)."""
    crlf = text.count("\r\n")
    eol = "\r\n" if crlf > text.count("\n") - crlf else "\n"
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
    _check(section, key, value)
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
    _check(section, key)
    lines, eol = _split(text)
    rng = _section_range(lines, section)
    at = _key_line(lines, *rng, key) if rng else None
    if at is not None:
        del lines[at]
    return _join(lines, eol)


def add_section(text: str, section: str, pairs: Mapping[str, str]) -> str:
    """Append ``[section]`` with ``pairs`` at the end of the file (after one blank line)."""
    _check(section)
    for k, v in pairs.items():
        _check(key=k, value=v)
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
    _check(section)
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
    """Validate ``new_text``; only then keep ``<path>.bak`` and replace ``path`` atomically (the new text is fsynced
    before the replace). A symlink is followed: the file it points to is replaced and the link stays. Raises
    LogConfigError (file untouched) when the result is not a valid configuration."""
    target = Path(os.path.realpath(path))
    cfg = parse_text(new_text, str(path), target.parent, app)
    tmp = target.with_name(target.name + f".{os.getpid()}.tmp")
    if target.exists():
        posix.write_private(target.with_name(target.name + ".bak"), target.read_bytes())
    try:
        with open(tmp, "wb") as f:
            f.write(new_text.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        if target.exists():
            os.chmod(tmp, stat.S_IMODE(os.stat(target).st_mode))     # keep the file's own mode
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return cfg


def edit_file(path: Path, edit: Callable[[str], str], app: str = "") -> LogConfig:
    """Read ``path`` (missing = empty; a UTF-8 BOM is dropped), apply ``edit`` to its text, ``write_checked`` it."""
    text = path.read_bytes().decode("utf-8-sig") if path.exists() else ""
    return write_checked(path, edit(text), app)
