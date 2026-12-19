# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5, claude-sonnet-5-5
"""``kiko purge-logs``: clean up now.

* The old text log (table ``responses`` of kiko.db): rows older than ``--days`` are deleted and the file is shrunk. After
  ``kiko migrate-logs`` the table is empty and this step does nothing; it also compacts kiko.db once.
* The logs of ``logs.ini`` (``logs/logs.db``, ``logs/kiko-*.log``): their retention and size cap are applied right now
  (``logstore enforce`` on every bounded backend). A running kiko does the same by itself, hourly.

The ``billing`` table is never touched here. There is no retention loop any more: age and size limits live in
``logs.ini`` and are enforced by the log backends themselves.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

from kikolib.logstore.model import BOUNDED
from kikolib.logstore.runtime import make_backend

from . import logsini
from .db import default_path

BUSY_MS = 30_000  # a lock held by the running gateway is waited for up to 30 s
BATCH = 200  # rows per DELETE transaction
BATCH_PAUSE = 0.05  # seconds between two batches


def _connect(db_path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path), timeout=BUSY_MS / 1000)
    con.execute(f"PRAGMA busy_timeout={BUSY_MS}")
    return con


def db_bytes(db_path: str | Path) -> int:
    """Size of the db file plus its WAL (the -shm file is a fixed small index)."""
    p = Path(db_path)
    wal = p.with_name(p.name + "-wal")
    return (p.stat().st_size if p.exists() else 0) + (wal.stat().st_size if wal.exists() else 0)


def delete_old(con: sqlite3.Connection, days: int) -> int:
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
        deleted = delete_old(con, int(days))
        if vacuum:
            con.execute("PRAGMA auto_vacuum=INCREMENTAL")  # takes effect with the VACUUM below
            con.execute("VACUUM")
        _checkpoint(con, "TRUNCATE")  # manual run: shrink the WAL file too
    finally:
        con.close()
    return deleted, before, db_bytes(db_path)


def enforce_logs(home: str | Path | None = None) -> dict[str, int]:
    """Apply retention and the size cap of every bounded backend of ``logs.ini`` now; returns what each removed.
    A file log whose writer is running (the lock is held) is skipped: that process enforces it itself."""
    removed: dict[str, int] = {}
    for name, spec in logsini.config(home).backends.items():
        if spec.type not in BOUNDED or spec.path is None:
            continue
        if not (spec.path.exists() if spec.type == "sqlite" else spec.path.parent.exists()):
            continue
        handler = make_backend(spec)
        try:
            removed[name] = handler.enforce()  # type: ignore[attr-defined]
        finally:
            handler.close()
    return removed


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
    for name, n in enforce_logs(logsini.home_for(path, bool(args.db))).items():
        print(f"purge-logs [{name}]: retention and size cap applied, {n} removed")
    return 0


def add_parser(add: Any) -> None:  # --db comes from the common options of the cli
    s = add("purge-logs", cmd_purge_logs,
            "apply the retention and size cap of logs.ini now, delete old rows of the legacy text log (table responses) "
            "and shrink the main database; billing is kept. Deleting is done in small batches and is safe while the proxy runs, "
            "but the final VACUUM locks the db for a while: run the first one after 'migrate-logs' with the proxy stopped")
    s.add_argument("--days", type=int, default=1, help="legacy responses: keep the last N days (default 1, at least 1)")
    s.add_argument("--no-vacuum", action="store_true", help="only delete, do not VACUUM (the file does not shrink)")
