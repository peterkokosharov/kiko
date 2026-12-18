# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5, claude-sonnet-5-5
"""kiko_lite.purge: the manual ``purge-logs`` (legacy ``responses`` rows + the retention of logs.ini now); the old
retention loops are gone. Temp files only (never ~/.kiko)."""
import sqlite3
import time

import pytest

from kiko_lite import cli, logsini, purge
from kiko_lite.db import Database
from kikolib import config

from .logstore_support import clean_logging, fill_db, rows  # noqa: F401  (clean_logging: autouse fixture)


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


def test_the_retention_loops_are_gone():
    from kiko_runtime_lib.config import Config
    from kiko_runtime_lib.server import Server
    for name in ("make_pruner", "retention_pass", "configured_days", "RETENTION_INTERVAL"):
        assert not hasattr(purge, name), name
    assert not hasattr(Database, "prune_logs")
    assert not hasattr(Server(Config(home="x")), "_resp_pruner")


def test_retention_zero_or_old_billing_never_deletes_billing(tmp_path, capsys):
    path = _db(tmp_path)
    assert cli.main(["purge-logs", "--db", str(path), "--days", "1"]) == 0
    assert _ids(path)[1] == 1                                           # the 2020 billing row is still there


def test_purge_logs_applies_the_retention_of_logs_ini(tmp_path, capsys):
    path = _db(tmp_path)
    cfg = config.config_dir()
    logsini.ensure(cfg, {})
    db = cfg / "logs" / "logs.db"
    now = time.time()
    fill_db(db, [{"logger": "kiko.bodies", "msg": f"old{i}", "ts": now - 60 * 86400 + i, "rid": f"o{i}"}
                 for i in range(10)] + [{"logger": "kiko.bodies", "msg": "fresh", "ts": now - 60, "rid": "n"}])
    assert purge.enforce_logs()["bodies"] == 10                         # 35 days is the default of the bodies backend
    assert [r[0] for r in rows(db, "SELECT rid FROM log")] == ["n"]
    fill_db(db, [{"logger": "kiko.bodies", "msg": "again", "ts": now - 90 * 86400, "rid": "o2"}])
    assert cli.main(["purge-logs", "--db", str(path), "--days", "1"]) == 0
    out = capsys.readouterr().out
    assert "purge-logs [bodies]: retention and size cap applied, 1 removed" in out
    assert _ids(path)[1] == 1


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
