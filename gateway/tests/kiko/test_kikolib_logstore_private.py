# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore privacy: file modes (POSIX), secret masking shapes, total size cap of an import."""
import logging
import os
import stat
import sys
import zipfile

import pytest

from kikolib.logstore import ExchangeError, Limits, RecordOptions, SqliteBackend, exchange, export_records, import_records
from kikolib.logstore.entry import redact
from kikolib.logstore.inifile import write_checked

if __package__:
    from .logstore_support import T0, fill_db, make_record
else:
    from logstore_support import T0, fill_db, make_record

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="file modes do not apply on Windows")


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


@posix_only
def test_new_db_and_wal_files_and_folder_are_private(tmp_path):
    old = os.umask(0o022)
    try:
        db = tmp_path / "newlogs" / "logs.db"
        b = SqliteBackend("p", db, Limits(7, 64), RecordOptions())
        b.handle(make_record(msg="x"))
        assert mode(db.parent) == 0o700 and mode(db) == 0o600
        for suffix in ("-wal", "-shm"):
            if (db.parent / ("logs.db" + suffix)).exists():
                assert mode(db.parent / ("logs.db" + suffix)) == 0o600
        b.close()
    finally:
        os.umask(old)


@posix_only
def test_file_backend_folder_is_private(tmp_path):
    from kikolib.logstore import FileBackend
    old = os.umask(0o022)
    try:
        b = FileBackend("f", tmp_path / "flogs" / "a.log", Limits(), RecordOptions())
        b.handle(make_record(msg="x"))
        assert mode(tmp_path / "flogs") == 0o700
        b.close()
    finally:
        os.umask(old)


@posix_only
def test_export_and_ini_backup_are_private(tmp_path):
    old = os.umask(0o022)
    try:
        db = tmp_path / "logs.db"
        fill_db(db, [{"logger": "a.b", "ts": T0, "msg": "m"}])
        for name in ("o.zip", "o.jsonl"):
            export_records(db, tmp_path / name)
            assert mode(tmp_path / name) == 0o600
        ini = tmp_path / "logs.ini"
        ini.write_text("[logs]\n", encoding="utf-8")
        os.chmod(ini, 0o640)
        write_checked(ini, "[logs]\n# c\n")
        assert mode(tmp_path / "logs.ini.bak") == 0o600 and mode(ini) == 0o640
    finally:
        os.umask(old)


def test_more_secret_shapes_are_masked():
    assert "nvapi-abcdefghijklmnopqrstuvwx" not in redact("key nvapi-abcdefghijklmnopqrstuvwx end")
    assert "gsk_abcdefghijklmnopqrstuvwx" not in redact("key gsk_abcdefghijklmnopqrstuvwx end")
    assert "secretvalue123" not in redact("api-key: secretvalue123")
    assert "secretvalue123" not in redact("Api-Key=secretvalue123")


def test_total_declared_size_of_an_archive_is_capped(tmp_path, monkeypatch):
    db = tmp_path / "logs.db"
    fill_db(db, [{"logger": "a.b", "ts": T0 + d * 86400, "msg": "m"} for d in range(3)])
    z = tmp_path / "o.zip"
    export_records(db, z)
    monkeypatch.setattr(exchange, "MAX_TOTAL_BYTES", 100)
    with pytest.raises(ExchangeError):
        exchange.verify_zip(z)
    res = import_records(z, tmp_path / "other.db")
    assert res.refused
