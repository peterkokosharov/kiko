# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore export / import (format logstore-1): archive layout, filters, idempotence, corrupt members."""
import json
import logging
import zipfile

import pytest

from kikolib.logstore import ExchangeError, LogReader, exchange, export_records, import_records

if __package__:
    from .logstore_support import DAY, T0, clean_logging, fill_db, rows  # noqa: F401
else:
    from logstore_support import DAY, T0, clean_logging, fill_db, rows  # noqa: F401

D0, D1, D2 = "20270115", "20270116", "20270117"


def specs():
    out = []
    for day in range(3):
        for i in range(4):
            out.append({"logger": "kiko.bodies" if i % 2 else "rex.audit", "ts": T0 + day * DAY + i * 10,
                        "msg": f"d{day}-{i}", "rid": f"r{day}{i}", "model": "m", "body": f"body-{day}-{i}",
                        "fields": {"n": i}, "level": logging.INFO})
    out.append({"logger": "kiko.web", "ts": T0 + 5, "msg": "same", "rid": "dup"})
    out.append({"logger": "kiko.web", "ts": T0 + 5, "msg": "same", "rid": "dup"})   # two identical live records
    return out


@pytest.fixture
def src(tmp_path):
    db = tmp_path / "src" / "logs.db"
    db.parent.mkdir()
    fill_db(db, specs())
    return db


def count(db):
    return rows(db, "SELECT COUNT(*) FROM log")[0][0]


def read_zip(path):
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        members = {n: [json.loads(x) for x in zf.read(n).decode("utf-8").splitlines()]
                   for n in zf.namelist() if n.startswith("records-")}
    return manifest, members


def test_export_zip_layout_manifest_and_record_fields(src, tmp_path):
    out = tmp_path / "x" / "out.zip"
    res = export_records(src, out)
    manifest, members = read_zip(out)
    assert res.records == 14 and manifest["format"] == "logstore-1" and manifest["records"] == 14
    assert sorted(members) == [f"records-{D0}.jsonl", f"records-{D1}.jsonl", f"records-{D2}.jsonl"]
    assert {m["name"]: m["records"] for m in manifest["members"]} == {f"records-{D0}.jsonl": 6, f"records-{D1}.jsonl": 4,
                                                                        f"records-{D2}.jsonl": 4}
    first = members[f"records-{D0}.jsonl"][0]
    assert list(first)[:8] == ["ts", "level", "logger", "kind", "rid", "model", "msg", "fields"]
    assert first["ts"].endswith("Z") and first["body"].startswith("body-0") and len(first["uid"]) == 64
    assert exchange.verify_zip(out)["records"] == 14
    assert [p.name for p in out.parent.iterdir()] == ["out.zip"]               # no temp file left


def test_the_n_th_identical_record_gets_its_own_uid(src, tmp_path):
    export_records(src, tmp_path / "o.zip")
    _, members = read_zip(tmp_path / "o.zip")
    dups = [r for r in members[f"records-{D0}.jsonl"] if r["rid"] == "dup"]
    assert len(dups) == 2 and dups[0]["uid"] != dups[1]["uid"]


def test_filters_logger_prefix_time_range_and_no_bodies(src, tmp_path):
    export_records(src, tmp_path / "a.zip", loggers=["kiko"])
    _, members = read_zip(tmp_path / "a.zip")
    got = [r for m in members.values() for r in m]
    assert {r["logger"] for r in got} == {"kiko.bodies", "kiko.web"} and len(got) == 6 + 2
    res = export_records(src, tmp_path / "b.zip", since=T0 + DAY, until=T0 + 2 * DAY)
    assert res.records == 4 and list(read_zip(tmp_path / "b.zip")[1]) == [f"records-{D1}.jsonl"]
    export_records(src, tmp_path / "c.zip", loggers=["rex"], with_bodies=False)
    assert all("body" not in r for m in read_zip(tmp_path / "c.zip")[1].values() for r in m)
    assert export_records(src, tmp_path / "e.zip", loggers=["nothing"]).records == 0


def test_roundtrip_into_an_empty_db_twice_adds_nothing_the_second_time(src, tmp_path):
    export_records(src, tmp_path / "o.zip")
    dst = tmp_path / "dst.db"
    first = import_records(tmp_path / "o.zip", dst)
    assert (first.read, first.added, first.skipped) == (14, 14, 0) and count(dst) == 14
    second = import_records(tmp_path / "o.zip", dst)
    assert (second.added, second.skipped) == (0, 14) and count(dst) == 14
    assert rows(dst, "SELECT COUNT(*) FROM body") == [(12,)]
    assert rows(dst, "SELECT COUNT(*) FROM log WHERE rid = 'dup'") == [(2,)]       # real repeats survive
    with LogReader(dst) as r:
        assert r.get("r10")["body"] == "body-1-0" and r.get("r10")["fields"] == {"n": 0}
        assert r.count(logger="rex") == 6 and r.get("r10")["level"] == logging.INFO


def test_importing_an_export_into_its_own_source_adds_nothing(src, tmp_path):
    export_records(src, tmp_path / "o.zip")
    again = import_records(tmp_path / "o.zip", src)               # live rows carry no uid: matched by content
    assert again.added == 0 and again.skipped == 14 and count(src) == 14
    export_records(src, tmp_path / "nb.zip", with_bodies=False)   # the uid does not depend on --no-bodies
    assert import_records(tmp_path / "nb.zip", src).added == 0


def test_overlapping_exports_merge_without_duplicates(src, tmp_path):
    export_records(src, tmp_path / "a.zip", since=T0, until=T0 + 2 * DAY)
    export_records(src, tmp_path / "b.zip", since=T0 + DAY)
    dst = tmp_path / "dst.db"
    import_records(tmp_path / "a.zip", dst)
    import_records(tmp_path / "b.zip", dst)
    assert count(dst) == 14


def test_a_member_with_a_bad_checksum_is_refused_whole_and_the_rest_is_imported(src, tmp_path):
    good, bad = tmp_path / "o.zip", tmp_path / "bad.zip"
    export_records(src, good)
    with zipfile.ZipFile(good) as zin, zipfile.ZipFile(bad, "w") as zout:
        for name in zin.namelist():
            data = zin.read(name)
            if name == f"records-{D1}.jsonl":
                data = data.replace(b"body-1-0", b"BODY-1-0")           # same size, other content
            zout.writestr(name, data)
    with pytest.raises(ExchangeError, match="checksum"):
        exchange.verify_zip(bad)
    dst = tmp_path / "dst.db"
    res = import_records(bad, dst)
    assert res.refused == [f"records-{D1}.jsonl"] and res.added == 10 and count(dst) == 10


def test_unknown_format_and_missing_manifest_are_refused(tmp_path):
    odd = tmp_path / "odd.zip"
    with zipfile.ZipFile(odd, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": "other-9", "members": [], "records": 0}))
    with pytest.raises(ExchangeError, match="unknown format"):
        import_records(odd, tmp_path / "d.db")
    nomanifest = tmp_path / "nm.zip"
    with zipfile.ZipFile(nomanifest, "w") as zf:
        zf.writestr("records-20270115.jsonl", "{}\n")
    with pytest.raises(ExchangeError, match="no manifest"):
        import_records(nomanifest, tmp_path / "d2.db")
    assert count(tmp_path / "d.db") == 0


def test_plain_jsonl_roundtrip_skips_unreadable_lines(src, tmp_path):
    export_records(src, tmp_path / "o.jsonl", loggers=["kiko.bodies"])
    with open(tmp_path / "o.jsonl", "ab") as f:
        f.write(b"this is not json\n{\"ts\": 1}\n")
    dst = tmp_path / "dst.db"
    res = import_records(tmp_path / "o.jsonl", dst)
    assert (res.added, res.bad_lines) == (6, 2) and count(dst) == 6
    assert import_records(tmp_path / "o.jsonl", dst).added == 0


def test_a_failed_verification_leaves_no_archive_behind(src, tmp_path, monkeypatch):
    def fail(path):
        raise ExchangeError("simulated")

    monkeypatch.setattr(exchange, "verify_zip", fail)
    out = tmp_path / "out" / "o.zip"
    with pytest.raises(ExchangeError):
        export_records(src, out)
    assert list(out.parent.iterdir()) == []


def test_export_is_safe_while_a_writer_is_busy(src, tmp_path):
    from kikolib.logstore import Limits, RecordOptions, SqliteBackend
    writer = SqliteBackend("w", src, Limits(3650, 10240, keep=True), RecordOptions())
    writer.handle(logging.getLogger("t").makeRecord("t", logging.INFO, __file__, 1, "live", (), None))
    res = export_records(src, tmp_path / "o.zip")           # reads while the writer holds the WAL open
    writer.close()
    assert res.records == 15
