# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``python -m kikolib.logstore.cli``: show, check and edit ``logs.ini``; usage, enforce, export, import.

Exit codes: 0 done (or nothing to do), 1 an operation failed (a zip did not verify, an import member was refused),
2 bad configuration or bad arguments (an edit that would make the file invalid is refused and leaves it untouched),
3 reserved for "already running" (the phase 2 archive job).
Apps may wrap it (``kiko logs ...``): call ``main(argv, app="kiko")``.
"""

from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import sys
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

from . import config as cfgmod
from . import inifile
from .exchange import ExchangeError, export_records, import_records, parse_time
from .model import BOUNDED, BackendSpec, LogConfig, LogConfigError, limits_from, parse_level
from .reader import LogReader
from .routing import effective_routes, where
from .runtime import LogStore, make_backend

OK, FAILED, BAD = 0, 1, 2


class CliError(Exception):
    """Reported as one line on stderr with exit code ``code`` (a bad value or file name is 2, a failed operation 1;
    ``main`` maps ValueError to 2 and ExchangeError, OSError, sqlite3.Error and BadZipFile to 1)."""

    def __init__(self, message: str, code: int = BAD) -> None:
        super().__init__(message)
        self.code = code


def _ini_path(args: argparse.Namespace, must_exist: bool = True) -> Path | None:
    if args.ini:
        path = Path(args.ini)
        if must_exist and not path.is_file():
            raise CliError(f"{path}: no such file")
        return path
    found, _ = cfgmod.find_ini(args.app, None, os.environ, None)
    return found


def _load(args: argparse.Namespace) -> tuple[LogConfig, Path | None]:
    path = _ini_path(args)
    try:
        cfg = cfgmod.load_file(path, args.app) if path else cfgmod.default_config()
    except LogConfigError as exc:
        raise CliError("; ".join(exc.problems)) from None
    return cfgmod.apply_env(cfg, args.app, os.environ), path


def _limits_text(spec: BackendSpec) -> str:
    if spec.type not in BOUNDED:
        return "unbounded by nature" if spec.type != "memory" else f"{spec.opt('capacity', '1000')} records"
    limits = limits_from(spec.options)
    if limits.keep:
        return f"KEPT (business), warning line {limits.max_mb} MB"
    return f"{limits.retention_days} days, {limits.max_mb} MB"


def _print_routes(cfg: LogConfig) -> None:
    for row in effective_routes(cfg):
        extra = "" if row["propagate"] else "  (no propagate)"
        print(f"  {row['logger']:<24} {row['level']:<8} -> {', '.join(row['to']) or '-'}{extra}")  # type: ignore[arg-type]


def cmd_show(args: argparse.Namespace) -> int:
    cfg, path = _load(args)
    print(f"config: {path if path else 'built-in default (no logs.ini found)'}")
    for text in cfg.warnings:
        print(f"warning: {text}")
    print("routes:")
    _print_routes(cfg)
    print("backends:")
    for spec in cfg.backends.values():
        where_ = f"  {spec.path}" if spec.path else ""
        print(f"  {spec.name:<12} {spec.type:<8} {_limits_text(spec)}{where_}")
    return OK


def cmd_check(args: argparse.Namespace) -> int:
    cfg, path = _load(args)
    total = 0
    for spec in cfg.backends.values():
        if spec.type in BOUNDED:
            limits = limits_from(spec.options)
            print(f"{spec.name}: {spec.type} {_limits_text(spec)}")
            total += 0 if limits.keep else limits.max_mb
    for text in cfg.warnings:
        print(f"warning: {text}")
    print(f"ok: {path or 'built-in default'}; the most disk the bounded logs can take: {total} MB (+ KEPT backends)")
    return OK


def cmd_routes(args: argparse.Namespace) -> int:
    cfg, _ = _load(args)
    _print_routes(cfg)
    return OK


def cmd_where(args: argparse.Namespace) -> int:
    cfg, _ = _load(args)
    reached = where(cfg, args.logger, args.level)
    if not reached:
        print(f"{args.logger} at {args.level.upper()}: reaches no backend")
    for name, why in reached:
        print(f"{name}  ({why})")
    return OK


def _pairs(items: Sequence[str]) -> dict[str, str]:
    pairs = {}
    for item in items:
        key, eq, value = item.partition("=")
        if not eq or not key.strip():
            raise CliError(f"expected key=value, got {item!r}")
        pairs[key.strip()] = value.strip()
    return pairs


def _edit(args: argparse.Namespace, edit: Callable[[str], str], create: bool = False) -> int:
    """Apply a line-preserving edit. A named ``--ini`` that does not exist is an error unless ``create`` (add-backend)."""
    path = _ini_path(args, must_exist=not create)
    if path is None:
        raise CliError("no logs.ini found; pass --ini PATH")
    try:
        inifile.edit_file(path, edit, args.app)
    except LogConfigError as exc:
        raise CliError("refused, the file is untouched: " + "; ".join(exc.problems)) from None
    print(f"ok: {path} updated (previous version kept as {path.name}.bak)")
    return OK


def _section(name: str) -> str:
    return name if name == "defaults" or name.startswith(("backend.", "logger.")) else "backend." + name


def _apply_pairs(text: str, section: str, pairs: dict[str, str]) -> str:
    for key, value in pairs.items():
        text = inifile.set_key(text, section, key, value) if value else inifile.remove_key(text, section, key)
    return text


def cmd_set(args: argparse.Namespace) -> int:
    pairs, section = _pairs(args.pairs), _section(args.name)
    return _edit(args, lambda text: _apply_pairs(text, section, pairs))


def cmd_add_backend(args: argparse.Namespace) -> int:
    pairs = _pairs(args.pairs)
    if "type" not in pairs:
        raise CliError("add-backend needs type=...")
    section = "backend." + args.name

    def edit(text: str) -> str:
        if inifile.has_section(text, section):
            raise CliError(f"[{section}] already exists; use set")
        return inifile.add_section(text, section, pairs)

    return _edit(args, edit, create=True)


def cmd_remove(args: argparse.Namespace) -> int:
    section = _section(args.name)

    def edit(text: str) -> str:
        if not inifile.has_section(text, section):
            raise CliError(f"no [{section}] in the file")
        return inifile.remove_section(text, section)

    return _edit(args, edit)


def cmd_route(args: argparse.Namespace) -> int:
    section = "logger." + args.logger
    pairs = {"to": ", ".join(args.backends)}
    if args.level:
        pairs["level"] = args.level.upper()
    if args.propagate is not None:
        pairs["propagate"] = "yes" if args.propagate else "no"
    return _edit(args, lambda text: _apply_pairs(text, section, pairs))


def cmd_usage(args: argparse.Namespace) -> int:
    cfg, _ = _load(args)
    for spec in cfg.backends.values():
        if spec.type == "sqlite" and spec.path is not None:
            if not spec.path.exists():
                print(f"{spec.name}: sqlite {spec.path}: no data yet")
                continue
            with LogReader(spec.path) as reader:
                st = reader.stats()
            print(f"{spec.name}: sqlite {st['records']} records, {st['file_bytes']} bytes (+{st['wal_bytes']} WAL), "
                  f"oldest ts {st['oldest']}; cap: {_limits_text(spec)}")
        elif spec.type == "file" and spec.path is not None:
            info = make_backend(spec).usage()  # type: ignore[attr-defined]
            print(f"{spec.name}: file {info['segments']} segments, {info['bytes']} bytes, oldest ts {info['oldest']}; "
                  f"cap: {_limits_text(spec)}")
    return OK


def cmd_enforce(args: argparse.Namespace) -> int:
    cfg, _ = _load(args)
    names = [args.backend] if args.backend else [n for n, s in cfg.backends.items() if s.type in BOUNDED]
    for name in names:
        spec = cfg.backends.get(name)
        if spec is None or spec.type not in BOUNDED or spec.path is None:
            raise CliError(f"'{name}' is not a bounded backend")
        target = spec.path if spec.type == "sqlite" else spec.path.parent
        if not target.exists():
            print(f"{name}: nothing there yet")
            continue
        handler = make_backend(spec)
        removed = handler.enforce()  # type: ignore[attr-defined]
        state = "done" if handler.available else "skipped (another process is the writer)"  # type: ignore[attr-defined]
        handler.close()
        print(f"{name}: {state}, removed {removed}")
    return OK


def cmd_emit(args: argparse.Namespace) -> int:
    level = parse_level(args.level)
    store = LogStore(args.app, _ini_path(args), None, None, None).start()
    try:
        reached = store.where(args.logger, level)
        before = {n: getattr(h, "dropped", 0) for n, (_, h) in store.handlers.items()}
        logging.getLogger(args.logger).log(level, "%s", args.message)
        failed = [n for n, (_, h) in store.handlers.items() if getattr(h, "dropped", 0) > before.get(n, 0)]
    finally:
        store.close()
    print("reached: " + (", ".join(name for name, _ in reached) or "no backend"))
    for name in failed:
        print(f"backend '{name}' could not write the record (dropped; WARNING and above go to its fallback)",
              file=sys.stderr)
    return FAILED if failed else OK


def _db_for(cfg: LogConfig, args: argparse.Namespace) -> tuple[Path, BackendSpec | None]:
    if args.db:
        return Path(args.db), None
    sqlite = [s for s in cfg.backends.values() if s.type == "sqlite" and s.path is not None]
    if args.backend:
        sqlite = [s for s in sqlite if s.name == args.backend]
    if len(sqlite) != 1 or sqlite[0].path is None:
        raise CliError("name the database: --backend NAME (a sqlite backend of logs.ini) or --db PATH")
    return sqlite[0].path, sqlite[0]


def cmd_export(args: argparse.Namespace) -> int:
    cfg, _ = _load(args)
    db, _spec = _db_for(cfg, args)
    if not db.exists():
        raise CliError(f"{db} does not exist")
    res = export_records(db, Path(args.file), args.logger or (), parse_time(args.since), parse_time(args.until),
                         not args.no_bodies)
    print(f"exported {res.records} records to {res.path}" + (f" ({len(res.members)} days)" if res.members else ""))
    return OK


def cmd_import(args: argparse.Namespace) -> int:
    cfg, _ = _load(args)
    db, spec = _db_for(cfg, args)
    res = import_records(Path(args.file), db)
    print(f"read {res.read}, added {res.added}, skipped as already present {res.skipped}, bad lines {res.bad_lines}")
    for name in res.refused:
        print(f"refused member (checksum or count does not match the manifest): {name}", file=sys.stderr)
    if spec is not None and res.added and res.oldest is not None and not limits_from(spec.options).keep:
        days = limits_from(spec.options).retention_days
        print(f"note: rows older than {days} days are deleted at the next enforce of '{spec.name}'; "
              f"use --db analysis.db (a keep = yes backend) to keep old records", file=sys.stderr)
    return FAILED if res.refused else OK


def build_parser(app: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m kikolib.logstore.cli", description=__doc__.split("\n\n")[0])
    ap.add_argument("--app", default=app, help="program name: prefix of <APP>_LOGS_INI and the other variables")
    ap.add_argument("--ini", help="the logs.ini to use (default: the lookup order of configure)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, text in (("show", cmd_show, "effective routing and backends"), ("check", cmd_check, "validate"),
                           ("routes", cmd_routes, "the routing table"), ("usage", cmd_usage, "bytes and records")):
        sub.add_parser(name, help=text).set_defaults(fn=fn)
    p = sub.add_parser("where", help="dry run: which backends a record would reach")
    p.add_argument("logger")
    p.add_argument("--level", default="INFO")
    p.set_defaults(fn=cmd_where)
    p = sub.add_parser("route", help="route a logger to backends")
    p.add_argument("logger")
    p.add_argument("backends", nargs="+")
    p.add_argument("--level")
    p.add_argument("--no-propagate", dest="propagate", action="store_false", default=None)
    p.set_defaults(fn=cmd_route)
    p = sub.add_parser("set", help="set key=value in a section (backend name, backend.X, logger.X, defaults)")
    p.add_argument("name")
    p.add_argument("pairs", nargs="+")
    p.set_defaults(fn=cmd_set)
    p = sub.add_parser("add-backend", help="add [backend.NAME] (needs type=...)")
    p.add_argument("name")
    p.add_argument("pairs", nargs="+")
    p.set_defaults(fn=cmd_add_backend)
    p = sub.add_parser("remove", help="remove a backend or logger section")
    p.add_argument("name")
    p.set_defaults(fn=cmd_remove)
    p = sub.add_parser("enforce", help="apply retention and the size cap now")
    p.add_argument("backend", nargs="?")
    p.set_defaults(fn=cmd_enforce)
    p = sub.add_parser("emit", help="write a test record through the configured routing")
    p.add_argument("logger")
    p.add_argument("level")
    p.add_argument("message")
    p.set_defaults(fn=cmd_emit)
    _add_exchange(sub)
    return ap


def _add_exchange(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    for name, fn, text in (("export", cmd_export, "sqlite -> .zip (logstore-1) or .jsonl"),
                           ("import", cmd_import, ".zip or .jsonl -> sqlite (idempotent)")):
        p = sub.add_parser(name, help=text)
        p.add_argument("file")
        p.add_argument("--backend", help="a sqlite backend of logs.ini (default: the only one)")
        p.add_argument("--db", help="a database file instead of a backend")
        if name == "export":
            p.add_argument("--logger", action="append", help="logger name prefix (repeatable)")
            p.add_argument("--since")
            p.add_argument("--until")
            p.add_argument("--no-bodies", action="store_true")
        p.set_defaults(fn=fn)


def main(argv: Sequence[str] | None = None, app: str = "app") -> int:
    args = build_parser(app).parse_args(argv)
    try:
        return int(args.fn(args))
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except ExchangeError as exc:                                                   # an archive that does not verify
        print(f"error: {exc}", file=sys.stderr)
        return FAILED
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as exc:                     # the operation failed
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return FAILED
    except ValueError as exc:                                                      # bad value or bad configuration
        print(f"error: {exc}", file=sys.stderr)
        return BAD


if __name__ == "__main__":
    sys.exit(main())
