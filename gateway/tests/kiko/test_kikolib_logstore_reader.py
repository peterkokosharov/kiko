# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore LogReader: filters, order, bodies, tail, and a cleanly closed WAL database."""
import logging
import sqlite3

import pytest

from kikolib.logstore import LogReader

if __package__:
    from .logstore_support import T0, clean_logging, fill_db  # noqa: F401
else:
    from logstore_support import T0, clean_logging, fill_db  # noqa: F401

RECORDS = [
    {"logger": "kiko.web", "level": logging.INFO, "msg": "page 100% loaded", "ts": T0 + 1, "rid": "r1", "model": "m1"},
    {"logger": "kiko.bodies", "level": logging.INFO, "msg": "exchange a", "ts": T0 + 2, "rid": "r2", "model": "m2",
     "body": "BODY-2", "fields": {"tokens": 3}},
    {"logger": "kikox", "level": logging.ERROR, "msg": "not under kiko", "ts": T0 + 3, "rid": "r3"},
    {"logger": "kiko", "level": logging.WARNING, "msg": "top level", "ts": T0 + 4, "rid": "r4", "model": "m1"},
    {"logger": "kiko.web.ui", "level": logging.DEBUG, "msg": "deep_name", "ts": T0 + 5, "rid": "r5"},
]


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "logs.db"
    fill_db(path, RECORDS)
    return path


def test_query_is_newest_first_and_filters_combine(db):
    with LogReader(db) as r:
        assert [x["rid"] for x in r.query()] == ["r5", "r4", "r3", "r2", "r1"]
        assert [x["rid"] for x in r.query(logger="kiko")] == ["r5", "r4", "r2", "r1"]          # prefix, not "kikox"
        assert [x["rid"] for x in r.query(logger="kiko.web")] == ["r5", "r1"]
        assert [x["rid"] for x in r.query(level_min=logging.WARNING)] == ["r4", "r3"]
        assert [x["rid"] for x in r.query(model="m1")] == ["r4", "r1"]
        assert [x["rid"] for x in r.query(since=T0 + 2, until=T0 + 4)] == ["r3", "r2"]        # until is exclusive
        assert [x["rid"] for x in r.query(text="100%")] == ["r1"]                              # % is literal
        assert [x["rid"] for x in r.query(text="deep_name")] == ["r5"]
        assert [x["rid"] for x in r.query(rid="r2")] == ["r2"]
        assert [x["rid"] for x in r.query(limit=2, offset=1)] == ["r4", "r3"]
        first = r.query(rid="r2")[0]
        assert first["fields"] == {"tokens": 3} and first["level_name"] == "INFO" and "body" not in first


def test_count_matches_query_and_limit_is_capped(db):
    with LogReader(db) as r:
        assert r.count() == 5 and r.count(logger="kiko") == 4 and r.count(level_min=logging.ERROR) == 1
        assert len(r.query(limit=10_000)) == 5
        assert r.query(limit=0)[0]["rid"] == "r5"                   # a limit below 1 is raised to 1


def test_get_returns_the_body_by_seq_or_rid(db):
    with LogReader(db) as r:
        by_rid = r.get("r2")
        assert by_rid["body"] == "BODY-2" and r.get(by_rid["seq"])["rid"] == "r2"
        assert r.get("r1")["body"] is None and r.get("nope") is None and r.get(9999) is None


def test_tail_is_oldest_first_and_resumes_after_a_seq(db):
    with LogReader(db) as r:
        first = r.tail(0, 2)
        assert [x["rid"] for x in first] == ["r1", "r2"]
        assert [x["rid"] for x in r.tail(first[-1]["seq"], 10)] == ["r3", "r4", "r5"]
        assert r.tail(10_000) == []


def test_a_cleanly_closed_wal_database_can_be_read(db):
    assert not db.with_name("logs.db-wal").exists() and not db.with_name("logs.db-shm").exists()
    with LogReader(db) as r:
        assert r.count() == 5
        assert r.stats()["records"] == 5 and r.stats()["oldest"] == T0 + 1


def test_the_reader_never_writes(db):
    with LogReader(db) as r:
        r.count()
        with pytest.raises(sqlite3.OperationalError):
            r.conn.execute("DELETE FROM log")
    with LogReader(db) as r:
        assert r.count() == 5


def test_a_missing_database_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        LogReader(tmp_path / "none.db").count()
