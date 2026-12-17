# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore sqlite backend: storage, retention, the size bound, privacy, failure handling."""
import errno
import logging
import random
import sqlite3
import string

import pytest

from kikolib import logstore
from kikolib.logstore import Limits, RecordOptions, SqliteBackend
from kikolib.logstore.base import BACKOFF
from kikolib.logstore.entry import redact

if __package__:
    from .logstore_support import DAY, T0, Clock, clean_logging, disk_bytes, make_record, rows, write_ini  # noqa: F401
else:
    from logstore_support import DAY, T0, Clock, clean_logging, disk_bytes, make_record, rows, write_ini  # noqa: F401

FULL = RecordOptions(body="full")


def backend(tmp_path, days=7, mb=64, keep=False, options=FULL, **kw):
    return SqliteBackend("bodies", tmp_path / "logs" / "logs.db", Limits(days, mb, keep), options, **kw)


# ---- storage -------------------------------------------------------------------------------------------------

def test_roundtrip_head_body_and_pragmas(tmp_path):
    b = backend(tmp_path)
    b.handle(make_record("kiko.bodies", logging.INFO, "exchange %s" % "r1", rid="r1", model="m", kind="chat",
                         fields={"tokens": 5}, body="the whole body"))
    b.handle(make_record("kiko.web", logging.WARNING, "no body here", rid="r2"))
    b.close()
    db = tmp_path / "logs" / "logs.db"
    head = rows(db, "SELECT logger, level, kind, rid, model, msg, fields, body_bytes FROM log ORDER BY seq")
    assert head[0] == ("kiko.bodies", 20, "chat", "r1", "m", "exchange r1", '{"tokens":5}', len("the whole body"))
    assert head[1][0] == "kiko.web" and head[1][-1] == 0
    assert rows(db, "SELECT data FROM body") == [("the whole body",)]
    assert rows(db, "PRAGMA user_version") == [(1,)] and rows(db, "PRAGMA auto_vacuum") == [(2,)]
    uids = rows(db, "SELECT uid FROM log")
    assert uids == [(None,), (None,)]                     # live rows carry no uid (only imported rows do)


def test_wal_mode_is_on_and_a_second_open_keeps_the_data(tmp_path):
    b = backend(tmp_path)
    b.handle(make_record(msg="first"))
    assert b.usage()["records"] == 1
    b.close()
    again = backend(tmp_path)
    again.handle(make_record(msg="second"))
    assert again.usage()["records"] == 2
    assert rows(tmp_path / "logs" / "logs.db", "PRAGMA journal_mode") == [("wal",)]
    again.close()


def test_identical_live_records_are_both_stored(tmp_path):
    b = backend(tmp_path)
    rec = make_record(msg="dup", body="b", rid="x")
    b.handle(rec)
    b.handle(rec)
    assert b.usage()["records"] == 2 and rows(tmp_path / "logs" / "logs.db", "SELECT COUNT(*) FROM body") == [(2,)]


def test_body_none_stores_no_body_and_body_is_capped_with_a_marker(tmp_path):
    none = backend(tmp_path, options=RecordOptions(body="none"))
    none.handle(make_record(body="secret body"))
    none.close()
    assert rows(tmp_path / "logs" / "logs.db", "SELECT COUNT(*) FROM body") == [(0,)]
    cut = SqliteBackend("c", tmp_path / "c.db", Limits(), RecordOptions(body="full", body_max_kb=1))
    cut.handle(make_record(body="y" * 5000))
    cut.close()
    (data,) = rows(tmp_path / "c.db", "SELECT data FROM body")[0]
    assert data.startswith("y" * 1024) and data.endswith("[truncated 3976 bytes]") and len(data) < 1100


def test_secrets_are_masked_in_message_fields_and_body(tmp_path):
    secrets = ["sk-ant-api03-abcdefghijkl", "sk-abcdefghijklmnopqrstuvwx", "AIzaSyA1234567890abcdefghij",
               "ghp_abcdefghijklmnopqrstuvwxyz0123", "xoxb-123456789012-abc", "Bearer abc.def-ghi"]
    text = "got " + " and ".join(secrets) + " Authorization: topsecret x-api-key=hunter2hunter2"
    b = backend(tmp_path)
    b.handle(make_record(msg=text, fields={"h": "Authorization: tok123"}, body=text))
    b.close()
    db = tmp_path / "logs" / "logs.db"
    stored = " ".join(str(c) for row in rows(db, "SELECT msg, fields FROM log") + rows(db, "SELECT data FROM body")
                      for c in row)
    for secret in ("abcdefghijkl", "abcdefghijklmnopqrstuvwx", "1234567890abcdefghij", "0123", "123456789012",
                   "abc.def-ghi", "topsecret", "hunter2", "tok123"):
        assert secret not in stored, secret
    assert "Authorization: ***" in stored
    assert redact("harmless prose, sk-short") == "harmless prose, sk-short"


def test_authorization_header_values_are_masked_with_their_scheme(tmp_path):
    cases = ["Authorization: Bearer tok_secret_123", '{"authorization": "Bearer tok_secret_123"}',
             "authorization=Basic dXNlcjpwYXNz", "Authorization: Token tok_secret_123", "x-api-key: tok_secret_123"]
    for text in cases:
        out = redact(text)
        assert "tok_secret_123" not in out and "dXNlcjpwYXNz" not in out, out
    assert redact('{"authorization": "Bearer tok_secret_123"}') == '{"authorization": "***"}'


def test_a_key_at_the_cap_edge_is_masked_before_the_cut(tmp_path):
    opts = RecordOptions(body="full", body_max_kb=1)
    b = SqliteBackend("c", tmp_path / "c.db", Limits(), opts)
    key = "sk-ant-api03-ABCDEFGHIJKLMNOP"
    b.handle(make_record(msg="m", body="y" * (1024 - 8) + key))        # the key starts 8 bytes before the cut
    b.close()
    (data,) = rows(tmp_path / "c.db", "SELECT data FROM body")[0]
    assert "sk-ant-api" not in data and "ABCDEF" not in data
    big = SqliteBackend("d", tmp_path / "d.db", Limits(), RecordOptions())
    big.handle(make_record(msg="z" * (8 * 1024 - 8) + key))
    big.close()
    assert "sk-ant-api" not in rows(tmp_path / "d.db", "SELECT msg FROM log")[0][0]


def test_redact_can_be_switched_off(tmp_path):
    b = backend(tmp_path, options=RecordOptions(body="none", redact=False))
    b.handle(make_record(msg="key sk-abcdefghijklmnopqrstuvwx"))
    assert "sk-abcdefghijklmnopqrstuvwx" in rows(tmp_path / "logs" / "logs.db", "SELECT msg FROM log")[0][0]


def test_huge_message_and_fields_are_capped(tmp_path):
    b = backend(tmp_path)
    b.handle(make_record(msg="m" * 50_000, fields={"big": "f" * 20_000}))
    (msg, fields) = rows(tmp_path / "logs" / "logs.db", "SELECT msg, fields FROM log")[0]
    assert len(msg) < 8300 and "[truncated" in msg and fields.startswith('{"truncated_bytes"')


# ---- retention (T2) ------------------------------------------------------------------------------------------

def test_three_days_of_records_with_one_day_retention_leave_only_the_last_day(tmp_path):
    clock = Clock()
    b = backend(tmp_path, days=1, clock=clock)
    for day in range(3):
        for i in range(250):                      # more than one delete batch of 200
            ts = T0 + day * DAY + i
            b.handle(make_record(msg=f"d{day}-{i}", created=ts, body="b", rid=f"{day}-{i}"))
    clock.t = T0 + 2 * DAY + 600
    assert b.enforce() == 500
    remaining = rows(tmp_path / "logs" / "logs.db", "SELECT msg FROM log")
    assert len(remaining) == 250 and all(m[0].startswith("d2-") for m in remaining)
    assert rows(tmp_path / "logs" / "logs.db", "SELECT COUNT(*) FROM body") == [(250,)]
    b.close()


def test_keep_yes_never_deletes_and_warns_past_the_cap(tmp_path, caplog):
    clock = Clock()
    b = backend(tmp_path, days=1, mb=1, keep=True, clock=clock)
    for i in range(300):
        b.handle(make_record(msg="k" * 6000, created=T0 - 400 * DAY + i, body="b" * 3000, rid=str(i)))
    clock.t = T0
    with caplog.at_level(logging.WARNING):
        assert b.enforce() == 0
    assert b.usage()["records"] == 300 and "keep = yes" in caplog.text
    b.close()


def test_enforce_on_configure_trims_a_store_that_was_offline(tmp_path):
    clock = Clock()
    ini = write_ini(tmp_path / "logs.ini", "[backend.b]\ntype = sqlite\npath = logs.db\nretention_days = 1\n"
                                           "[logger.root]\nlevel = INFO\nto = b\n")
    old = SqliteBackend("b", tmp_path / "logs.db", Limits(1, 64), FULL, clock=clock)
    old.handle(make_record(msg="ancient", created=T0 - 30 * DAY))
    old.close()
    clock.t = T0
    store = logstore.configure("tapp", ini, env={}, exe_dir=None, clock=clock)
    assert store.handlers["b"][1].usage()["records"] == 0


def test_on_expire_hook_sees_the_rows_and_can_veto(tmp_path):
    clock = Clock()
    seen = []
    verdict = {"ok": False}

    def hook(kind, ref):
        seen.append((kind, len(ref)))
        return verdict["ok"]

    b = backend(tmp_path, days=1, clock=clock, on_expire=hook)
    for i in range(5):
        b.handle(make_record(msg=str(i), created=T0 - 5 * DAY + i))
    clock.t = T0
    assert b.enforce() == 0 and b.usage()["records"] == 5 and seen == [("rows", 5)]
    verdict["ok"] = True
    assert b.enforce() == 5 and b.usage()["records"] == 0


def test_pruner_hook_runs_enforce_on_every_backend(tmp_path):
    clock = Clock()
    ini = write_ini(tmp_path / "logs.ini", "[backend.b]\ntype = sqlite\npath = logs.db\nretention_days = 1\n"
                                           "[logger.root]\nlevel = INFO\nto = b\n")
    store = logstore.configure("tapp", ini, env={}, exe_dir=None, clock=clock, poll_seconds=3600)
    clock.t = T0
    handler = store.handlers["b"][1]
    for i in range(10):
        handler.handle(make_record(msg=str(i), created=T0 - 3 * DAY))
    assert logstore.pruner(3600).run_once() == 10
    left = rows(tmp_path / "logs.db", "SELECT msg FROM log")      # only the pruner's own log line is left
    assert [m[0] for m in left if not m[0].startswith("log retention")] == []


# ---- the size bound (T1) -------------------------------------------------------------------------------------

def test_soak_disk_stays_within_the_cap_after_every_record(tmp_path):
    rnd = random.Random(7)
    letters = string.ascii_letters + string.digits
    cap_mb = 1
    b = backend(tmp_path, days=3650, mb=cap_mb)
    db = tmp_path / "logs" / "logs.db"
    one_record = 8 * 1024 + 4 * 1024 + 6 * 1024 + 4096          # message + fields + body + page slack
    worst_db = worst_wal = total = 0
    for i in range(2500):
        size = rnd.randint(100, 5000)
        text = "".join(rnd.choices(letters, k=size))
        b.handle(make_record(msg=text[:2000], fields={"i": i}, body=text, rid=str(i)))
        total += size * 2
        file_bytes, wal_bytes = disk_bytes(db)
        worst_db, worst_wal = max(worst_db, file_bytes), max(worst_wal, wal_bytes)
        assert file_bytes <= cap_mb * 1024 * 1024 + one_record, (i, file_bytes)
        assert wal_bytes <= 16 * 1024 * 1024
    assert total > 5 * cap_mb * 1024 * 1024            # five times the cap was written ...
    assert b.dropped == 0 and 0 < b.usage()["records"] < 2500    # ... and the oldest records are gone
    b.close()


def test_incremental_vacuum_gives_pages_back(tmp_path):
    b = backend(tmp_path, days=1, clock=(clock := Clock()))
    for i in range(400):
        b.handle(make_record(msg="x" * 3000, created=T0 - 9 * DAY + i, body="y" * 3000, rid=str(i)))
    big = disk_bytes(tmp_path / "logs" / "logs.db")[0]
    clock.t = T0
    b.enforce()
    assert disk_bytes(tmp_path / "logs" / "logs.db")[0] < big / 4


# ---- failures: never raise (T8) ------------------------------------------------------------------------------

def test_a_file_in_the_way_of_the_folder_never_raises_and_warnings_reach_the_fallback(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file", encoding="utf-8")
    fallback = logstore.MemoryBackend(RecordOptions())
    b = SqliteBackend("bodies", blocker / "sub" / "logs.db", Limits(), FULL, fallback=fallback)
    b.handle(make_record(level=logging.INFO, msg="info is only counted"))
    b.handle(make_record(level=logging.ERROR, msg="errors reach the fallback"))
    assert b.dropped == 2 and fallback.messages() == ["errors reach the fallback"]
    assert b.usage()["available"] is False
    b.close()


def test_disk_full_drops_counts_trims_and_backs_off(tmp_path, monkeypatch):
    b = backend(tmp_path, mb=8)
    now = {"t": 1000.0}
    b.mono = lambda: now["t"]
    attempts, trims = [], []
    monkeypatch.setattr(b, "_write", lambda e: attempts.append(1) or (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
    monkeypatch.setattr(b, "_enforce", lambda fraction: trims.append(fraction) or 0)
    b.handle(make_record(msg="one"))                      # never raises
    assert (b.dropped, len(attempts), trims) == (1, 1, [0.5])
    b.handle(make_record(msg="two"))                      # inside the back-off: not even tried
    assert (b.dropped, len(attempts)) == (2, 1)
    now["t"] += BACKOFF + 1
    b.handle(make_record(msg="three"))
    assert len(attempts) == 2


def test_sqlite_disk_is_full_error_counts_as_disk_full(tmp_path, monkeypatch):
    b = backend(tmp_path)
    monkeypatch.setattr(b, "_write", lambda e: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
    b.handle(make_record())
    assert b.dropped == 1 and b._blocked_until > b.mono()


def test_other_write_errors_drop_without_back_off(tmp_path, monkeypatch):
    b = backend(tmp_path)
    calls = []
    monkeypatch.setattr(b, "_write", lambda e: calls.append(1) or (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    b.handle(make_record())
    b.handle(make_record())
    assert b.dropped == 2 and len(calls) == 2


def test_a_broken_format_string_never_raises(tmp_path):
    b = backend(tmp_path)
    rec = make_record(msg="%d needs a number", level=logging.ERROR)
    rec.args = ("text",)
    b.handle(rec)
    assert b.dropped == 1


def test_a_closed_backend_drops_instead_of_raising(tmp_path):
    b = backend(tmp_path)
    b.handle(make_record(msg="before"))
    b.close()
    b.handle(make_record(msg="after"))
    assert b.dropped == 1


def test_through_the_logger_a_broken_destination_never_reaches_the_program(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    ini = write_ini(tmp_path / "logs.ini", "[backend.b]\ntype = sqlite\npath = blocker/x/logs.db\n"
                                           "[logger.root]\nlevel = DEBUG\nto = b\n")
    logstore.configure("tapp", ini, env={}, exe_dir=None)
    logging.getLogger("any").info("fine")
    logging.getLogger("any").exception("boom")
