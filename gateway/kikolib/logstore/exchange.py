# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The record exchange format ``logstore-1`` and export / import of a ``sqlite`` backend.

An archive is a zip: ``manifest.json`` (format, source, filters, record count, SHA-256 of each member) and one
``records-YYYYMMDD.jsonl`` per UTC day. A line is one record: ts (ISO UTC), level, logger, kind, rid, model, msg,
fields, body (absent when not exported) and ``uid``. A plain ``.jsonl`` file is accepted as input too.

Identity (idempotent import). ``uid`` is the SHA-256 of ``ts|logger|rid|msg|body`` taken from the stored row at
export time (so it does not depend on ``--no-bodies``); the n-th identical record of one export gets
``sha256(uid + "#n")`` so genuinely repeated records survive. Live rows carry no uid (NULL): on import a record is
skipped when its uid exists, or when the database holds enough NULL-uid rows with the same ts (+-1 ms), logger, rid
and message. So re-importing an export into the database it came from, or importing the same file twice, adds nothing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zlib import error as zlib_error

from .base import BoundedHandler
from .entry import iso_utc
from .model import Limits, RecordOptions
from .reader import LogReader
from .sqlite import SqliteBackend

FORMAT = "logstore-1"
MEMBER = "records-{day}.jsonl"
BATCH = 500


class ExchangeError(RuntimeError):
    """An export that failed verification, or an unusable import source."""


def uid_of(ts: float, logger: str, rid: str | None, msg: str, body: str | None) -> str:
    text = f"{ts!r}|{logger}|{rid or ''}|{msg}|{body or ''}"
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def parse_time(text: str | float | None) -> float | None:
    """A float (epoch seconds), or an ISO date / date-time (no zone = UTC)."""
    if text is None or text == "":
        return None
    try:
        return float(text)
    except ValueError:
        pass
    stamp = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()


def _ts_from_iso(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def _level_no(name: Any) -> int:
    if isinstance(name, int):
        return name
    value = logging.getLevelNamesMapping().get(str(name).upper())
    if value is None and str(name).startswith("Level "):
        return int(str(name)[6:])
    return value if isinstance(value, int) else logging.INFO


# ---- export ---------------------------------------------------------------------------------------------------

@dataclass
class ExportResult:
    records: int = 0
    members: dict[str, dict[str, Any]] = field(default_factory=dict)
    path: Path | None = None


def _clauses(loggers: Iterable[str], since: float | None, until: float | None) -> tuple[str, list[Any]]:
    clauses, args = [], []
    names = [n for n in loggers if n]
    if names:
        parts = []
        for name in names:
            parts.append("(l.logger = ? OR l.logger LIKE ? ESCAPE '\\')")
            args += [name, name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"]
        clauses.append("(" + " OR ".join(parts) + ")")
    if since is not None:
        clauses.append("l.ts >= ?")
        args.append(since)
    if until is not None:
        clauses.append("l.ts < ?")
        args.append(until)
    return " AND ".join(clauses), args


def _lines(reader: LogReader, where: str, args: list[Any], with_bodies: bool) -> Iterator[tuple[float, str]]:
    """(ts, json line) per record, in (ts, seq) order, with the uid of each (see the module note)."""
    seen: Counter[str] = Counter()
    for _seq, ts, logger, level, kind, rid, model, msg, fields, body in reader.iter_rows(where, args, BATCH):
        uid = uid_of(ts, logger, rid, msg, body)
        seen[uid] += 1
        if seen[uid] > 1:
            uid = hashlib.sha256(f"{uid}#{seen[uid] - 1}".encode()).hexdigest()
        record: dict[str, Any] = {"ts": iso_utc_us(ts), "level": logging.getLevelName(level), "logger": logger,
                                  "kind": kind, "rid": rid, "model": model, "msg": msg,
                                  "fields": json.loads(fields) if fields else None}
        if with_bodies and body is not None:
            record["body"] = body
        record["uid"] = uid
        yield ts, json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def iso_utc_us(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y%m%d")


def _write_zip(tmp: Path, lines: Iterator[tuple[float, str]]) -> ExportResult:
    result = ExportResult()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        current, out, digest, count = None, None, hashlib.sha256(), 0

        def finish() -> None:
            if out is not None:
                out.close()
                result.members[current] = {"records": count, "sha256": digest.hexdigest()}  # type: ignore[index]

        for ts, line in lines:
            name = MEMBER.format(day=_day(ts))
            if name != current:
                finish()
                current, digest, count = name, hashlib.sha256(), 0
                out = zf.open(current, "w")
            data = (line + "\n").encode("utf-8")
            out.write(data)  # type: ignore[union-attr]
            digest.update(data)
            count += 1
            result.records += 1
        finish()
    return result


def _manifest(result: ExportResult, source: str, loggers: list[str], since: float | None, until: float | None) -> bytes:
    body = {"format": FORMAT, "source": source, "loggers": loggers,
            "since": iso_utc_us(since) if since is not None else None,
            "until": iso_utc_us(until) if until is not None else None, "records": result.records,
            "created": iso_utc(datetime.now(timezone.utc).timestamp()),
            "members": [{"name": n, **m} for n, m in sorted(result.members.items())]}
    return json.dumps(body, indent=1).encode("utf-8")


def _digest_member(zf: zipfile.ZipFile, name: str) -> tuple[str, int]:
    """(SHA-256, number of newline-terminated records) of one member, read in chunks."""
    digest, lines = hashlib.sha256(), 0
    with zf.open(name) as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
            lines += chunk.count(b"\n")
    return digest.hexdigest(), lines


def verify_zip(path: Path) -> dict[str, Any]:
    """Check an archive: zip integrity, manifest format, every member's SHA-256 and record count and the total.
    Returns the manifest; raises ExchangeError naming the first problem."""
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad:
            raise ExchangeError(f"{path.name}: corrupt member {bad}")
        if "manifest.json" not in zf.namelist():
            raise ExchangeError(f"{path.name}: no manifest.json")
        manifest = json.loads(zf.read("manifest.json"))
        if manifest.get("format") != FORMAT:
            raise ExchangeError(f"{path.name}: unknown format {manifest.get('format')!r}")
        total = 0
        for member in manifest["members"]:
            digest, lines = _digest_member(zf, member["name"])
            if digest != member["sha256"]:
                raise ExchangeError(f"{path.name}: checksum mismatch in {member['name']}")
            if lines != member["records"]:
                raise ExchangeError(f"{path.name}: record count mismatch in {member['name']}")
            total += member["records"]
        if total != manifest["records"]:
            raise ExchangeError(f"{path.name}: manifest total {manifest['records']} != members {total}")
    return manifest


def export_records(db: Path, out: Path, loggers: Iterable[str] = (), since: float | None = None,
                   until: float | None = None, with_bodies: bool = True) -> ExportResult:
    """Export ``db`` (read-only, streamed) to ``out``: ``.zip`` = archive with manifest, anything else = plain
    jsonl. A zip is verified before it gets its final name; on failure nothing is left behind."""
    names = list(loggers)
    where, args = _clauses(names, since, until)
    tmp = out.with_name(out.name + f".{os.getpid()}.tmp")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with LogReader(db) as reader:
            lines = _lines(reader, where, args, with_bodies)
            if out.suffix.lower() == ".zip":
                result = _write_zip(tmp, lines)
                with zipfile.ZipFile(tmp, "a") as zf:
                    zf.writestr("manifest.json", _manifest(result, Path(db).name, names, since, until))
                verify_zip(tmp)
            else:
                result = ExportResult()
                with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                    for _ts, line in lines:
                        f.write(line + "\n")
                        result.records += 1
        os.replace(tmp, out)
    finally:
        if tmp.exists():
            tmp.unlink()
    result.path = out
    return result


# ---- import ---------------------------------------------------------------------------------------------------

@dataclass
class ImportResult:
    read: int = 0
    added: int = 0
    skipped: int = 0
    bad_lines: int = 0
    refused: list[str] = field(default_factory=list)
    oldest: float | None = None


def _members(path: Path, result: ImportResult) -> Iterator[Iterator[bytes]]:
    """Line streams of the usable members; a zip member that fails its checksum or count is refused whole."""
    if path.suffix.lower() != ".zip":
        yield iter(path.read_bytes().splitlines())
        return
    manifest = verify_manifest_members(path, result)
    with zipfile.ZipFile(path) as zf:
        for name in manifest:
            yield iter(zf.read(name).splitlines())


def verify_manifest_members(path: Path, result: ImportResult) -> list[str]:
    """Names of the members whose checksum and count match the manifest (the others are listed in ``refused``)."""
    good = []
    with zipfile.ZipFile(path) as zf:
        if "manifest.json" not in zf.namelist():
            raise ExchangeError(f"{path.name}: no manifest.json")
        manifest = json.loads(zf.read("manifest.json"))
        if manifest.get("format") != FORMAT:
            raise ExchangeError(f"{path.name}: unknown format {manifest.get('format')!r}")
        for member in manifest["members"]:
            try:
                digest, lines = _digest_member(zf, member["name"])
            except (zipfile.BadZipFile, KeyError, OSError, zlib_error):
                result.refused.append(member["name"])
                continue
            if digest == member["sha256"] and lines == member["records"]:
                good.append(member["name"])
            else:
                result.refused.append(member["name"])
    return good


class _Importer:
    def __init__(self, backend: BoundedHandler, result: ImportResult) -> None:
        self.conn = backend.conn  # type: ignore[attr-defined]
        self.result = result
        self.seen_null: Counter[tuple[Any, ...]] = Counter()
        self.pending = 0

    def _exists(self, uid: str, rec: dict[str, Any], ts: float) -> bool:
        if self.conn.execute("SELECT 1 FROM log WHERE uid = ?", (uid,)).fetchone():
            return True
        key = (rec.get("logger"), rec.get("rid") or "", rec.get("msg"), round(ts, 3))
        have = self.conn.execute(
            "SELECT COUNT(*) FROM log WHERE uid IS NULL AND ts BETWEEN ? AND ? AND logger = ? "
            "AND COALESCE(rid, '') = ? AND msg = ?", (ts - 0.001, ts + 0.001, key[0], key[1], key[2])).fetchone()[0]
        self.seen_null[key] += 1
        return self.seen_null[key] <= have

    def add(self, line: bytes) -> None:
        self.result.read += 1
        try:
            rec = json.loads(line)
            ts = _ts_from_iso(str(rec["ts"]))
            logger, msg = str(rec["logger"]), str(rec["msg"])
        except (ValueError, KeyError, TypeError):
            self.result.bad_lines += 1
            return
        body = rec.get("body")
        uid = rec.get("uid") or uid_of(ts, logger, rec.get("rid"), msg, body)
        if self._exists(uid, rec, ts):
            self.result.skipped += 1
            return
        fields = json.dumps(rec["fields"], ensure_ascii=False, separators=(",", ":")) if rec.get("fields") else None
        if self.pending == 0:
            self.conn.execute("BEGIN IMMEDIATE")
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO log (ts, logger, level, kind, rid, model, msg, fields, body_bytes, uid) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (ts, logger, _level_no(rec.get("level")), rec.get("kind"), rec.get("rid"), rec.get("model"), msg, fields,
             len(body.encode("utf-8", "replace")) if body else 0, uid))
        if cur.rowcount == 1:
            if body is not None:
                self.conn.execute("INSERT INTO body (seq, data) VALUES (?, ?)", (cur.lastrowid, body))
            self.result.added += 1
            self.result.oldest = ts if self.result.oldest is None else min(self.result.oldest, ts)
        else:
            self.result.skipped += 1
        self.pending += 1
        if self.pending >= BATCH:
            self.commit()

    def commit(self) -> None:
        if self.pending:
            self.conn.execute("COMMIT")
            self.pending = 0


def import_records(src: Path, db: Path) -> ImportResult:
    """Import a ``logstore-1`` zip or a plain jsonl file into the sqlite store at ``db`` (created when missing).
    Idempotent (see the module note). A zip member with a bad checksum is refused whole (listed in ``refused``)."""
    result = ImportResult()
    backend = SqliteBackend("import", db, Limits(3650, 10240, keep=True), RecordOptions(body="full"))
    if not backend._ensure_open():
        raise ExchangeError(f"cannot open {db}")
    importer = _Importer(backend, result)
    try:
        for lines in _members(Path(src), result):
            for line in lines:
                if line.strip():
                    importer.add(line)
        importer.commit()
    except BaseException:
        if importer.pending:
            backend.conn.execute("ROLLBACK")  # type: ignore[union-attr]
        raise
    finally:
        backend.close()
    return result
