# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kiko on the log store: default logs.ini, bodies routed to logs/logs.db, the one-time migration of old ``responses``
rows (billing untouched, safe to rerun), and the web Text log / spy reading the new place. Temp files only."""
import json
import logging
import sqlite3
import time

import pytest

from kiko_lite import cli, logmigrate, logsini
from kiko_lite.db import Database
from kikolib import config, logstore
from kikolib.logstore import LogReader, parse_text
from web import billing as web_billing

from .logstore_support import bodies_db_path, body_rows, clean_logging, kiko_logs, rows  # noqa: F401  (fixtures)

DAY = 86400


def stamp(seconds_ago):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - seconds_ago))


def seed(tmp_path, old=3, new=450):
    """A kiko.db with ``old`` responses beyond the 35-day retention, ``new`` inside it and 4 billing rows."""
    path = tmp_path / "kiko.db"
    db = Database(path)
    con = sqlite3.connect(path)
    data = [(f"old{i}", json.dumps({"model": "m"}), "{}", stamp(60 * DAY + i)) for i in range(old)]
    data += [(f"new{i:04d}", json.dumps({"model": f"claude-{i}", "messages": [{"role": "user", "content": f"q{i}"}]}),
              json.dumps({"content": [{"type": "text", "text": f"a{i}"}]}), stamp(DAY + i)) for i in range(new)]
    con.executemany("INSERT INTO responses (id, input_json, output_json, created_at) VALUES (?,?,?,?)", data)
    con.commit()
    con.close()
    for i in range(4):
        db.add_billing(f"m{i}", 10 * i, 5, 0.25 * (i + 1), request_id=f"new{i:04d}", upstream_model=f"up/m{i}")
    old_billing = (time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 400 * DAY)))
    db.add_billing("ancient", 1, 1, 9.5, ts=old_billing)                 # far older than any retention
    return db, path


def billing_state(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT COUNT(*), ROUND(COALESCE(SUM(cost_usd), 0), 6) FROM billing").fetchone()
    finally:
        con.close()


def responses_count(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT COUNT(*) FROM responses").fetchone()[0]
    finally:
        con.close()


# ---- the default logs.ini ----------------------------------------------------------------------------------------

def test_default_ini_routes_bodies_to_a_bounded_sqlite_file_and_everything_else_to_a_file_and_the_console():
    cfg = parse_text(logsini.DEFAULT_INI, "logs.ini", None, "kiko")
    bodies = logstore.limits_from(cfg.backends["bodies"].options)
    assert (bodies.retention_days, bodies.max_mb, bodies.keep) == (35, 10240, False)
    assert cfg.backends["bodies"].type == "sqlite" and cfg.backends["bodies"].opt("redact") == "yes"
    assert cfg.backends["bodies"].opt("body") == "full"
    assert (logstore.limits_from(cfg.backends["app"].options).retention_days, cfg.backends["app"].type) == (14, "file")
    assert [n for n, _ in logstore.where(cfg, "kiko.bodies", "INFO")] == ["bodies"]            # and nowhere else
    assert [n for n, _ in logstore.where(cfg, "kiko_lite.resolver", "INFO")] == ["app"]       # the console: warnings only
    assert [n for n, _ in logstore.where(cfg, "kiko_lite.resolver", "WARNING")] == ["app", "console"]
    assert logstore.where(cfg, "kiko_lite.resolver", "DEBUG") == []
    assert cfg.warnings == []


def test_ensure_writes_the_default_once_and_never_overwrites_or_follows_an_env_override(tmp_path):
    ini = logsini.ensure(tmp_path / "home", {})
    assert ini == tmp_path / "home" / "logs.ini" and ini.read_text(encoding="utf-8") == logsini.DEFAULT_INI
    ini.write_text("# mine\n", encoding="utf-8")
    assert logsini.ensure(tmp_path / "home", {}) == ini and ini.read_text(encoding="utf-8") == "# mine\n"
    assert logsini.ensure(tmp_path / "other", {"KIKO_LOGS_INI": str(tmp_path / "x.ini")}) is None
    assert not (tmp_path / "other").exists()


# ---- bodies go to logs.db ----------------------------------------------------------------------------------------

def test_add_response_logs_to_logs_db_masked_and_not_to_the_text_file_or_kiko_db(tmp_path, kiko_logs):
    db = Database(tmp_path / "kiko.db")
    secret = "sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWX"
    db.add_response("rid-1", json.dumps({"model": "m", "key": secret}), '{"ok": true}', "up/m")
    (row,) = body_rows()
    assert row["id"] == "rid-1" and row["model"] == "up/m" and secret not in row["input_json"]
    assert "sk-ant-***" in row["input_json"]
    assert responses_count(db.path) == 0
    logging.getLogger("kiko_lite.test").info("plain message")
    app_log = kiko_logs.handlers["app"][1].current_path()
    text = app_log.read_text(encoding="utf-8")
    assert "plain message" in text and "rid-1" not in text and "exchange" not in text


def test_logs_ini_can_send_the_bodies_to_null_without_a_code_change(tmp_path, kiko_logs):
    cfg = config.config_dir()
    (cfg / "logs.ini").write_text(logsini.DEFAULT_INI.replace("to = bodies", "to = null"), encoding="utf-8")
    assert kiko_logs.poll(force=True)
    Database(tmp_path / "kiko.db").add_response("gone", "{}", "{}")
    assert body_rows() == []


# ---- the migration -----------------------------------------------------------------------------------------------

def test_migration_moves_the_window_deletes_the_old_and_keeps_billing(tmp_path):
    db, path = seed(tmp_path)
    before = billing_state(path)
    res = logmigrate.migrate(path, tmp_path / "logs.db", 35)
    assert (res.moved, res.deleted_old, res.already_there) == (450, 3, 0)
    assert billing_state(path) == before == (5, 1.0 * (0.25 + 0.5 + 0.75 + 1.0) + 9.5)
    assert res.billing_before == res.billing_after
    assert responses_count(path) == 0                                            # the table stays, empty
    with LogReader(tmp_path / "logs.db") as reader:
        assert reader.count(logger="kiko.bodies") == 450
        one = reader.get("new0007")
    assert one["model"] == "claude-7" and one["kind"] == "exchange" and one["logger"] == "kiko.bodies"
    body = json.loads(one["body"])
    assert json.loads(body["input"])["messages"][0]["content"] == "q7" and "a7" in body["output"]
    assert abs(one["ts"] - (time.time() - DAY - 7)) < 5                          # the original time, not the move time


def test_a_second_run_changes_nothing(tmp_path):
    db, path = seed(tmp_path, old=0, new=30)
    first = logmigrate.migrate(path, tmp_path / "logs.db", 35)
    again = logmigrate.migrate(path, tmp_path / "logs.db", 35)
    assert first.moved == 30 and (again.moved, again.deleted_old, again.already_there) == (0, 0, 0)
    with LogReader(tmp_path / "logs.db") as reader:
        assert reader.count() == 30


def test_a_run_interrupted_between_the_two_commits_finishes_without_duplicates(tmp_path):
    from kikolib.logstore import Limits, RecordOptions, SqliteBackend
    db, path = seed(tmp_path, old=0, new=20)
    logs = tmp_path / "logs.db"
    backend = SqliteBackend("t", logs, Limits(3650, 10240, keep=True), RecordOptions(body="full"))
    assert backend._ensure_open()
    con = sqlite3.connect(path)
    five = con.execute("SELECT rowid, id, input_json, output_json, created_at FROM responses ORDER BY rowid "
                       "LIMIT 5").fetchall()
    con.close()
    logmigrate._copy_batch(backend.conn, five, logmigrate.MigrationResult())     # copied and committed, kiko.db untouched
    backend.close()
    assert responses_count(path) == 20
    res = logmigrate.migrate(path, logs, 35)
    assert (res.moved, res.already_there) == (15, 5) and responses_count(path) == 0
    with LogReader(logs) as reader:
        assert reader.count() == 20


def test_a_failure_in_the_middle_loses_nothing_and_the_next_run_completes(tmp_path, monkeypatch):
    db, path = seed(tmp_path, old=0, new=450)
    real = logmigrate._copy_batch
    calls = []

    def flaky(logs, batch_rows, result):
        calls.append(1)
        if len(calls) == 2:
            raise sqlite3.OperationalError("disk is full")
        return real(logs, batch_rows, result)

    monkeypatch.setattr(logmigrate, "_copy_batch", flaky)
    with pytest.raises(sqlite3.OperationalError):
        logmigrate.migrate(path, tmp_path / "logs.db", 35)
    assert responses_count(path) == 250                                          # one batch of 200 was moved and deleted
    monkeypatch.undo()
    res = logmigrate.migrate(path, tmp_path / "logs.db", 35)
    assert res.moved == 250 and responses_count(path) == 0
    with LogReader(tmp_path / "logs.db") as reader:
        assert reader.count() == 450


def test_without_a_responses_table_there_is_nothing_to_do(tmp_path):
    path = tmp_path / "other.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE billing (cost_usd REAL)")
    con.commit()
    con.close()
    assert logmigrate.migrate(path, tmp_path / "logs.db", 35).moved == 0


def test_a_null_id_gets_a_stable_name_so_a_crash_cannot_duplicate_it(tmp_path):
    from kikolib.logstore import Limits, RecordOptions, SqliteBackend
    db, path = seed(tmp_path, old=0, new=2)
    con = sqlite3.connect(path)
    con.execute("INSERT INTO responses (id, input_json, output_json) VALUES (NULL, '{}', '{}')")
    con.commit()
    (rowid,) = con.execute("SELECT rowid FROM responses WHERE id IS NULL").fetchone()
    row = con.execute("SELECT rowid, id, input_json, output_json, created_at FROM responses WHERE id IS NULL").fetchall()
    con.close()
    backend = SqliteBackend("t", tmp_path / "logs.db", Limits(3650, 10240, keep=True), RecordOptions(body="full"))
    assert backend._ensure_open()
    logmigrate._copy_batch(backend.conn, row, logmigrate.MigrationResult())      # copied, kiko.db not yet cleaned
    backend.close()
    res = logmigrate.migrate(path, tmp_path / "logs.db", 35)
    assert (res.moved, res.already_there) == (2, 1) and responses_count(path) == 0
    with LogReader(tmp_path / "logs.db") as reader:
        assert reader.count() == 3 and reader.get(f"responses-{rowid}") is not None


def test_a_batch_stops_at_the_byte_limit(tmp_path, monkeypatch):
    db, path = seed(tmp_path, old=0, new=0)
    con = sqlite3.connect(path)
    con.executemany("INSERT INTO responses (id, input_json, output_json, created_at) VALUES (?,?,?,?)",
                    [(f"b{i}", "i" * 800, "o" * 800, stamp(i)) for i in range(10)])
    con.commit()
    con.close()
    sizes, real = [], logmigrate._copy_batch
    monkeypatch.setattr(logmigrate, "BATCH_BYTES", 4000)                      # 1600 bytes a row: two rows fit, three do not
    monkeypatch.setattr(logmigrate, "_copy_batch", lambda logs, rows, res: sizes.append(len(rows)) or real(logs, rows, res))
    assert logmigrate.migrate(path, tmp_path / "logs.db", 35).moved == 10
    assert sizes == [2] * 5
    huge = [("h", "x" * 9000, "y", stamp(5))]                                 # one row over the limit still goes, alone
    con = sqlite3.connect(path)
    con.executemany("INSERT INTO responses (id, input_json, output_json, created_at) VALUES (?,?,?,?)", huge)
    con.commit()
    con.close()
    sizes.clear()
    assert logmigrate.migrate(path, tmp_path / "logs.db", 35).moved == 1 and sizes == [1]


def test_a_named_db_in_its_own_folder_keeps_its_logs_there_not_in_the_users_home(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(home))
    monkeypatch.delenv("KIKO_CONFIG_DIR", raising=False)                          # the isolation fixture had set it
    monkeypatch.delenv("KIKO_DB_PATH", raising=False)
    data = tmp_path / "inst" / "data"
    data.mkdir(parents=True)
    db, path = seed(data, old=1, new=5)
    assert cli.main(["migrate-logs", "--db", str(path)]) == 0
    out = capsys.readouterr().out
    assert out.index("the text goes to") < out.index("moved")                    # said before anything is moved
    assert str(data / "logs.ini") in out and str(data / "logs" / "logs.db") in out
    assert (data / "logs.ini").exists() and rows(data / "logs" / "logs.db", "SELECT COUNT(*) FROM log") == [(5,)]
    assert not (home / ".kiko").exists() and not list(home.rglob("*"))
    assert not list((data / "logs").glob("kiko-*.log"))                           # enforce made no empty segment
    assert cli.main(["purge-logs", "--db", str(path)]) == 0
    assert not (home / ".kiko").exists() and "[bodies]" in capsys.readouterr().out


def test_kiko_db_path_in_the_environment_counts_as_explicit_too(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(home))
    monkeypatch.delenv("KIKO_CONFIG_DIR", raising=False)
    data = tmp_path / "inst" / "data"
    data.mkdir(parents=True)
    db, path = seed(data, old=0, new=3)
    monkeypatch.setenv("KIKO_DB_PATH", str(path))                                   # no --db flag, as the chain runs it
    assert cli.main(["migrate-logs"]) == 0
    assert str(data / "logs" / "logs.db") in capsys.readouterr().out
    assert rows(data / "logs" / "logs.db", "SELECT COUNT(*) FROM log") == [(3,)] and not list(home.rglob("*"))
    assert logsini.home_for(path, False, {}) is None                                # default path: the config folder
    assert logsini.home_for(path, True, {"KIKO_CONFIG_DIR": "x"}) is None           # a set config folder always wins
    assert logsini.home_for(path, True, {}) == path.resolve().parent


def test_with_a_config_dir_set_that_folder_stays_the_home(tmp_path, monkeypatch, capsys):
    other = tmp_path / "elsewhere"
    other.mkdir()
    db, path = seed(other, old=0, new=3)
    assert cli.main(["migrate-logs", "--db", str(path)]) == 0
    capsys.readouterr()
    assert (config.config_dir() / "logs.ini").exists() and not (other / "logs.ini").exists()


def test_the_retention_setting_says_it_is_deprecated_and_no_billing_is_deleted():
    setting = next(s for s in config.SETTINGS if s.name == "logs.retention_days")
    assert "DEPRECATED" in setting.help and "never deleted" in setting.help and "logs.ini" in setting.help


def test_migrate_logs_command(tmp_path, capsys):
    db, path = seed(tmp_path, old=2, new=40)
    assert cli.main(["migrate-logs", "--db", str(path)]) == 0
    out = capsys.readouterr().out
    assert "40 moved" in out and "2 older than the retention deleted" in out and "billing: 5 rows" in out
    assert (config.config_dir() / "logs.ini").exists()                           # the default was written
    assert body_rows()[0]["id"] == "new0000" and len(body_rows()) == 40
    assert cli.main(["migrate-logs", "--db", str(path), "--compact"]) == 0
    out = capsys.readouterr().out
    assert "0 moved" in out and "compact [" in out
    assert cli.main(["migrate-logs", "--db", str(tmp_path / "missing.db")]) == 1


def test_migrate_logs_refuses_when_bodies_are_not_routed_to_sqlite(tmp_path, capsys):
    db, path = seed(tmp_path, old=0, new=2)
    (config.config_dir() / "logs.ini").write_text(logsini.DEFAULT_INI.replace("to = bodies", "to = console"),
                                                  encoding="utf-8")
    assert cli.main(["migrate-logs", "--db", str(path)]) == 1
    assert "does not route kiko.bodies to a sqlite backend" in capsys.readouterr().err
    assert responses_count(path) == 2


# ---- web and spy read the new place ------------------------------------------------------------------------------

def test_the_web_text_log_reads_logs_db_and_joins_billing_by_request_id(tmp_path, capsys):
    db, path = seed(tmp_path, old=0, new=60)
    assert cli.main(["migrate-logs", "--db", str(path)]) == 0
    rows_, total = web_billing.stored_exchanges(db, 30, 0)
    assert total == 60 and len(rows_) == 30
    first = rows_[0]                                                             # newest first: new0000 is the newest
    assert first["id"] == "new0000" and "q0" in first["input_json"] and "a0" in first["output_json"]
    assert first["upstream_model"] == "up/m0" and first["tokens_out"] == 5       # the second lookup, in kiko.db
    assert rows_[10]["upstream_model"] is None                                   # no billing row for it: still listed
    page2, _ = web_billing.stored_exchanges(db, 30, 30)
    assert {x["id"] for x in rows_}.isdisjoint({x["id"] for x in page2})
    detail = web_billing.stored_exchange(db, "new0003")
    assert detail["upstream_model"] == "up/m3" and detail["created_at"][:4].isdigit()
    assert web_billing.stored_exchange(db, "nope") is None


def test_the_web_text_log_is_empty_not_an_error_without_logs_db(tmp_path):
    db = Database(tmp_path / "kiko.db")
    assert web_billing.stored_exchanges(db, 30, 0) == ([], 0) and web_billing.stored_exchange(db, "x") is None


def test_the_spy_follows_the_current_segment_of_the_text_log(tmp_path, kiko_logs):
    from spy.app import server_log
    logging.getLogger("kiko_lite.spy-test").info("hello spy")
    segment = server_log()
    assert segment == kiko_logs.handlers["app"][1].current_path() and "hello spy" in segment.read_text(encoding="utf-8")
