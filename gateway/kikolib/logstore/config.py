# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``logs.ini``: where it is found, how it is parsed and validated, and the environment overrides.

A bad file raises ``LogConfigError`` listing every problem; the caller then keeps what it has (or the built-in
default). Unknown sections and keys are not errors: they become warnings naming them.
"""

from __future__ import annotations

import configparser
import dataclasses
import logging
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

from .model import (BOUNDED, LIBRARY_DEFAULTS, ROOT, TYPES, BackendSpec, LogConfig, LogConfigError, RouteSpec,
                    limits_from, parse_bool, parse_level, record_options_from)

INI_NAME = "logs.ini"
COMMON_KEYS = {"type", "level", "fallback", "body", "body_max_kb", "redact", "format"}
BACKEND_KEYS = {
    "sqlite": COMMON_KEYS | {"path", "retention_days", "max_mb", "keep", "archive", "async"},
    "file": COMMON_KEYS | {"path", "retention_days", "max_mb", "keep", "archive", "async", "segment_mb"},
    "stderr": COMMON_KEYS, "stdout": COMMON_KEYS, "null": COMMON_KEYS, "memory": COMMON_KEYS | {"capacity"},
}
DEFAULT_KEYS = {"retention_days", "max_mb", "segment_mb", "body", "body_max_kb", "redact", "format", "fallback",
                "allow_absolute", "async"}
LOGGER_KEYS = {"level", "to", "propagate"}
ARCHIVE_KEYS = {"dir", "every", "name", "retention_days", "max_mb"}
BUILTIN_BACKENDS = ("stderr", "stdout", "null")


def env_prefix(app: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", app).upper()


# ---- lookup ------------------------------------------------------------------------------------------------

def user_config_dirs(app: str, env: Mapping[str, str]) -> list[Path]:
    """The app's user config folders, best first: ``<APP>_CONFIG_DIR``, ``~/.<app>``, the platform folder."""
    dirs = []
    given = env.get(env_prefix(app) + "_CONFIG_DIR")
    if given:
        dirs.append(Path(given).expanduser())
    dirs.append(Path.home() / ("." + app))
    if sys.platform == "win32":
        base = env.get("APPDATA")
        dirs.append(Path(base) / app if base else Path.home() / "AppData" / "Roaming" / app)
    else:
        base = env.get("XDG_CONFIG_HOME")
        dirs.append((Path(base) if base else Path.home() / ".config") / app)
    return dirs


def program_dir() -> Path | None:
    """The folder of the running script, or None when there is none (``python -c``, a REPL)."""
    arg0 = sys.argv[0] if sys.argv else ""
    if not arg0 or not Path(arg0).is_file():
        return None
    return Path(arg0).resolve().parent


def candidates(app: str, path: str | os.PathLike[str] | None, env: Mapping[str, str],
               exe_dir: Path | None) -> list[tuple[str, Path]]:
    """Every place a ``logs.ini`` may live, in lookup order, with a label for ``show``."""
    found: list[tuple[str, Path]] = []
    if path:
        found.append(("path argument", Path(path)))
    named = env.get(env_prefix(app) + "_LOGS_INI")
    if named:
        found.append((env_prefix(app) + "_LOGS_INI", Path(named)))
    if exe_dir is not None:
        found.append(("next to the program", exe_dir / INI_NAME))
    found.extend(("user config folder", d / INI_NAME) for d in user_config_dirs(app, env))
    return found


def find_ini(app: str, path: str | os.PathLike[str] | None = None, env: Mapping[str, str] | None = None,
             exe_dir: Path | None = None) -> tuple[Path | None, list[str]]:
    """The first existing ``logs.ini`` (no merging) and warnings about named files that do not exist."""
    env = os.environ if env is None else env
    warnings = []
    for label, candidate in candidates(app, path, env, exe_dir):
        if candidate.is_file():
            return candidate, warnings
        if label in ("path argument",) or label.endswith("_LOGS_INI"):
            warnings.append(f"{label}: {candidate} does not exist, looking further")
    return None, warnings


# ---- parsing -----------------------------------------------------------------------------------------------

def default_config(level: int = logging.WARNING) -> LogConfig:
    """The built-in default: everything at ``level`` and above to stderr."""
    cfg = LogConfig(source="")
    for name in BUILTIN_BACKENDS:
        cfg.backends[name] = BackendSpec(name, name, None, None, ())
    cfg.routes[ROOT] = RouteSpec(ROOT, level, ("stderr",), True)
    return cfg


def _read(text: str, source: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=True, default_section="\0")
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    try:
        parser.read_string(text, source=source)
    except configparser.Error as exc:
        raise LogConfigError([f"{source}: {exc}".replace("\n", " ")]) from None
    return parser


def _unknown(section: str, keys: Mapping[str, str], allowed: set[str], warnings: list[str]) -> None:
    for key in keys:
        if key not in allowed:
            warnings.append(f"[{section}] unknown key '{key}' ignored")


def _int_capacity(raw: str, name: str) -> int:
    try:
        value = int(str(raw).strip())
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"[backend.{name}] capacity must be a whole number of at least 1, got {raw!r}")
    return value


def _backend(name: str, raw: Mapping[str, str], defaults: dict[str, str], warnings: list[str]) -> BackendSpec:
    kind = raw.get("type", "").strip()
    if kind not in TYPES:
        raise ValueError(f"[backend.{name}] type must be one of {', '.join(TYPES)}, got {kind!r}")
    _unknown(f"backend.{name}", raw, BACKEND_KEYS[kind], warnings)
    merged = {**LIBRARY_DEFAULTS, **defaults, **{k: v.strip() for k, v in raw.items() if k in BACKEND_KEYS[kind]}}
    level = parse_level(raw["level"], f"[backend.{name}] level") if "level" in raw else None
    if kind in BOUNDED:
        if not raw.get("path", "").strip():
            raise ValueError(f"[backend.{name}] path is required for type {kind}")
        limits_from(merged)
    record_options_from(merged)
    if parse_bool(merged.get("archive", "no"), f"[backend.{name}] archive"):
        warnings.append(f"[backend.{name}] archive = yes is accepted, but nothing is archived yet (phase 2)")
    if "async" in raw and parse_bool(raw["async"], f"[backend.{name}] async"):
        warnings.append(f"[backend.{name}] async = yes is accepted, but writes are synchronous for now")
    if kind == "memory":
        _int_capacity(merged.get("capacity", "1000"), name)
    path = Path(raw["path"].strip()) if kind in BOUNDED else None
    return BackendSpec(name, kind, level, path, tuple(sorted(merged.items())))


def _route(name: str, raw: Mapping[str, str], warnings: list[str]) -> RouteSpec:
    _unknown(f"logger.{name}", raw, LOGGER_KEYS, warnings)
    level = parse_level(raw["level"], f"[logger.{name}] level") if "level" in raw else None
    if name == ROOT and level is None:
        level = logging.WARNING
    to = tuple(b.strip() for b in raw.get("to", "").split(",") if b.strip())
    propagate = parse_bool(raw.get("propagate", "yes"), f"[logger.{name}] propagate")
    return RouteSpec(name, level, to, propagate)


def parse_text(text: str, source: str = "logs.ini", base_dir: Path | None = None, app: str = "") -> LogConfig:
    """Parse and validate ``text``; raises ``LogConfigError`` (all problems at once) when it is unusable."""
    parser = _read(text, source)
    cfg = LogConfig(source=source, base_dir=base_dir)
    problems: list[str] = []
    defaults: dict[str, str] = {}
    raw_backends: dict[str, dict[str, str]] = {}
    for section in parser.sections():
        items = dict(parser.items(section))
        try:
            if section == "defaults":
                _unknown(section, items, DEFAULT_KEYS, cfg.warnings)
                defaults = {k: v.strip() for k, v in items.items() if k in DEFAULT_KEYS}
            elif section == "archive":
                _unknown(section, items, ARCHIVE_KEYS, cfg.warnings)
                cfg.archive = {k: v.strip() for k, v in items.items() if k in ARCHIVE_KEYS}
            elif section.startswith("backend.") and len(section) > 8:
                raw_backends[section[8:]] = items
            elif section.startswith("logger.") and len(section) > 7:
                cfg.routes[section[7:]] = _route(section[7:], items, cfg.warnings)
            else:
                cfg.warnings.append(f"unknown section [{section}] ignored")
        except ValueError as exc:
            problems.append(str(exc))
    for name, raw in raw_backends.items():
        try:
            cfg.backends[name] = _backend(name, raw, defaults, cfg.warnings)
        except ValueError as exc:
            problems.append(str(exc))
    for name in BUILTIN_BACKENDS:
        cfg.backends.setdefault(name, BackendSpec(name, name, None, None, ()))
    cfg.routes.setdefault(ROOT, RouteSpec(ROOT, logging.WARNING, ("stderr",), True))
    problems += check_routes(cfg)
    if not problems:
        problems += resolve_paths(cfg, app, parse_bool(defaults.get("allow_absolute", "no"), "allow_absolute"))
    if problems:
        raise LogConfigError(problems)
    return cfg


def check_routes(cfg: LogConfig) -> list[str]:
    problems = []
    for route in cfg.routes.values():
        for target in route.to:
            if target not in cfg.backends:
                problems.append(f"[logger.{route.name}] routes to unknown backend '{target}'")
    for spec in cfg.backends.values():
        fallback = spec.opt("fallback")
        if fallback and fallback not in cfg.backends:
            problems.append(f"[backend.{spec.name}] fallback '{fallback}' is not a backend")
        elif fallback and cfg.backends[fallback].type in BOUNDED:
            problems.append(f"[backend.{spec.name}] fallback '{fallback}' must be stderr, stdout, null or memory")
    return problems


def _logger_of(cfg: LogConfig, backend: str) -> str:
    """What ``{logger}`` means in a path: the shortest logger name that routes to the backend (else its name)."""
    names = sorted((r.name for r in cfg.routes.values() if backend in r.to), key=lambda n: (len(n), n))
    return names[0] if names else backend


def resolve_paths(cfg: LogConfig, app: str, allow_absolute: bool) -> list[str]:
    """Turn every raw ``path`` into an absolute one (relative to the folder of logs.ini); returns problems."""
    problems, seen = [], {}
    for name, spec in list(cfg.backends.items()):
        if spec.path is None:
            continue
        raw = str(spec.path)
        try:
            text = raw.replace("{app}", app).replace("{logger}", _logger_of(cfg, name))
            if "{" in text or "}" in text:
                raise ValueError("only {app} and {logger} may be used")
            path = Path(text)
            if ".." in path.parts:
                raise ValueError("'..' is not allowed")
            if (path.is_absolute() or path.anchor) and not allow_absolute:
                raise ValueError("absolute paths need allow_absolute = yes in [defaults]")
            full = path if path.is_absolute() else (cfg.base_dir or Path.cwd()) / path
        except ValueError as exc:
            problems.append(f"[backend.{name}] path {raw!r}: {exc}")
            continue
        key = os.path.normcase(str(full))
        if key in seen:
            problems.append(f"[backend.{name}] path is also used by [backend.{seen[key]}]")
        seen[key] = name
        cfg.backends[name] = dataclasses.replace(spec, path=full)
    return problems


def load_file(path: Path, app: str = "") -> LogConfig:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LogConfigError([f"{path}: cannot read: {type(exc).__name__}"]) from None
    return parse_text(text, str(path), path.resolve().parent, app)


# ---- environment overrides ---------------------------------------------------------------------------------

def _route_items(raw: str) -> list[tuple[str, tuple[str, ...], str | None]]:
    items = []
    for part in raw.split(";"):
        name, eq, rest = part.partition("=")
        if not eq or not name.strip():
            continue
        targets, _, level = rest.rpartition(":") if ":" in rest else (rest, "", "")
        items.append((name.strip(), tuple(t.strip() for t in targets.split(",") if t.strip()), level.strip() or None))
    return items


def apply_env(cfg: LogConfig, app: str, env: Mapping[str, str] | None = None) -> LogConfig:
    """A copy of ``cfg`` with ``<APP>_LOG_LEVEL`` (root) and ``<APP>_LOG_ROUTE`` ("logger=b1,b2:LEVEL;...") applied.
    A bad item is skipped with a warning."""
    env = os.environ if env is None else env
    prefix = env_prefix(app)
    out = dataclasses.replace(cfg, routes=dict(cfg.routes), warnings=list(cfg.warnings))
    level = env.get(prefix + "_LOG_LEVEL", "").strip()
    if level:
        try:
            old = out.routes[ROOT]
            out.routes[ROOT] = dataclasses.replace(old, level=parse_level(level, prefix + "_LOG_LEVEL"))
        except ValueError as exc:
            out.warnings.append(str(exc))
    for name, targets, lvl in _route_items(env.get(prefix + "_LOG_ROUTE", "")):
        unknown = [t for t in targets if t not in out.backends]
        if unknown or not targets:
            out.warnings.append(f"{prefix}_LOG_ROUTE: '{name}' needs known backends, got {','.join(targets) or 'none'}")
            continue
        try:
            old = out.routes.get(name, RouteSpec(name, None, (), True))
            new_level = parse_level(lvl, prefix + "_LOG_ROUTE") if lvl else old.level
        except ValueError as exc:
            out.warnings.append(str(exc))
            continue
        out.routes[name] = dataclasses.replace(old, to=targets, level=new_level)
    return out
