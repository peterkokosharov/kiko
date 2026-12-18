# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``LogReader``: the read API of a ``sqlite`` backend (web pages, the spy, export). Read-only, short transactions.

It opens the database ``mode=ro``. SQLite cannot create the ``-shm`` file in that mode, so a WAL database that no
writer has open (cleanly closed: no ``-wal``/``-shm``) fails to open; the reader then retries and finally falls back
to a normal connection with ``PRAGMA query_only=1`` (it still never writes a row).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

MAX_LIMIT = 1000
COLUMNS = "seq, ts, logger, level, kind, rid, model, msg, fields, body_bytes"


def open_readonly(path: Path, retries: int = 5) -> sqlite3.Connection:
    """A read-only connection to ``path`` (see the module note on the fallback)."""
    uri = f"file:{Path(path).as_posix()}?mode=ro"
    for attempt in range(retries):
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=30, check_same_thread=False)
            conn.execute("SELECT 1 FROM log LIMIT 1").fetchall()   # an empty or half-created db has no table yet
            return conn
        except sqlite3.OperationalError:
            time.sleep(0.02 * (attempt + 1))
    if not Path(path).exists():
        raise FileNotFoundError(str(path))
    # mode=rw never creates a file: a database that vanished meanwhile is an error, not an empty new one
    conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=rw", uri=True, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA query_only=1")
    return conn


def _like(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _row(row: tuple[Any, ...]) -> dict[str, Any]:
    seq, ts, logger, level, kind, rid, model, msg, fields, body_bytes = row[:10]
    return {"seq": seq, "ts": ts, "logger": logger, "level": level, "level_name": logging.getLevelName(level),
            "kind": kind, "rid": rid, "model": model, "msg": msg,
            "fields": json.loads(fields) if fields else None, "body_bytes": body_bytes}


class LogReader:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = open_readonly(self.path)
        return self._conn

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            conn.close()

    def __enter__(self) -> LogReader:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    FILTERS = ("since", "until", "logger", "level_min", "model", "rid", "text")

    @classmethod
    def _where(cls, filters: dict[str, Any]) -> tuple[str, list[Any]]:
        unknown = set(filters) - set(cls.FILTERS)
        if unknown:
            raise TypeError(f"unknown filter(s): {', '.join(sorted(unknown))}")
        f = {k: v for k, v in filters.items() if v is not None and v != ""}
        clauses: list[str] = []
        args: list[Any] = []
        if "since" in f:
            clauses.append("ts >= ?")
            args.append(f["since"])
        if "until" in f:
            clauses.append("ts < ?")
            args.append(f["until"])
        if "logger" in f:
            clauses.append("(logger = ? OR logger LIKE ? ESCAPE '\\')")
            args += [f["logger"], _like(f["logger"]) + ".%"]
        if "level_min" in f:
            clauses.append("level >= ?")
            args.append(f["level_min"])
        for column in ("model", "rid"):
            if column in f:
                clauses.append(f"{column} = ?")
                args.append(f[column])
        if "text" in f:
            clauses.append("msg LIKE ? ESCAPE '\\'")
            args.append("%" + _like(f["text"]) + "%")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", args

    def query(self, limit: int = 100, offset: int = 0, **filters: Any) -> list[dict[str, Any]]:
        """Newest first, without bodies. Filters (keywords, all optional): ``since`` (>=), ``until`` (<), ``logger``
        (the name and everything below it), ``level_min``, ``model``, ``rid``, ``text`` (substring). ``limit`` <= 1000."""
        where, args = self._where(filters)
        limit = max(1, min(int(limit), MAX_LIMIT))
        sql = f"SELECT {COLUMNS} FROM log{where} ORDER BY ts DESC, seq DESC LIMIT ? OFFSET ?"
        return [_row(r) for r in self.conn.execute(sql, [*args, limit, max(0, int(offset))])]

    def count(self, **filters: Any) -> int:
        where, args = self._where(filters)
        return int(self.conn.execute(f"SELECT COUNT(*) FROM log{where}", args).fetchone()[0])

    def get(self, key: int | str) -> dict[str, Any] | None:
        """One record with its body, by ``seq`` (int) or ``rid`` (text; the newest one)."""
        column, order = ("seq", "") if isinstance(key, int) else ("rid", " ORDER BY seq DESC")
        row = self.conn.execute(f"SELECT {COLUMNS} FROM log WHERE {column} = ?{order} LIMIT 1", (key,)).fetchone()
        if row is None:
            return None
        found = _row(row)
        data = self.conn.execute("SELECT data FROM body WHERE seq = ?", (found["seq"],)).fetchone()
        found["body"] = data[0] if data else None
        return found

    def tail(self, after_seq: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        """Oldest first, everything after ``after_seq`` (a follower calls it with the last seq it saw)."""
        limit = max(1, min(int(limit), MAX_LIMIT))
        sql = f"SELECT {COLUMNS} FROM log WHERE seq > ? ORDER BY seq LIMIT ?"
        return [_row(r) for r in self.conn.execute(sql, (int(after_seq), limit))]

    def stats(self) -> dict[str, Any]:
        """Records, oldest and newest ts, bytes of the database file and its WAL."""
        count, oldest, newest = self.conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM log").fetchone()
        wal = self.path.with_name(self.path.name + "-wal")
        return {"records": count, "oldest": oldest, "newest": newest, "file_bytes": self.path.stat().st_size,
                "wal_bytes": wal.stat().st_size if wal.exists() else 0}

    def iter_rows(self, where: str, args: list[Any], batch: int = 1000) -> Iterator[tuple[Any, ...]]:
        """Keyset-paged ``(seq, ts, logger, level, kind, rid, model, msg, fields, body)`` rows in (ts, seq) order, for
        export: a bounded number of rows per query, safe while a writer is busy."""
        last_ts, last_seq = float("-inf"), -1
        sql = (f"SELECT l.seq, l.ts, l.logger, l.level, l.kind, l.rid, l.model, l.msg, l.fields, b.data FROM log l "
               f"LEFT JOIN body b ON b.seq = l.seq WHERE {where or '1'} AND (l.ts > ? OR (l.ts = ? AND l.seq > ?)) "
               f"ORDER BY l.ts, l.seq LIMIT ?")
        while True:
            rows = self.conn.execute(sql, [*args, last_ts, last_ts, last_seq, batch]).fetchall()
            if not rows:
                return
            yield from rows
            last_seq, last_ts = rows[-1][0], rows[-1][1]
