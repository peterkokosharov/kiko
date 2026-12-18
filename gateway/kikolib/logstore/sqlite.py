# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The ``sqlite`` backend: ``logs.db`` with a ``log`` (head) and a ``body`` table. Never a business database.

New files get ``auto_vacuum=INCREMENTAL`` before the first table, WAL, ``synchronous=NORMAL`` and a 16 MiB WAL size
limit. ``enforce`` deletes in batches of 200 rows (one commit each), then gives freed pages back in steps. Several
processes may write the same file (WAL, ``busy_timeout``); readers open it ``mode=ro`` (see the read API, job 2).
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import posix
from .base import BoundedHandler
from .entry import Entry
from .model import Limits, RecordOptions

SCHEMA_VERSION = 1
BATCH = 200
VACUUM_STEP = 2000
WAL_LIMIT = 16 * 1024 * 1024
ROW_OVERHEAD = 600      # per-row cost of the four indexes, added to twice the payload when counting pending bytes
TABLES = (
    "CREATE TABLE IF NOT EXISTS log (seq INTEGER PRIMARY KEY, ts REAL, logger TEXT, level INTEGER, kind TEXT, "
    "rid TEXT, model TEXT, msg TEXT, fields TEXT, body_bytes INTEGER, uid TEXT UNIQUE)",
    "CREATE TABLE IF NOT EXISTS body (seq INTEGER PRIMARY KEY, data TEXT)",
    "CREATE INDEX IF NOT EXISTS log_ts ON log(ts)",
    "CREATE INDEX IF NOT EXISTS log_logger_ts ON log(logger, ts)",
    "CREATE INDEX IF NOT EXISTS log_rid ON log(rid)",
    "CREATE INDEX IF NOT EXISTS log_model_ts ON log(model, ts)",
)
# Live writes are a plain INSERT with uid NULL (identical records in one tick must both stay); only the import
# path (job 2) uses INSERT OR IGNORE on the content uid.
INSERT_LOG = ("INSERT INTO log (ts, logger, level, kind, rid, model, msg, fields, body_bytes, uid) "
              "VALUES (?,?,?,?,?,?,?,?,?,?)")


def _one(conn: sqlite3.Connection, sql: str) -> int:
    row = conn.execute(sql).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def _set_wal(conn: sqlite3.Connection) -> None:
    """WAL needs a moment of exclusive access on first use; another process may be doing the same."""
    for attempt in range(20):
        try:
            conn.execute("PRAGMA journal_mode=WAL").fetchall()
            return
        except sqlite3.OperationalError:
            if attempt == 19:
                raise
            time.sleep(0.05 * (attempt + 1))


class SqliteBackend(BoundedHandler):
    def __init__(self, name: str, path: Path, limits: Limits, options: RecordOptions, **kw: Any) -> None:
        super().__init__(name, limits, options, **kw)
        self.path = Path(path)
        self.conn: sqlite3.Connection | None = None

    # ---- open ----
    def _open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fresh = not self.path.exists() or self.path.stat().st_size == 0
        if not self.path.exists():      # create it private before sqlite does (the umask would make it 0644)
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600))
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        try:
            if fresh:
                conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
            _set_wal(conn)
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute(f"PRAGMA journal_size_limit={WAL_LIMIT}")
            self._create_tables(conn)
        except Exception:
            conn.close()
            raise
        self.conn = conn
        for suffix in ("", "-wal", "-shm"):
            try:
                posix.make_private(f"{self.path}{suffix}")
            except OSError:
                pass

    @staticmethod
    def _create_tables(conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in TABLES:
                conn.execute(statement)
            if _one(conn, "PRAGMA user_version") == 0:
                conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

    # ---- write ----
    def _write(self, entry: Entry) -> int:
        conn = self.conn
        assert conn is not None
        body_bytes = len(entry.body.encode("utf-8", "replace")) if entry.body is not None else 0
        conn.execute("BEGIN IMMEDIATE")
        try:
            cur = conn.execute(INSERT_LOG, (entry.ts, entry.logger, entry.levelno, entry.kind, entry.rid, entry.model,
                                            entry.msg, entry.fields, body_bytes, None))
            if entry.body is not None:
                conn.execute("INSERT INTO body (seq, data) VALUES (?, ?)", (cur.lastrowid, entry.body))
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        return 2 * entry.size + ROW_OVERHEAD

    # ---- size and retention ----
    def content_bytes(self) -> int:
        """Bytes in use inside the database file (pages minus free pages); the WAL is counted apart."""
        conn = self.conn
        assert conn is not None
        pages = _one(conn, "PRAGMA page_count") - _one(conn, "PRAGMA freelist_count")
        return pages * _one(conn, "PRAGMA page_size")

    def wal_bytes(self) -> int:
        try:
            return self.path.with_name(self.path.name + "-wal").stat().st_size
        except OSError:
            return 0

    def _delete_batch(self, seqs: Sequence[int]) -> bool:
        """Delete these rows (head and body in one transaction). False when ``on_expire`` vetoed it."""
        if self.on_expire is not None and self.on_expire("rows", list(seqs)) is False:
            return False
        conn = self.conn
        assert conn is not None
        params = [(s,) for s in seqs]
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.executemany("DELETE FROM body WHERE seq=?", params)
            conn.executemany("DELETE FROM log WHERE seq=?", params)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return True

    def _delete_while(self, select: str, args: tuple[Any, ...], keep_going: Any = None) -> int:
        conn = self.conn
        assert conn is not None
        total = 0
        while keep_going is None or keep_going():
            seqs = [r[0] for r in conn.execute(select, args)]
            if not seqs or not self._delete_batch(seqs):
                break
            total += len(seqs)
        return total

    def _vacuum(self) -> None:
        conn = self.conn
        assert conn is not None
        if _one(conn, "PRAGMA auto_vacuum") != 2:
            return
        for _ in range(5000):
            if _one(conn, "PRAGMA freelist_count") == 0:
                break
            conn.execute(f"PRAGMA incremental_vacuum({VACUUM_STEP})").fetchall()

    def _checkpoint(self) -> None:
        conn = self.conn
        assert conn is not None
        mode = "RESTART" if self.wal_bytes() > 2 * WAL_LIMIT else "PASSIVE"
        conn.execute(f"PRAGMA wal_checkpoint({mode})").fetchall()

    def _enforce(self, fraction: float) -> int:
        if self.limits.keep:
            self.keep_warning(self.content_bytes())
            self._checkpoint()
            return 0
        oldest = f"SELECT seq FROM log ORDER BY seq LIMIT {BATCH}"
        deleted = self._delete_while(f"SELECT seq FROM log WHERE ts < ? ORDER BY ts LIMIT {BATCH}", (self.cutoff(),))
        target = int(self.limits.max_bytes * fraction)
        deleted += self._delete_while(oldest, (), lambda: self.content_bytes() > target)
        self._vacuum()
        self._checkpoint()
        return deleted

    # ---- info ----
    def usage(self) -> dict[str, Any]:
        self.acquire()
        try:
            if not self._ensure_open():
                return {"type": "sqlite", "available": False, "dropped": self.dropped, "written": self.written}
            conn = self.conn
            assert conn is not None
            oldest = conn.execute("SELECT MIN(ts) FROM log").fetchone()[0]
            return {"type": "sqlite", "available": True, "bytes": self.content_bytes(), "wal_bytes": self.wal_bytes(),
                    "disk_bytes": self.path.stat().st_size + self.wal_bytes(), "records": _one(conn, "SELECT COUNT(*) FROM log"),
                    "oldest": oldest, "dropped": self.dropped, "written": self.written, "keep": self.limits.keep}
        finally:
            self.release()

    def _close(self) -> None:
        conn, self.conn = self.conn, None
        if conn is None:
            return
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        except sqlite3.Error:
            pass
        conn.close()
