# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore review fixes of job 2: import matching and malformed input, exit codes, ini writer safety."""
import json
import logging
import os
import zipfile

import pytest

from kikolib.logstore import ExchangeError, LogReader, exchange, export_records, import_records, inifile
from kikolib.logstore import cli

if __package__:
    from .logstore_support import DAY, T0, clean_logging, fill_db, rows, write_ini  # noqa: F401
else:
    from logstore_support import DAY, T0, clean_logging, fill_db, rows, write_ini  # noqa: F401


def count(db):
    return rows(db, "SELECT COUNT(*) FROM log")[0][0]


GOOD = {"ts": "2027-01-15T08:00:00.000000Z", "logger": "a", "msg": "ok"}


# ---- import matching ---------------------------------------------------------------------------------------------

def test_two_records_0_9_ms_apart_and_one_live_row_still_adds_the_missing_one(tmp_path):
    first = {"logger": "a.b", "ts": T0 + 5.0, "msg": "same", "rid": "r"}
    src = tmp_path / "src.db"
    fill_db(src, [first, {**first, "ts": T0 + 5.0009}])
    export_records(src, tmp_path / "o.zip")
    dst = tmp_path / "dst.db"
    fill_db(dst, [first])                                   # retention had deleted the second one here
    res = import_records(tmp_path / "o.zip", dst)
    assert (res.added, res.skipped) == (1, 1) and count(dst) == 2
    again = import_records(tmp_path / "o.zip", dst)
    assert again.added == 0 and count(dst) == 2


# ---- malformed lines ---------------------------------------------------------------------------------------------

BAD_LINES = [
    {**GOOD, "rid": {"a": 1}}, {**GOOD, "body": 5}, {**GOOD, "uid": ["x"]}, {**GOOD, "kind": 7}, {**GOOD, "model": []},
    {**GOOD, "level": "Level abc"}, {**GOOD, "level": 99999}, {**GOOD, "level": True}, {**GOOD, "fields": "text"},
    {**GOOD, "ts": "9999-12-31T23:59:59Z"}, {**GOOD, "ts": 5}, {**GOOD, "logger": None}, {**GOOD, "msg": 3},
    {**GOOD, "uid": "u" * 500}, [1, 2], "just a string",
]


def test_malformed_lines_are_counted_and_the_good_lines_around_them_are_kept(tmp_path):
    lines = [json.dumps({**GOOD, "msg": "before"})] + [json.dumps(b) for b in BAD_LINES] + \
            [json.dumps({**GOOD, "msg": "after"}), "{ broken json", ""]
    src = tmp_path / "in.jsonl"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    dst = tmp_path / "dst.db"
    res = import_records(src, dst)
    assert res.added == 2 and res.bad_lines == len(BAD_LINES) + 1
    assert [r[0] for r in rows(dst, "SELECT msg FROM log ORDER BY seq")] == ["before", "after"]


# ---- limits: streaming, member size, line length, member count ---------------------------------------------------

def make_zip(tmp_path):
    src = tmp_path / "src.db"
    fill_db(src, [{"logger": "k", "ts": T0 + d * DAY + i, "msg": f"m{d}-{i}", "rid": f"{d}{i}"}
                  for d in range(3) for i in range(5)])
    out = tmp_path / "o.zip"
    export_records(src, out)
    return out


def test_an_oversize_line_is_skipped_as_bad_and_reading_goes_on(tmp_path, monkeypatch):
    monkeypatch.setattr(exchange, "MAX_LINE", 300)
    src = tmp_path / "in.jsonl"
    long_line = json.dumps({**GOOD, "msg": "x" * 5000})
    src.write_text("\n".join([json.dumps({**GOOD, "msg": "one"}), long_line, json.dumps({**GOOD, "msg": "two"})]) + "\n",
                   encoding="utf-8")
    res = import_records(src, tmp_path / "dst.db")
    assert (res.added, res.bad_lines) == (2, 1)


def test_a_member_declaring_too_much_is_refused_whole(tmp_path, monkeypatch):
    archive = make_zip(tmp_path)
    monkeypatch.setattr(exchange, "MAX_MEMBER_BYTES", 200)
    res = import_records(archive, tmp_path / "dst.db")
    assert len(res.refused) == 3 and res.added == 0
    with pytest.raises(ExchangeError, match="larger than the import limit"):
        exchange.verify_zip(archive)


def test_too_many_members_is_refused(tmp_path, monkeypatch):
    archive = make_zip(tmp_path)
    monkeypatch.setattr(exchange, "MAX_MEMBERS", 2)
    with pytest.raises(ExchangeError, match="malformed manifest"):
        import_records(archive, tmp_path / "dst.db")


def test_lines_are_read_in_bounded_pieces(monkeypatch):
    import io
    monkeypatch.setattr(exchange, "MAX_LINE", 50)

    class Stream:
        def __init__(self, data):
            self.buf, self.sizes = io.BytesIO(data), []

        def readline(self, n):
            self.sizes.append(n)
            return self.buf.readline(n)

    stream = Stream(b"short\n" + b"x" * 400 + b"\nlast\n" + b"tail without newline")
    assert list(exchange._lines_of(stream)) == [b"short\n", None, b"last\n", b"tail without newline"]
    assert max(stream.sizes) <= 51                                      # never asks for more than MAX_LINE + 1 bytes


# ---- exit codes --------------------------------------------------------------------------------------------------

@pytest.fixture
def ini(tmp_path):
    return write_ini(tmp_path / "logs.ini", "[backend.b]\ntype = sqlite\npath = logs.db\n"
                                            "[logger.root]\nlevel = INFO\nto = b\n")


def run(capsys, ini, *args):
    code = cli.main(["--app", "tapp", "--ini", str(ini), *args])
    out = capsys.readouterr()
    return code, out.out, out.err


def one_line_error(err):
    return err.startswith("error:") and len(err.strip().splitlines()) == 1 and "Traceback" not in err


def test_a_bad_value_exits_2_with_one_line(ini, capsys, tmp_path):
    fill_db(tmp_path / "logs.db", [{"ts": T0, "msg": "x"}])
    code, _, err = run(capsys, ini, "export", str(tmp_path / "o.zip"), "--since", "yesterday")
    assert code == 2 and one_line_error(err)
    code, _, err = run(capsys, ini, "where", "x", "--level", "LOUD")
    assert code == 2 and one_line_error(err)


def test_a_failed_operation_exits_1_with_one_line(ini, capsys, tmp_path):
    code, _, err = run(capsys, ini, "import", str(tmp_path / "nope.zip"), "--db", str(tmp_path / "new.db"))
    assert code == 1 and one_line_error(err) and not (tmp_path / "new.db").exists()
    not_json = tmp_path / "a.zip"
    shaped_wrong = tmp_path / "b.zip"
    not_a_zip = tmp_path / "c.zip"
    with zipfile.ZipFile(not_json, "w") as zf:
        zf.writestr("manifest.json", "not json")
    with zipfile.ZipFile(shaped_wrong, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": "logstore-1", "members": [1], "records": 0}))
    not_a_zip.write_bytes(b"this is not a zip file at all")
    for bad in (not_json, shaped_wrong, not_a_zip):
        code, _, err = run(capsys, ini, "import", str(bad), "--db", str(tmp_path / "x.db"))
        assert code == 1 and one_line_error(err), bad.name


# ---- the ini and the command line --------------------------------------------------------------------------------

def test_a_missing_ini_is_an_error_except_for_add_backend_which_creates_it(tmp_path, capsys):
    missing = tmp_path / "none.ini"
    for args in (("show",), ("check",), ("set", "app", "max_mb=5"), ("route", "x", "app")):
        code, _, err = run(capsys, missing, *args)
        assert code == 2 and "no such file" in err and not missing.exists(), args
    assert run(capsys, missing, "add-backend", "e", "type=stderr")[0] == 0 and missing.exists()


def test_values_and_names_that_could_forge_structure_are_refused(ini, capsys):
    before = ini.read_bytes()
    for args in (("set", "b", "retention_days=3\n[backend.evil]"), ("set", "b", "path=a[1].db"),
                 ("set", "b", "x y=1"), ("add-backend", "bad name", "type=null"),
                 ("route", "a]b", "b")):
        code, _, err = run(capsys, ini, *args)
        assert code == 2 and err.startswith("error:"), args
    assert ini.read_bytes() == before
    with pytest.raises(ValueError):
        inifile.set_key("[a]\n", "a", "k", "v\r\nw")
    with pytest.raises(ValueError):
        inifile.add_section("", "x]y", {})


def test_mixed_line_endings_become_the_dominant_one_and_a_bom_is_dropped(tmp_path):
    ini = tmp_path / "logs.ini"
    ini.write_bytes("﻿[backend.b]\r\ntype = null\r\n[logger.root]\nto = b\r\n".encode("utf-8"))
    inifile.edit_file(ini, lambda t: inifile.set_key(t, "logger.root", "level", "INFO"))
    data = ini.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf") and data.count(b"\r\n") == data.count(b"\n") == 5


def test_the_new_text_is_fsynced_before_the_replace(tmp_path, monkeypatch):
    ini = tmp_path / "logs.ini"
    ini.write_text("[backend.b]\ntype = null\n", encoding="utf-8")
    calls = []
    real_replace, real_fsync = os.replace, os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: calls.append("fsync") or real_fsync(fd))
    monkeypatch.setattr(os, "replace", lambda a, b: calls.append("replace") or real_replace(a, b))
    inifile.edit_file(ini, lambda t: inifile.set_key(t, "backend.b", "level", "INFO"))
    assert calls[-2:] == ["fsync", "replace"]      # the .bak copy (private, atomic) comes first, with its own fsync + replace


def test_a_symlinked_ini_is_followed_and_the_link_stays(tmp_path):
    real = tmp_path / "real" / "logs.ini"
    real.parent.mkdir()
    real.write_text("[backend.b]\ntype = null\n", encoding="utf-8")
    link = tmp_path / "logs.ini"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    inifile.edit_file(link, lambda t: inifile.set_key(t, "backend.b", "level", "INFO"))
    assert link.is_symlink() and "level = INFO" in real.read_text(encoding="utf-8")
    assert (real.parent / "logs.ini.bak").exists() and not (tmp_path / "logs.ini.bak").exists()


# ---- export is a snapshot, reader, emit --------------------------------------------------------------------------

def test_rows_a_writer_adds_during_the_export_are_not_part_of_it(tmp_path, monkeypatch):
    src = tmp_path / "src.db"
    fill_db(src, [{"ts": T0 + i, "msg": f"m{i}", "rid": str(i)} for i in range(6)])
    monkeypatch.setattr(exchange, "BATCH", 2)
    real = LogReader.iter_rows

    def wrapped(self, where, args, batch=1000):
        it = real(self, where, args, batch)
        first = next(it)
        fill_db(src, [{"ts": T0 + 2.5, "msg": "late", "rid": "late"}])      # lands in the middle of the ts range
        yield first
        yield from it

    monkeypatch.setattr(LogReader, "iter_rows", wrapped)
    res = export_records(src, tmp_path / "o.jsonl")
    assert res.records == 6
    assert "late" not in (tmp_path / "o.jsonl").read_text(encoding="utf-8")
    assert count(src) == 7


def test_reader_does_not_create_a_database_that_vanished(tmp_path):
    with pytest.raises(FileNotFoundError):
        LogReader(tmp_path / "gone.db").count()
    assert not (tmp_path / "gone.db").exists()


def test_emit_says_where_the_record_went_and_reports_a_backend_that_could_not_write(ini, capsys, tmp_path):
    code, out, _ = run(capsys, ini, "emit", "any.logger", "info", "hello")
    assert code == 0 and out.strip() == "reached: b"
    blocker = tmp_path / "blocker"
    blocker.write_text("a file", encoding="utf-8")
    broken = write_ini(tmp_path / "broken.ini", "[backend.f]\ntype = file\npath = blocker/x/a.log\n"
                                                "[logger.root]\nlevel = INFO\nto = f\n")
    code, out, err = run(capsys, broken, "emit", "any", "info", "lost")
    assert code == 1 and "reached: f" in out and "could not write" in err
    assert run(capsys, ini, "emit", "any", "debug", "quiet")[1].strip() == "reached: no backend"
