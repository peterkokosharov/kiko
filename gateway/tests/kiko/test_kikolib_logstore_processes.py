# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore with several processes: two writers on one logs.db, one writer per file name, crashes."""
import json
import logging
import sqlite3
import subprocess
import sys
import threading
import time

from kikolib.logstore import FileBackend, Limits, MemoryBackend, RecordOptions, SqliteBackend

if __package__:
    from .logstore_support import WORKER, clean_logging, disk_bytes, make_record, rows  # noqa: F401
else:
    from logstore_support import WORKER, clean_logging, disk_bytes, make_record, rows  # noqa: F401


def spawn(*args, stdin=False):
    return subprocess.Popen([sys.executable, str(WORKER), *map(str, args)], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, stdin=subprocess.PIPE if stdin else subprocess.DEVNULL, text=True)


def finish(proc, timeout=120):
    if proc.stdin is not None and proc.stdin.closed:   # POSIX communicate() flushes stdin first: a closed one raises ValueError
        proc.stdin = None
    out, err = proc.communicate(timeout=timeout)
    assert proc.returncode == 0, err
    return out


def kill_after_start(proc):
    """Wait for the worker's 'started' line, then kill it while it is still writing."""
    assert proc.stdout.readline().strip() == "started"
    proc.kill()
    proc.wait(timeout=30)
    proc.stdout.close()
    proc.stderr.close()


# ---- T5: two writers and a reader on one logs.db ----------------------------------------------------------------

def test_two_processes_write_one_db_while_a_third_reads_it(tmp_path):
    db = tmp_path / "logs.db"
    seed = SqliteBackend("w", db, Limits(3650, 512), RecordOptions())
    seed.handle(logging.LogRecord("seed", logging.INFO, __file__, 1, "seed", (), None))   # opens lazily: write to create the tables
    seed.close()
    a, b = spawn("sqlite", db, 1500, "a", 512), spawn("sqlite", db, 1500, "b", 512)
    errors, reads = [], [0]
    stop = threading.Event()

    def reader():
        while not stop.is_set():       # mode=ro cannot create the -shm file: it opens once a writer is running
            try:
                con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=30)
                con.execute("PRAGMA query_only=1")
                break
            except sqlite3.OperationalError:
                time.sleep(0.02)
        else:
            return
        while not stop.is_set():
            try:
                reads[0] += con.execute("SELECT COUNT(*) FROM log").fetchone()[0] >= 0
                con.execute("SELECT seq, rid FROM log ORDER BY seq DESC LIMIT 20").fetchall()
            except sqlite3.Error as exc:       # a reader must never see an error
                errors.append(repr(exc))
        con.close()

    t = threading.Thread(target=reader)
    t.start()
    try:
        assert finish(a).startswith("done 0") and finish(b).startswith("done 0")
    finally:
        stop.set()
        t.join(30)
    assert errors == [] and reads[0] > 0
    rids = [r[0] for r in rows(db, "SELECT rid FROM log WHERE logger != 'seed'")]
    assert len(rids) == 3000 and len(set(rids)) == 3000                        # unique, nothing lost
    assert rows(db, "SELECT COUNT(*) FROM body") == [(3000,)]
    assert rows(db, "PRAGMA integrity_check") == [("ok",)]


def test_two_writers_over_a_small_cap_keep_the_bound_within_one_slack_per_writer(tmp_path):
    db = tmp_path / "logs.db"
    SqliteBackend("w", db, Limits(3650, 1), RecordOptions()).close()
    procs = [spawn("sqlite", db, 1800, tag, 1) for tag in ("a", "b")]
    for p in procs:
        finish(p)
    cap = 1024 * 1024
    file_bytes, wal_bytes = disk_bytes(db)
    # 0.9 x cap after a trim + one slack (a tenth of the cap) per writer process + one record
    assert file_bytes <= cap + cap // 10 + 16 * 1024 and wal_bytes <= 16 * 1024 * 1024
    assert rows(db, "PRAGMA integrity_check") == [("ok",)] and rows(db, "SELECT COUNT(*) FROM log")[0][0] > 100


# ---- T6: one writer per file name -------------------------------------------------------------------------------

def test_a_file_name_has_one_writer_across_processes(tmp_path):
    holder = spawn("hold", tmp_path, "app", stdin=True)
    try:
        assert holder.stdout.readline().strip() == "ready"
        fallback = MemoryBackend(RecordOptions())
        mine = FileBackend("app", tmp_path / "app.log", Limits(), RecordOptions(), fallback=fallback)
        mine.handle(make_record(level=logging.ERROR, msg="second process"))
        assert mine.dropped == 1 and fallback.messages() == ["second process"] and mine.usage()["available"] is False
    finally:
        holder.stdin.close()
        finish(holder)
    segments = list(tmp_path.glob("app-*.log"))
    assert len(segments) == 1
    lines = segments[0].read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["rid"] == "hold-0"          # only the holder wrote, intact
    mine._next_open = 0.0                                                      # holder gone, back-off over
    mine.handle(make_record(msg="now mine"))
    assert "now mine" in mine.current_path().read_text(encoding="utf-8")
    mine.close()


def test_a_losing_writer_process_reports_fallback(tmp_path):
    mine = FileBackend("app", tmp_path / "app.log", Limits(), RecordOptions())
    mine.handle(make_record(msg="mine first"))
    other = spawn("hold", tmp_path, "app", stdin=True)
    assert other.stdout.readline().strip() == "fallback"
    other.stdin.close()
    finish(other)
    mine.close()


# ---- T7: a killed writer ----------------------------------------------------------------------------------------

def test_a_killed_file_writer_leaves_no_stale_lock_and_the_next_write_is_fine(tmp_path):
    proc = spawn("forever", tmp_path, "app")
    kill_after_start(proc)
    segment = next(tmp_path.glob("app-*.log"))
    with open(segment, "ab") as f:
        f.write(b'{"ts":"torn')                                                # make sure the last line is torn
    mine = FileBackend("app", tmp_path / "app.log", Limits(), RecordOptions(fmt="jsonl"))
    mine.handle(make_record(msg="after the kill"))
    assert mine.dropped == 0 and mine.current_path() == segment
    good, bad = 0, 0
    for line in segment.read_text(encoding="utf-8").splitlines():
        try:
            json.loads(line)
            good += 1
        except ValueError:
            bad += 1
    assert good >= 20 and bad == 1 and json.loads(segment.read_text(encoding="utf-8").splitlines()[-1])["msg"] == "after the kill"
    mine.close()


def test_a_killed_sqlite_writer_leaves_a_database_that_opens_and_takes_writes(tmp_path):
    db = tmp_path / "logs.db"
    kill_after_start(spawn("forever-sqlite", db))
    mine = SqliteBackend("s", db, Limits(), RecordOptions())
    mine.handle(make_record(msg="after the kill"))
    assert mine.dropped == 0
    assert rows(db, "PRAGMA integrity_check") == [("ok",)]
    assert rows(db, "SELECT COUNT(*) FROM log")[0][0] >= 21
    mine.close()
