# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore file backend and the thin backends: segments, formats, retention, locking, failures."""
import errno
import json
import logging
import os
import random
import re
import string
import sys

import pytest

from kikolib import logstore
from kikolib.logstore import FileBackend, Limits, MemoryBackend, RecordOptions
from kikolib.logstore.base import BACKOFF

if __package__:
    from .logstore_support import DAY, T0, Clock, clean_logging, make_record, write_ini  # noqa: F401
else:
    from logstore_support import DAY, T0, Clock, clean_logging, make_record, write_ini  # noqa: F401

TEXT = RecordOptions(body="none", fmt="text")
JSONL = RecordOptions(body="full", fmt="jsonl")
DAY0 = "20270115"      # the UTC date of T0


def backend(tmp_path, name="app", days=7, mb=64, seg=8, keep=False, options=TEXT, **kw):
    return FileBackend(name, tmp_path / "logs" / f"{name}.log", Limits(days, mb, keep, seg), options, **kw)


def names(tmp_path):
    return sorted(p.name for p in (tmp_path / "logs").iterdir() if p.suffix == ".log")


# ---- format ----------------------------------------------------------------------------------------------------

def test_segment_name_text_line_and_private_lock(tmp_path):
    b = backend(tmp_path, clock=Clock())
    b.handle(make_record("kiko.web", logging.WARNING, "hello %s" % "x", created=T0, rid="r1", model="m", body="big"))
    assert names(tmp_path) == [f"app-{DAY0}-001.log"] and (tmp_path / "logs" / "app.log.lock").exists()
    line = (tmp_path / "logs" / f"app-{DAY0}-001.log").read_text(encoding="utf-8")
    assert line == f"2027-01-15T08:00:00.000Z WARNING kiko.web hello x rid=r1 model=m\n"     # no body: body = none
    assert b.current_path() == tmp_path / "logs" / f"app-{DAY0}-001.log"
    b.close()


def test_text_prints_the_body_only_when_the_config_says_full(tmp_path):
    b = backend(tmp_path, options=RecordOptions(body="full", fmt="text"), clock=Clock())
    b.handle(make_record(msg="m", body="line1\nline2"))
    assert 'body="line1\\nline2"' in b.current_path().read_text(encoding="utf-8")
    b.close()


def test_jsonl_has_the_stable_collector_fields_in_order_and_one_line_per_record(tmp_path):
    b = backend(tmp_path, options=JSONL, clock=Clock())
    try:
        raise ValueError("bad\nthing")
    except ValueError:
        b.handle(logging.getLogger("t").makeRecord("kiko.x", logging.ERROR, __file__, 1, "failed", (),
                                                   sys.exc_info(), extra={"rid": "r9", "fields": {"n": 1}}))
    b.handle(make_record("kiko.y", logging.INFO, "plain", created=T0, body="the body"))
    lines = b.current_path().read_text(encoding="utf-8").split("\n")
    assert lines[-1] == "" and len(lines) == 3                       # traceback and newlines stayed inside one line
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert list(first)[:8] == ["ts", "level", "logger", "msg", "kind", "rid", "model", "fields"]
    assert first["level"] == "ERROR" and first["rid"] == "r9" and first["fields"] == {"n": 1}
    assert "ValueError: bad" in first["msg"] and first["kind"] is None and "body" not in first
    assert second["ts"] == "2027-01-15T08:00:00.000Z" and second["body"] == "the body" and second["fields"] is None
    b.close()


# ---- segments (T3) ---------------------------------------------------------------------------------------------

def test_size_overflow_and_day_change_start_new_segments_and_nothing_is_renamed(tmp_path):
    clock = Clock()
    b = backend(tmp_path, seg=1, mb=64, clock=clock)
    seen, text = set(), "z" * 1000
    for i in range(3300):                                            # about 3.3 MB at 1 MB per segment
        b.handle(make_record(msg=text, created=T0))
        if i % 100 == 0:
            now = set(names(tmp_path))
            assert seen <= now                                       # a name that was there is still there
            seen = now
    assert names(tmp_path) == [f"app-{DAY0}-00{n}.log" for n in (1, 2, 3, 4)]
    sizes = [(tmp_path / "logs" / n).stat().st_size for n in names(tmp_path)]
    assert all(s <= 1024 * 1024 for s in sizes) and sizes[0] > 1000 * 1024
    clock.t += DAY
    b.handle(make_record(msg="next day", created=clock.t))
    assert names(tmp_path)[-1] == "app-20270116-001.log" and b.current_path().name == "app-20270116-001.log"
    b.close()


def test_restart_continues_the_segment_of_the_day_and_starts_a_new_line_after_a_torn_one(tmp_path):
    clock = Clock()
    b = backend(tmp_path, clock=clock)
    b.handle(make_record(msg="complete"))
    path = b.current_path()
    b.close()
    with open(path, "ab") as f:
        f.write(b"torn line without newline")                       # what a crash can leave
    again = backend(tmp_path, clock=clock)
    again.handle(make_record(msg="after the crash"))
    again.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert names(tmp_path) == [f"app-{DAY0}-001.log"] and len(lines) == 3
    assert lines[1] == "torn line without newline" and lines[2].endswith("after the crash")


def test_same_stem_with_another_suffix_is_another_writer(tmp_path):
    log_b = backend(tmp_path, clock=Clock())
    jsonl = FileBackend("audit", tmp_path / "logs" / "app.jsonl", Limits(), JSONL, clock=Clock())
    log_b.handle(make_record(msg="to log"))
    jsonl.handle(make_record(msg="to jsonl"))
    assert log_b.dropped == 0 and jsonl.dropped == 0
    assert (tmp_path / "logs" / f"app-{DAY0}-001.jsonl").exists()
    log_b.close()
    jsonl.close()


# ---- retention -------------------------------------------------------------------------------------------------

def test_old_segments_go_by_age_the_active_one_never(tmp_path):
    clock = Clock()
    b = backend(tmp_path, days=1, clock=clock)
    for day in range(3):
        clock.t = T0 + day * DAY
        b.handle(make_record(msg=f"day{day}", created=clock.t))
    assert len(names(tmp_path)) == 3
    clock.t = T0 + 2 * DAY + 3600
    assert b.enforce() == 1                                          # day 0 is over a day old; day 1 ended 8 h ago
    assert names(tmp_path) == ["app-20270116-001.log", "app-20270117-001.log"]
    clock.t = T0 + 400 * DAY
    assert b.enforce() == 1                                          # the idle active segment (day 2) stays
    assert names(tmp_path) == ["app-20270117-001.log"]
    b.close()


def test_keep_yes_never_deletes_and_warns(tmp_path, caplog):
    clock = Clock()
    big = RecordOptions(body="full", body_max_kb=1024)
    b = backend(tmp_path, days=1, mb=1, seg=1, keep=True, options=big, clock=clock)
    with caplog.at_level(logging.WARNING):
        for day in range(3):
            clock.t = T0 + day * DAY
            b.handle(make_record(msg="x", body="x" * 600_000, created=clock.t))
        clock.t = T0 + 100 * DAY
        assert b.enforce() == 0
    assert len(names(tmp_path)) == 3 and "keep = yes" in caplog.text
    b.close()


def test_soak_total_size_stays_within_the_cap_after_every_record(tmp_path):
    rnd = random.Random(3)
    cap = 1024 * 1024
    b = backend(tmp_path, mb=1, seg=8, clock=Clock())
    written = 0
    for i in range(3000):
        text = "".join(rnd.choices(string.ascii_letters, k=rnd.randint(100, 4000)))
        b.handle(make_record(msg=text, created=T0))
        written += len(text)
        total = sum(p.stat().st_size for p in (tmp_path / "logs").glob("app-*.log"))
        assert total <= cap + 4096 + 100, (i, total)                 # the cap plus one record
    assert written > 5 * cap and b.dropped == 0 and len(names(tmp_path)) > 1
    b.close()


def test_the_on_expire_hook_can_veto_a_segment(tmp_path):
    clock = Clock()
    b = backend(tmp_path, days=1, clock=clock, on_expire=lambda kind, ref: kind == "segment" and False)
    b.handle(make_record(msg="old", created=T0))
    clock.t = T0 + DAY
    b.handle(make_record(msg="new", created=clock.t))
    clock.t = T0 + 5 * DAY
    assert b.enforce() == 0 and len(names(tmp_path)) == 2
    b.close()


@pytest.mark.skipif(sys.platform != "win32", reason="POSIX can delete a file that is open elsewhere")
def test_a_segment_held_open_elsewhere_is_skipped_warned_once_and_deleted_later(tmp_path, caplog):
    clock = Clock()
    b = backend(tmp_path, days=1, clock=clock)
    for day in range(3):
        clock.t = T0 + day * DAY
        b.handle(make_record(msg=f"d{day}", created=clock.t))
    clock.t = T0 + 30 * DAY
    held = open(tmp_path / "logs" / "app-20270115-001.log", "rb")      # e.g. a spy tailing it
    try:
        with caplog.at_level(logging.WARNING):
            assert b.enforce() == 1 and b.enforce() == 0
        assert names(tmp_path) == ["app-20270115-001.log", "app-20270117-001.log"]
        assert caplog.text.count("cannot delete app-20270115-001.log") == 1
    finally:
        held.close()
    assert b.enforce() == 1 and names(tmp_path) == ["app-20270117-001.log"]
    b.close()


def test_enforce_of_an_idle_log_creates_no_segment_and_spares_the_newest(tmp_path):
    b = backend(tmp_path, days=1, clock=Clock())
    assert b.enforce() == 0 and names(tmp_path) == []                  # only the lock file exists
    b.close()
    logs = tmp_path / "logs"
    for day in ("20260101", "20260102", "20260103"):
        (logs / f"app-{day}-001.log").write_text("x\n", encoding="utf-8")
    fresh = backend(tmp_path, days=1, clock=Clock())                   # a new process: nothing written yet
    assert fresh.enforce() == 2 and names(tmp_path) == ["app-20260103-001.log"]   # old ones expire, the newest stays
    fresh.handle(make_record(msg="appended"))                          # a new day: the first record starts its segment
    assert names(tmp_path) == ["app-20260103-001.log", "app-20270115-001.log"]
    fresh.close()


# ---- one writer per name (T6) ----------------------------------------------------------------------------------

def test_a_second_writer_of_the_same_name_falls_back_without_corrupting_anything(tmp_path):
    first = backend(tmp_path, clock=Clock())
    fallback = MemoryBackend(RecordOptions())
    second = backend(tmp_path, clock=Clock(), fallback=fallback)
    first.handle(make_record(msg="from first"))
    second.handle(make_record(level=logging.ERROR, msg="from second"))
    first.handle(make_record(msg="again first"))
    assert fallback.messages() == ["from second"] and second.dropped == 1
    text = first.current_path().read_text(encoding="utf-8")
    assert "from second" not in text and text.count("\n") == 2
    first.close()
    second._next_open = 0.0                                          # as if the retry back-off had passed
    second.handle(make_record(msg="now I write"))
    assert "now I write" in second.current_path().read_text(encoding="utf-8")
    second.close()


# ---- failure: never raise --------------------------------------------------------------------------------------

def test_unwritable_directory_never_raises(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")
    fallback = MemoryBackend(RecordOptions())
    b = FileBackend("a", blocker / "sub" / "a.log", Limits(), TEXT, fallback=fallback)
    b.handle(make_record(level=logging.ERROR, msg="lost but safe"))
    assert b.dropped == 1 and fallback.messages() == ["lost but safe"] and b.usage()["available"] is False


def test_disk_full_drops_counts_and_backs_off(tmp_path, monkeypatch):
    b = backend(tmp_path, clock=Clock())
    b.handle(make_record(msg="fine"))
    now = {"t": 5000.0}
    b.mono = lambda: now["t"]

    def full(fd, data):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "write", full)
    b.handle(make_record(msg="no room"))
    b.handle(make_record(msg="still no room"))
    monkeypatch.undo()
    assert b.dropped == 2 and b._blocked_until == now["t"] + BACKOFF
    now["t"] += BACKOFF + 1
    b.handle(make_record(msg="room again"))
    assert "room again" in b.current_path().read_text(encoding="utf-8") and b.dropped == 2


def test_a_log_call_through_logging_never_raises_when_the_backend_is_closed(tmp_path):
    ini = write_ini(tmp_path / "logs.ini", "[backend.f]\ntype = file\npath = nodir/x.log\n"
                                           "[logger.root]\nlevel = INFO\nto = f\n")
    store = logstore.configure("tapp", ini, env={}, exe_dir=None)
    f = store.handlers["f"][1]
    logging.getLogger("a").info("one")
    f.close()
    logging.getLogger("a").info("two, after the backend was closed")
    assert f.dropped == 1


# ---- the thin backends -----------------------------------------------------------------------------------------

def test_stderr_and_stdout_null_and_memory(tmp_path, capsys):
    text = ("[backend.e]\ntype = stderr\n[backend.o]\ntype = stdout\nformat = jsonl\n[backend.n]\ntype = null\n"
            "[backend.m]\ntype = memory\ncapacity = 3\n[logger.a]\nto = e, o, n, m\npropagate = no\nlevel = INFO\n")
    store = logstore.configure("tapp", write_ini(tmp_path / "logs.ini", text), env={}, exe_dir=None)
    for i in range(5):
        logging.getLogger("a").info("n%d", i, extra={"rid": "r"})
    captured = capsys.readouterr()
    assert captured.err.count("INFO a n") == 5 and "rid=r" in captured.err
    assert json.loads(captured.out.splitlines()[0])["msg"] == "n0"
    assert store.handlers["m"][1].messages() == ["n2", "n3", "n4"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+Z INFO a n0 rid=r", captured.err.splitlines()[0])
