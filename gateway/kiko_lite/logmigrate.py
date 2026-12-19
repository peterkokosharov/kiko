# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``kiko migrate-logs``: move the stored text of old exchanges from kiko.db (table ``responses``) into ``logs.db``.

One-time, restart-safe and idempotent. Rows older than the retention of the ``kiko.bodies`` backend are deleted; the
others are copied in batches of 200: insert into logs.db and commit there, then delete exactly those rows from kiko.db
and commit. A record whose ``rid`` is already in logs.db is not inserted twice, so a run that was interrupted between
the two commits just finishes the delete next time. The ``responses`` table itself is kept (empty): its schema is
shared with kiko-full. ``billing`` is never written or deleted: its row count and cost sum are read before and after
and reported (the migration fails if rows went missing).
"""
from __future__ import annotations

import argparse
import calendar
import json
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kikolib import config as kconfig
from kikolib.logstore import Limits, RecordOptions, SqliteBackend, limits_from
from kikolib.logstore.entry import mask_and_cap

from . import logsini, purge
from .db import default_path

BATCH = 200
BATCH_BYTES = 32 * 1024 * 1024
BODY_CAP = 4096 * 1024      # as body_max_kb of the default bodies backend


class MigrationError(RuntimeError):
    """The migration found something it must not continue with (billing rows missing, no sqlite bodies backend)."""


@dataclass
class MigrationResult:
    moved: int = 0
    already_there: int = 0       # rids found in logs.db: not inserted again, only removed from kiko.db
    deleted_old: int = 0         # older than the retention of the bodies backend
    billing_before: tuple[int, float] = (0, 0.0)
    billing_after: tuple[int, float] = (0, 0.0)


def billing_state(con: sqlite3.Connection) -> tuple[int, float]:
    """(row count, cost sum) of ``billing``; the migration never writes it."""
    row = con.execute("SELECT COUNT(*), COALESCE(SUM(cost_usd), 0.0) FROM billing").fetchone()
    return int(row[0]), float(row[1])


def _epoch(created_at: str | None) -> float:
    try:
        return float(calendar.timegm(time.strptime(str(created_at), "%Y-%m-%d %H:%M:%S")))
    except ValueError:
        return time.time()


def _model_of(input_json: str) -> str | None:
    try:
        data = json.loads(input_json)
    except (TypeError, ValueError, RecursionError):
        return None
    return str(data["model"]) if isinstance(data, dict) and isinstance(data.get("model"), str) else None


def _copy_batch(logs: Any, rows: list[tuple[Any, ...]], result: MigrationResult) -> None:
    """Insert one batch into logs.db and commit; rids that are already there are skipped."""
    logs.execute("BEGIN IMMEDIATE")
    try:
        for rowid, rid, input_json, output_json, created_at in rows:
            rid = rid or f"responses-{rowid}"                  # a NULL id (the column allows it): a stable name, so a
            if logs.execute("SELECT 1 FROM log WHERE rid = ? AND kind = 'exchange' LIMIT 1", (rid,)).fetchone():
                result.already_there += 1
                continue
            body = mask_and_cap(json.dumps({"input": input_json, "output": output_json}, ensure_ascii=False),
                                BODY_CAP, True)
            cur = logs.execute(
                "INSERT INTO log (ts, logger, level, kind, rid, model, msg, fields, body_bytes, uid) "
                "VALUES (?,?,?,?,?,?,?,?,?,NULL)",
                (_epoch(created_at), logsini.BODIES, 20, "exchange", rid, _model_of(input_json or ""),
                 f"exchange {rid}", '{"migrated":true}', len(body.encode("utf-8", "replace"))))
            logs.execute("INSERT INTO body (seq, data) VALUES (?, ?)", (cur.lastrowid, body))
            result.moved += 1
        logs.execute("COMMIT")
    except BaseException:
        logs.execute("ROLLBACK")
        raise


def _next_batch(con: sqlite3.Connection, limit: int) -> list[tuple[Any, ...]]:
    """The next rows of ``responses``: at most ``limit`` rows and about ``BATCH_BYTES`` of text (one row may exceed it
    alone), so a few huge exchanges never sit in memory together."""
    meta = con.execute("SELECT rowid, COALESCE(length(CAST(input_json AS BLOB)), 0) + "
                       "COALESCE(length(CAST(output_json AS BLOB)), 0) FROM responses ORDER BY rowid LIMIT ?",
                       (limit,)).fetchall()
    ids, total = [], 0
    for rowid, size in meta:
        if ids and total + size > BATCH_BYTES:
            break
        ids.append(rowid)
        total += size
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    return con.execute(f"SELECT rowid, id, input_json, output_json, created_at FROM responses "
                       f"WHERE rowid IN ({marks}) ORDER BY rowid", ids).fetchall()


def migrate(db_path: str | Path, logs_db: str | Path, retention_days: int, batch: int = BATCH) -> MigrationResult:
    """Move the ``responses`` rows of ``db_path`` into ``logs_db`` (see the module note)."""
    result = MigrationResult()
    con = purge._connect(db_path)
    try:
        result.billing_before = billing_state(con)
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='responses'").fetchone() is None:
            result.billing_after = result.billing_before
            return result
        result.deleted_old = purge.delete_old(con, max(1, int(retention_days)))
        backend = SqliteBackend("migrate", Path(logs_db), Limits(3650, 10240, keep=True), RecordOptions(body="full"))
        if not backend._ensure_open():
            raise MigrationError(f"cannot open {logs_db}")
        try:
            while True:
                rows = _next_batch(con, batch)
                if not rows:
                    break
                _copy_batch(backend.conn, rows, result)           # type: ignore[attr-defined]
                con.executemany("DELETE FROM responses WHERE rowid = ?", [(r[0],) for r in rows])
                con.commit()
        finally:
            backend.close()
        result.billing_after = billing_state(con)
    finally:
        con.close()
    if result.billing_after[0] < result.billing_before[0] or result.billing_after[1] < result.billing_before[1] - 1e-9:
        raise MigrationError(f"billing lost rows: {result.billing_before} -> {result.billing_after}")
    return result


def cmd_migrate_logs(args: argparse.Namespace) -> int:
    db = default_path(args.db)
    if not Path(db).exists():
        print(f"kiko: no database at {db}", file=sys.stderr)
        return 1
    home = logsini.home_for(db, bool(args.db))            # a named database in a chosen folder: its folder is the home
    logsini.ensure(home if home is not None else kconfig.config_dir())
    cfg = logsini.config(home)
    target = logsini.bodies_db(home)
    spec = next((s for s in cfg.backends.values() if s.type == "sqlite" and s.path == target), None)
    if target is None or spec is None:
        print("kiko: logs.ini does not route kiko.bodies to a sqlite backend: nothing to migrate into", file=sys.stderr)
        return 1
    print(f"migrate-logs: logs.ini {logsini.config_file(home) or 'built-in default'}")
    print(f"migrate-logs: the text goes to {target}", flush=True)         # before anything is moved
    try:
        res = migrate(db, target, limits_from(spec.options).retention_days)
    except (MigrationError, sqlite3.Error, OSError) as e:
        print(f"kiko: migrate-logs: {e}", file=sys.stderr)
        return 1
    print(f"migrate-logs [{db} -> {target}]: {res.moved} moved, {res.already_there} were already there, "
          f"{res.deleted_old} older than the retention deleted")
    (n0, c0), (n1, c1) = res.billing_before, res.billing_after
    print(f"billing: {n0} rows / {c0:.6f} USD before, {n1} rows / {c1:.6f} USD after"
          + ("" if (n0, round(c0, 6)) == (n1, round(c1, 6)) else " (grew meanwhile: the proxy is running)"))
    for name, n in purge.enforce_logs(home).items():
        print(f"migrate-logs [{name}]: retention and size cap applied, {n} removed")
    if args.compact:
        deleted, before, after = purge.purge_logs(db, 3650, vacuum=True)
        mb = 1024 * 1024
        print(f"compact [{db}]: {before / mb:.1f} MB -> {after / mb:.1f} MB (stop the proxy first)")
    return 0


def add_parser(add: Any) -> None:
    s = add("migrate-logs", cmd_migrate_logs,
            "move the stored text of old exchanges from the main database (responses) into logs/logs.db; safe to run again; "
            "billing is not touched (its row count and cost sum are printed before and after)")
    s.add_argument("--compact", action="store_true",
                   help="then shrink the main database (VACUUM); run it with the proxy stopped, it locks the database")
