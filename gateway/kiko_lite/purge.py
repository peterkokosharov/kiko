# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Cleanup of the stored text log (table ``responses``): the manual ``purge-logs`` command and the automatic
retention loop of the gateway (``[logs] log_retention_days``). The ``billing`` table is never touched here."""
from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from kikolib import config as kconfig, logs as klogs

from .db import default_path

logger = logging.getLogger("kiko_lite.purge")

BUSY_MS = 30_000  # a lock held by the running gateway is waited for up to 30 s
RETENTION_INTERVAL = 6 * 3600.0  # the retention loop runs at start and then every 6 hours
DEFAULT_RETENTION_DAYS = 2  # [logs] log_retention_days (kiko.toml; not in the kikolib settings table)
BATCH = 200  # rows per DELETE transaction
BATCH_PAUSE = 0.05  # seconds between two batches
VACUUM_CHUNK = 2000  # pages freed per ``incremental_vacuum`` step (the write lock is released between steps)


def _connect(db_path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path), timeout=BUSY_MS / 1000)
    con.execute(f"PRAGMA busy_timeout={BUSY_MS}")
    return con


def db_bytes(db_path: str | Path) -> int:
    """Size of the db file plus its WAL (the -shm file is a fixed small index)."""
    p = Path(db_path)
    wal = p.with_name(p.name + "-wal")
    return (p.stat().st_size if p.exists() else 0) + (wal.stat().st_size if wal.exists() else 0)


def _delete_old(con: sqlite3.Connection, days: int) -> int:
    """Delete ``responses`` older than ``days`` days (created_at is ``YYYY-MM-DD HH:MM:SS`` UTC, the format of
    ``datetime('now')``, so the comparison is a plain text one); commits. No table = 0 rows."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='responses'").fetchone() is None:
        return 0
    total = 0
    while True:  # batches with a commit each: the write lock is free between them (the proxy keeps writing)
        n = con.execute("DELETE FROM responses WHERE rowid IN (SELECT rowid FROM responses"
                        " WHERE created_at < datetime('now', ?) LIMIT ?)", (f"-{days} days", BATCH)).rowcount
        con.commit()
        total += n
        if n == 0:
            return total
        time.sleep(BATCH_PAUSE)


def _checkpoint(con: sqlite3.Connection, mode: str) -> None:
    if str(con.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal":
        con.execute(f"PRAGMA wal_checkpoint({mode})").fetchall()


def purge_logs(db_path: str | Path, days: int = 1, vacuum: bool = True) -> tuple[int, int, int]:
    """Delete ``responses`` rows older than ``days`` days, then (``vacuum``) switch the file to
    ``auto_vacuum=INCREMENTAL`` and ``VACUUM`` it so the space goes back to the disk. Returns
    ``(rows_deleted, bytes_before, bytes_after)``; ``days`` below 1 is refused (``ValueError``)."""
    if int(days) < 1:
        raise ValueError("days must be at least 1")
    before = db_bytes(db_path)
    con = _connect(db_path)
    try:
        deleted = _delete_old(con, int(days))
        if vacuum:
            con.execute("PRAGMA auto_vacuum=INCREMENTAL")  # takes effect with the VACUUM below
            con.execute("VACUUM")
        _checkpoint(con, "TRUNCATE")  # manual run: shrink the WAL file too
    finally:
        con.close()
    return deleted, before, db_bytes(db_path)


def retention_pass(db_path: str | Path, days: int) -> int:
    """One automatic run: delete old ``responses`` rows, then give the free pages back in small
    ``incremental_vacuum`` steps (never a blocking full VACUUM). Returns the rows deleted."""
    con = _connect(db_path)
    try:
        deleted = _delete_old(con, days)
        if con.execute("PRAGMA auto_vacuum").fetchone()[0] == 2:
            while con.execute("PRAGMA freelist_count").fetchone()[0] > 0:
                con.execute(f"PRAGMA incremental_vacuum({VACUUM_CHUNK})").fetchall()
                con.commit()
        elif deleted:
            logger.info("log retention: the db is not auto_vacuum=INCREMENTAL, run 'kiko purge-logs' once to shrink it")
        _checkpoint(con, "PASSIVE")  # never blocks the proxy
    finally:
        con.close()
    return deleted


def configured_days(cfg: dict[str, Any] | None = None) -> int:
    """``[logs] log_retention_days`` of kiko.toml: 0 = off, default 2; a bad value falls back to the default.
    Read from the file at each run (``cfg`` None = the current kiko.toml)."""
    cfg = kconfig.load_config() if cfg is None else cfg
    raw = (cfg.get("logs") or {}).get("log_retention_days", DEFAULT_RETENTION_DAYS)
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= kconfig.MAX_RETENTION_DAYS:
        logger.warning("[logs] log_retention_days must be a whole number 0-%d: using %d",
                       kconfig.MAX_RETENTION_DAYS, DEFAULT_RETENTION_DAYS)
        return DEFAULT_RETENTION_DAYS
    return raw


def make_pruner(db_path: str | Path, days: Callable[[], int], interval: float = RETENTION_INTERVAL) -> klogs.Pruner:
    """The retention loop (a daemon thread: runs at ``start()`` and every ``interval`` s while ``days()`` > 0;
    errors are logged, ``stop()`` ends it)."""
    return klogs.Pruner(lambda d: retention_pass(db_path, d), days, interval)


def cmd_purge_logs(args: argparse.Namespace) -> int:
    path = default_path(args.db)
    if not Path(path).exists():
        print(f"kiko: no database at {path}", file=sys.stderr)
        return 1
    try:
        deleted, before, after = purge_logs(path, args.days, vacuum=not args.no_vacuum)
    except (ValueError, sqlite3.Error) as e:
        print(f"kiko: purge-logs: {e}", file=sys.stderr)
        return 1
    mb = 1024 * 1024
    print(f"purge-logs [{path}]: {deleted} row(s) deleted, size {before / mb:.1f} MB -> {after / mb:.1f} MB")
    return 0


def add_parser(add: Any) -> None:  # --db comes from the common options of the cli
    s = add("purge-logs", cmd_purge_logs,
            "delete stored request/answer text (responses) older than N days and shrink the db; billing is kept. "
            "Deleting is done in small batches and is safe while the proxy runs, but the final VACUUM locks the "
            "db for a while (minutes on a multi-GB file): run the first big purge with the proxy stopped")
    s.add_argument("--days", type=int, default=1, help="keep the last N days (default 1, at least 1)")
    s.add_argument("--no-vacuum", action="store_true", help="only delete, do not VACUUM (the file does not shrink)")
