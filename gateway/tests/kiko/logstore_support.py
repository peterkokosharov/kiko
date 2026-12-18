# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Shared helpers of the kikolib.logstore tests (not a test module): a fake clock, record factory, db reader and a
fixture that puts the stdlib logging tree back after every test."""
import logging
import os
import sqlite3
from pathlib import Path

import pytest

from kikolib import logstore

HERE = Path(__file__).resolve().parent
GATEWAY = HERE.parents[1]
WORKER = HERE / "logstore_worker.py"
DAY = 86400.0
T0 = 1_800_000_000.0     # 2027-01-15 08:00 UTC; a fixed "now" for fake-clock tests


class Clock:
    """A settable clock: ``clock()`` returns ``clock.t``."""

    def __init__(self, t: float = T0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def make_record(logger: str = "t.x", level: int = logging.INFO, msg: str = "hello", created: float | None = None,
                **extra) -> logging.LogRecord:
    rec = logging.getLogger(logger).makeRecord(logger, level, __file__, 1, msg, (), None, extra=extra or None)
    if created is not None:
        rec.created = created
    return rec


def rows(db: Path, sql: str = "SELECT * FROM log ORDER BY seq") -> list[tuple]:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def disk_bytes(db: Path) -> tuple[int, int]:
    """(database file bytes, WAL bytes)."""
    wal = db.with_name(db.name + "-wal")
    return db.stat().st_size, (wal.stat().st_size if wal.exists() else 0)


def write_ini(path: Path, text: str, bump: int = 0) -> Path:
    """Write ``text``; ``bump`` moves the mtime forward so a rewrite is seen even on a coarse clock."""
    path.write_text(text, encoding="utf-8", newline="\n")
    if bump:
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + bump * 2_000_000_000))
    return path


@pytest.fixture(autouse=True)
def clean_logging():
    """No test leaves handlers, levels or a configured store behind."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    logstore.shutdown()
    root.handlers[:] = handlers
    root.setLevel(level)


def fill_db(db: Path, specs: list[dict], days: int = 3650) -> None:
    """Write records (dicts: logger, level, msg, ts, + extras like rid/model/body/fields) to a sqlite store at ``db``."""
    from kikolib.logstore import Limits, RecordOptions, SqliteBackend
    backend = SqliteBackend("seed", db, Limits(days, 10240, keep=True), RecordOptions(body="full"))
    for spec in specs:
        spec = dict(spec)
        rec = make_record(spec.pop("logger", "t.x"), spec.pop("level", logging.INFO), spec.pop("msg", "m"),
                          created=spec.pop("ts"), **spec)
        backend.handle(rec)
    backend.close()


# ---- kiko's own logging (kiko_lite.logsini) -------------------------------------------------------------------

def bodies_db_path():
    """logs/logs.db in the (per-test, isolated) kiko config folder."""
    from kikolib import config
    return config.config_dir() / "logs" / "logs.db"


def body_rows(wait: float = 0.0) -> list[dict]:
    """The stored exchanges of this test (``kiko.bodies`` records), oldest first, shaped like the old ``responses``
    rows: id, input_json, output_json (+ model). ``wait`` seconds: poll until at least one row exists (a stream writes
    its row when its generator ends)."""
    import json
    import time
    end = time.monotonic() + wait
    while True:
        out = []
        db = bodies_db_path()
        if db.exists():
            for r in rows(db, "SELECT l.rid, l.model, b.data FROM log l JOIN body b ON b.seq = l.seq "
                              "WHERE l.logger = 'kiko.bodies' ORDER BY l.seq"):
                data = json.loads(r[2])
                out.append({"id": r[0], "model": r[1], "input_json": data["input"], "output_json": data["output"]})
        if out or time.monotonic() >= end:
            return out
        time.sleep(0.05)


@pytest.fixture
def kiko_logs():
    """kiko's logging as the app configures it (default logs.ini in the isolated config folder); undone after."""
    from kikolib import config
    from kiko_lite import logsini
    store = logstore.configure("kiko", logsini.ensure(config.config_dir(), {}), env={}, exe_dir=None, poll_seconds=3600)
    yield store
    logstore.shutdown()
