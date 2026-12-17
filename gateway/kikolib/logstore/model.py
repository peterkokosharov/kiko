# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Plain data of the log store: the parsed ``logs.ini`` and its error type. No behaviour beyond small helpers."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

MIB = 1024 * 1024
TYPES = ("sqlite", "file", "stderr", "stdout", "null", "memory")
BOUNDED = ("sqlite", "file")   # the types that own disk space and therefore need retention_days and max_mb
LIBRARY_DEFAULTS = {
    "retention_days": "7", "max_mb": "256", "segment_mb": "8", "body": "none", "body_max_kb": "256",
    "redact": "yes", "format": "text", "keep": "no", "capacity": "1000", "allow_absolute": "no",
}
ROOT = "root"


class LogConfigError(ValueError):
    """``logs.ini`` is unusable; ``problems`` lists every reason (one line each)."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = list(problems)


def parse_bool(raw: str, what: str) -> bool:
    text = str(raw).strip().lower()
    if text in ("yes", "true", "on", "1"):
        return True
    if text in ("no", "false", "off", "0"):
        return False
    raise ValueError(f"{what}: expected yes or no, got {raw!r}")


def parse_level(raw: str | int, what: str = "level") -> int:
    if isinstance(raw, int):
        return raw
    text = str(raw).strip().upper()
    if text.isdigit():
        return int(text)
    value = logging.getLevelNamesMapping().get(text)
    if not isinstance(value, int):
        raise ValueError(f"{what}: unknown level {raw!r}")
    return value


@dataclass(frozen=True)
class Limits:
    """The bound of one bounded backend. ``keep`` means: never delete; ``max_mb`` is then only a warning line."""
    retention_days: int = 7
    max_mb: int = 256
    keep: bool = False
    segment_mb: int = 8

    @property
    def max_bytes(self) -> int:
        return self.max_mb * MIB

    @property
    def slack(self) -> int:
        """Bytes that may pile up between two ``enforce`` runs: a tenth of the cap, so 0.9 x cap + slack = cap."""
        return max(1, self.max_bytes // 10)


@dataclass(frozen=True)
class RecordOptions:
    """How one backend renders a record: ``body`` none|full, size caps, masking, and the text/jsonl format."""
    body: str = "none"
    body_max_kb: int = 256
    redact: bool = True
    fmt: str = "text"


@dataclass(frozen=True)
class BackendSpec:
    """One ``[backend.<name>]`` with defaults merged in. ``options`` holds every value as text (sorted pairs)."""
    name: str
    type: str
    level: int | None
    path: Path | None
    options: tuple[tuple[str, str], ...] = ()

    def opt(self, key: str, default: str = "") -> str:
        return dict(self.options).get(key, default)


@dataclass(frozen=True)
class RouteSpec:
    """One ``[logger.<name>]``: ``name`` is a dotted logger name or ``root``."""
    name: str
    level: int | None
    to: tuple[str, ...]
    propagate: bool = True


@dataclass
class LogConfig:
    """A validated configuration. ``source`` is the file it came from ('' = built-in default)."""
    source: str = ""
    base_dir: Path | None = None
    backends: dict[str, BackendSpec] = field(default_factory=dict)
    routes: dict[str, RouteSpec] = field(default_factory=dict)
    archive: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _int_in(raw: str, low: int, high: int, what: str) -> int:
    try:
        value = int(str(raw).strip())
    except ValueError:
        raise ValueError(f"{what}: expected a whole number, got {raw!r}") from None
    if not low <= value <= high:
        raise ValueError(f"{what}: {value} is outside {low}..{high}")
    return value


def limits_from(options: dict[str, str] | tuple[tuple[str, str], ...]) -> Limits:
    """Limits from text options; raises ValueError naming the bad key (retention 1..3650 days, cap 1..10240 MB)."""
    opts = {**LIBRARY_DEFAULTS, **dict(options)}
    return Limits(
        retention_days=_int_in(opts["retention_days"], 1, 3650, "retention_days"),
        max_mb=_int_in(opts["max_mb"], 1, 10240, "max_mb"),
        keep=parse_bool(opts["keep"], "keep"),
        segment_mb=_int_in(opts["segment_mb"], 1, 1024, "segment_mb"),
    )


def record_options_from(options: dict[str, str] | tuple[tuple[str, str], ...]) -> RecordOptions:
    opts = {**LIBRARY_DEFAULTS, **dict(options)}
    body = opts["body"].strip().lower()
    fmt = opts["format"].strip().lower()
    if body not in ("none", "full"):
        raise ValueError(f"body: expected none or full, got {opts['body']!r}")
    if fmt not in ("text", "jsonl"):
        raise ValueError(f"format: expected text or jsonl, got {opts['format']!r}")
    return RecordOptions(body=body, body_max_kb=_int_in(opts["body_max_kb"], 1, 65536, "body_max_kb"),
                         redact=parse_bool(opts["redact"], "redact"), fmt=fmt)
