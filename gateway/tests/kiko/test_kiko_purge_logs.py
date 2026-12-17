# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""kiko_lite.purge: manual purge-logs and the retention loop; temp DB files only (never ~/.kiko)."""
import sqlite3
import time

import pytest

from kiko_lite import cli, purge
from kiko_lite.db import Database


def _db(tmp_path):
    path = tmp_path / "kiko.db"
    Database(path)  # creates the real schema (billing, responses, ...)
    con = sqlite3.connect(path)
    pad = "x" * 20000
    con.executemany("INSERT INTO responses (id, input_json, output_json, created_at) VALUES (?,?,?,?)", [
        ("old1", pad, pad, "2020-01-01 00:00:00"),
        ("old2", pad, pad, "2020-01-02 00:00:00"),
        ("new1", "{}", "{}", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())),
    ])
    con.execute("INSERT INTO billing (model, tokens_in, tokens_out, cost_usd, ts) VALUES ('m', 1, 2, 0.5, '2020-01-01T00:00:00+00:00')")
    con.commit()
    con.close()
    return path


def _ids(path):
    con = sqlite3.connect(path)
    try:
        return sorted(r[0] for r in con.execute("SELECT id FROM responses")), con.execute("SELECT COUNT(*) FROM billing").fetchone()[0]
    finally:
        con.close()


def test_purge_deletes_only_old_and_keeps_billing(tmp_path):
    path = _db(tmp_path)
    deleted, before, after = purge.purge_logs(path, days=1)
    assert deleted == 2 and after < before
    assert _ids(path) == (["new1"], 1)
    assert sqlite3.connect(path).execute("PRAGMA auto_vacuum").fetchone()[0] == 2  # INCREMENTAL


def test_purge_no_vacuum_and_refuses_days_below_one(tmp_path):
    path = _db(tmp_path)
    with pytest.raises(ValueError):
        purge.purge_logs(path, days=0)
    assert _ids(path)[0] == ["new1", "old1", "old2"]
    assert purge.purge_logs(path, days=1, vacuum=False)[0] == 2


def test_cli_command(tmp_path, capsys):
    path = _db(tmp_path)
    assert cli.main(["purge-logs", "--db", str(path), "--days", "1"]) == 0
    out = capsys.readouterr().out
    assert "2 row(s) deleted" in out and "MB" in out
    assert cli.main(["purge-logs", "--db", str(path), "--days", "0"]) == 1


def test_retention_loop_deletes_old_rows(tmp_path):
    path = _db(tmp_path)
    p = purge.make_pruner(path, lambda: 2, interval=0.05)
    p.start()
    try:
        for _ in range(100):
            if _ids(path)[0] == ["new1"]:
                break
            time.sleep(0.05)
    finally:
        p.stop()
    assert _ids(path) == (["new1"], 1)
    assert p._thread is not None and not p._thread.is_alive()


def test_retention_zero_disables(tmp_path):
    path = _db(tmp_path)
    p = purge.make_pruner(path, lambda: 0, interval=0.05)
    p.start()
    time.sleep(0.3)
    p.stop()
    assert _ids(path) == (["new1", "old1", "old2"], 1)


def test_retention_pass_incremental_frees_space(tmp_path):
    path = tmp_path / "n.db"
    Database(path)
    assert sqlite3.connect(path).execute("PRAGMA auto_vacuum").fetchone()[0] == 2  # new dbs are born incremental
    path = _db(tmp_path)
    purge.purge_logs(path, days=3650, vacuum=True)  # nothing old enough; switches the file to INCREMENTAL
    size = purge.db_bytes(path)
    assert purge.retention_pass(path, 2) == 2
    assert purge.db_bytes(path) < size and _ids(path) == (["new1"], 1)


def test_retention_error_does_not_kill_loop(tmp_path):
    p = purge.make_pruner(tmp_path / "missing" / "x.db", lambda: 2, interval=0.05)
    p.start()
    time.sleep(0.2)
    assert p._thread.is_alive()
    p.stop()


def test_purge_switches_plain_wal_db_to_incremental(tmp_path):
    path = tmp_path / "plain.db"
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE responses (id TEXT PRIMARY KEY, input_json TEXT, output_json TEXT, created_at TEXT)")
    con.executemany("INSERT INTO responses VALUES (?,?,?,?)",
                    [(f"o{i}", "x", "y", "2020-01-01 00:00:00") for i in range(450)] + [("n", "x", "y", "2999-01-01 00:00:00")])
    con.commit()
    assert con.execute("PRAGMA auto_vacuum").fetchone()[0] == 0
    con.close()
    assert purge.purge_logs(path, days=1)[0] == 450  # more than one batch
    con = sqlite3.connect(path)
    assert con.execute("PRAGMA auto_vacuum").fetchone()[0] == 2
    assert con.execute("SELECT COUNT(*) FROM responses").fetchone()[0] == 1
    con.close()


def test_configured_days():
    assert purge.configured_days({}) == 2
    assert purge.configured_days({"logs": {"log_retention_days": 0}}) == 0
    assert purge.configured_days({"logs": {"log_retention_days": 7}}) == 7
    assert purge.configured_days({"logs": {"log_retention_days": -1}}) == 2
    assert purge.configured_days({"logs": {"log_retention_days": "x"}}) == 2
