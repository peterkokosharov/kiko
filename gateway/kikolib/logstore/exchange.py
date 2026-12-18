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
and message (each line is matched to one specific unused live row). The uid covers ts, logger, rid, message and
body only: level, kind, model and fields are not part of the identity. So re-importing an export into the database it came from, or importing the same file twice, adds nothing.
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

from .. import posix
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
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        value = (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()
    except (OverflowError, OSError) as exc:          # a year the platform cannot represent
        raise ValueError(str(exc)) from None
    if not 0 <= value < 4_102_444_800:               # 1970 .. 2100: anything else is junk, not a log record
        raise ValueError("timestamp out of range")
    return value


def _level_no(name: Any) -> int:
    """A level number from a name (``INFO``, ``Level 25``) or an int; raises ValueError for anything else."""
    if name is None:
        return logging.INFO
    if isinstance(name, bool):
        raise TypeError("level")
    if isinstance(name, int):
        if not 0 <= name <= 1000:
            raise ValueError("level out of range")
        return name
    if not isinstance(name, str):
        raise TypeError("level")
    if name.startswith("Level "):
        return _level_no(int(name[6:]))
    value = logging.getLevelNamesMapping().get(name.upper())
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


def _read_manifest(zf: zipfile.ZipFile, path: Path) -> dict[str, Any]:
    """The manifest of an archive, checked for shape; raises ExchangeError for anything unusable."""
    if "manifest.json" not in zf.namelist():
        raise ExchangeError(f"{path.name}: no manifest.json")
    if zf.getinfo("manifest.json").file_size > MAX_MANIFEST_BYTES:
        raise ExchangeError(f"{path.name}: manifest.json is too large")
    try:
        manifest = json.loads(zf.read("manifest.json"))
    except ValueError:
        raise ExchangeError(f"{path.name}: manifest.json is not valid JSON") from None
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        found = manifest.get("format") if isinstance(manifest, dict) else None
        raise ExchangeError(f"{path.name}: unknown format {found!r}")
    members = manifest.get("members")
    if not isinstance(members, list) or len(members) > MAX_MEMBERS or not _is_count(manifest.get("records")):
        raise ExchangeError(f"{path.name}: malformed manifest (members or records)")
    for m in members:
        if not (isinstance(m, dict) and isinstance(m.get("name"), str) and isinstance(m.get("sha256"), str)
                and _is_count(m.get("records"))):
            raise ExchangeError(f"{path.name}: malformed manifest entry")
    return manifest


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _check_total_size(zf: zipfile.ZipFile, manifest: dict[str, Any], path: Path) -> None:
    declared = 0
    for member in manifest["members"]:
        try:
            declared += zf.getinfo(member["name"]).file_size
        except KeyError:
            raise ExchangeError(f"{path.name}: member {member['name']} is missing") from None
    if declared > MAX_TOTAL_BYTES:
        raise ExchangeError(f"{path.name}: the members declare {declared} bytes, more than the import limit")


def verify_zip(path: Path) -> dict[str, Any]:
    """Check an archive: zip integrity, manifest shape, every member's size, SHA-256 and record count and the total.
    Returns the manifest; raises ExchangeError naming the first problem."""
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad:
            raise ExchangeError(f"{path.name}: corrupt member {bad}")
        manifest = _read_manifest(zf, path)
        total = 0
        _check_total_size(zf, manifest, path)
        for member in manifest["members"]:
            try:
                if zf.getinfo(member["name"]).file_size > MAX_MEMBER_BYTES:
                    raise ExchangeError(f"{path.name}: member {member['name']} is larger than the import limit")
            except KeyError:
                raise ExchangeError(f"{path.name}: member {member['name']} is missing") from None
            digest, lines = _digest_member(zf, member["name"])
            if digest != member["sha256"]:
                raise ExchangeError(f"{path.name}: checksum mismatch in {member['name']}")
            if lines != member["records"]:
                raise ExchangeError(f"{path.name}: record count mismatch in {member['name']}")
            total += member["records"]
        if total != manifest["records"]:
            raise ExchangeError(f"{path.name}: manifest total {manifest['records']} != members {total}")
    return manifest


def _max_seq(db: Path) -> int:
    with LogReader(db) as reader:
        row = reader.conn.execute("SELECT MAX(seq) FROM log").fetchone()
    return int(row[0] or 0)


def export_records(db: Path, out: Path, loggers: Iterable[str] = (), since: float | None = None,
                   until: float | None = None, with_bodies: bool = True) -> ExportResult:
    """Export ``db`` (read-only, streamed) to ``out``: ``.zip`` = archive with manifest, anything else = plain
    jsonl. A zip is verified before it gets its final name; on failure nothing is left behind."""
    names = list(loggers)
    where, args = _clauses(names, since, until)
    last_seq = _max_seq(db)                       # rows a writer adds while we export are not part of this export
    where = (where + " AND " if where else "") + "l.seq <= ?"
    args = [*args, last_seq]
    tmp = out.with_name(out.name + f".{os.getpid()}.tmp")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600))
        posix.make_private(tmp)         # the export may hold bodies: owner only (POSIX); the final name keeps it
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

MAX_TOTAL_BYTES = 8 << 30       # the members of one archive may declare at most this much in total
MAX_MEMBER_BYTES = 1 << 30      # a member that declares more than this uncompressed is refused (zip bomb guard)
MAX_MEMBERS = 4000              # about eleven years of daily members
MAX_LINE = 2 * 1024 * 1024      # a longer line is counted as bad and skipped, never held in memory
MAX_MANIFEST_BYTES = 16 * 1024 * 1024


@dataclass
class ImportResult:
    read: int = 0
    added: int = 0
    skipped: int = 0
    bad_lines: int = 0
    refused: list[str] = field(default_factory=list)
    oldest: float | None = None


def _lines_of(stream: Any) -> Iterator[bytes | None]:
    """Lines of a binary stream, never more than ``MAX_LINE`` bytes in memory; an oversize line is skipped to its end
    and reported as None."""
    while True:
        line = stream.readline(MAX_LINE + 1)
        if not line:
            return
        if len(line) > MAX_LINE and not line.endswith(b"\n"):
            while True:
                rest = stream.readline(MAX_LINE)
                if not rest or rest.endswith(b"\n"):
                    break
            yield None
        else:
            yield line


def _members(path: Path, result: ImportResult) -> Iterator[Iterator[bytes | None]]:
    """Line streams of the usable members; a zip member that fails its checksum, count or size limit is refused whole."""
    if path.suffix.lower() != ".zip":
        with open(path, "rb") as f:
            yield _lines_of(f)
        return
    names = verify_manifest_members(path, result)
    with zipfile.ZipFile(path) as zf:
        for name in names:
            with zf.open(name) as f:
                yield _lines_of(f)


def verify_manifest_members(path: Path, result: ImportResult) -> list[str]:
    """Names of the members whose checksum, count and size match the manifest (the others are in ``refused``)."""
    good = []
    with zipfile.ZipFile(path) as zf:
        manifest = _read_manifest(zf, path)
        try:
            _check_total_size(zf, manifest, path)
        except ExchangeError:
            result.refused.extend(m["name"] for m in manifest["members"])
            return good
        for member in manifest["members"]:
            name = member["name"]
            try:
                if zf.getinfo(name).file_size > MAX_MEMBER_BYTES:
                    raise ValueError("too large")
                digest, lines = _digest_member(zf, name)
            except (zipfile.BadZipFile, KeyError, OSError, ValueError, zlib_error):
                result.refused.append(name)
                continue
            if digest == member["sha256"] and lines == member["records"]:
                good.append(name)
            else:
                result.refused.append(name)
    return good


def _text(rec: dict[str, Any], key: str, required: bool = False) -> str | None:
    value = rec.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise TypeError(key)
    return value


def _parse(rec: Any) -> dict[str, Any]:
    """The typed fields of one record line; raises ValueError / TypeError / KeyError for anything malformed."""
    if not isinstance(rec, dict):
        raise TypeError("record is not an object")
    fields = rec.get("fields")
    if fields is not None and not isinstance(fields, dict):
        raise TypeError("fields")
    uid = _text(rec, "uid")
    if uid is not None and len(uid) > 128:
        raise ValueError("uid")
    return {"ts": _ts_from_iso(_text(rec, "ts", True) or ""), "logger": _text(rec, "logger", True),
            "msg": _text(rec, "msg", True), "kind": _text(rec, "kind"), "rid": _text(rec, "rid"),
            "model": _text(rec, "model"), "body": _text(rec, "body"), "uid": uid,
            "level": _level_no(rec.get("level")),
            "fields": json.dumps(fields, ensure_ascii=False, separators=(",", ":")) if fields else None}


class _Importer:
    def __init__(self, backend: BoundedHandler, result: ImportResult) -> None:
        self.conn = backend.conn  # type: ignore[attr-defined]
        self.result = result
        self.used: set[int] = set()       # seqs of live NULL-uid rows already matched to an import line
        self.pending = 0

    def _matches_live(self, rec: dict[str, Any]) -> bool:
        """Match this line to ONE specific unused live row (same logger/rid/msg, nearest ts within +-1 ms)."""
        ts = rec["ts"]
        rows = self.conn.execute(
            "SELECT seq FROM log WHERE uid IS NULL AND ts BETWEEN ? AND ? AND logger = ? "
            "AND COALESCE(rid, '') = ? AND msg = ? ORDER BY ABS(ts - ?), seq",
            (ts - 0.001, ts + 0.001, rec["logger"], rec["rid"] or "", rec["msg"], ts)).fetchall()
        for (seq,) in rows:
            if seq not in self.used:
                self.used.add(seq)
                return True
        return False

    def _exists(self, rec: dict[str, Any]) -> bool:
        if self.conn.execute("SELECT 1 FROM log WHERE uid = ?", (rec["uid"],)).fetchone():
            return True
        return self._matches_live(rec)

    def _insert(self, rec: dict[str, Any]) -> None:
        body = rec["body"]
        if self.pending == 0:
            self.conn.execute("BEGIN IMMEDIATE")
        self.pending += 1
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO log (ts, logger, level, kind, rid, model, msg, fields, body_bytes, uid) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (rec["ts"], rec["logger"], rec["level"], rec["kind"], rec["rid"], rec["model"], rec["msg"], rec["fields"],
             len(body.encode("utf-8", "replace")) if body else 0, rec["uid"]))
        if cur.rowcount != 1:
            self.result.skipped += 1
            return
        if body is not None:
            self.conn.execute("INSERT INTO body (seq, data) VALUES (?, ?)", (cur.lastrowid, body))
        self.result.added += 1
        oldest = self.result.oldest
        self.result.oldest = rec["ts"] if oldest is None else min(oldest, rec["ts"])

    def add(self, line: bytes | None) -> None:
        self.result.read += 1
        try:
            if line is None:
                raise ValueError("line too long")
            rec = _parse(json.loads(line))
            rec["uid"] = rec["uid"] or uid_of(rec["ts"], rec["logger"], rec["rid"], rec["msg"], rec["body"])
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            self.result.bad_lines += 1
            return
        if self._exists(rec):
            self.result.skipped += 1
            return
        try:
            self._insert(rec)
        except (ValueError, OverflowError):        # e.g. text SQLite cannot store; the line is bad, the batch stays
            self.result.bad_lines += 1
            return
        if self.pending >= BATCH:
            self.commit()

    def commit(self) -> None:
        if self.pending:
            self.conn.execute("COMMIT")
            self.pending = 0


def import_records(src: Path, db: Path) -> ImportResult:
    """Import a ``logstore-1`` zip or a plain jsonl file into the sqlite store at ``db`` (created when missing).
    Idempotent (see the module note). A zip member with a bad checksum or an oversize declared size is refused whole
    (listed in ``refused``); a malformed or oversize line is counted in ``bad_lines`` and skipped; the source is
    streamed, never read whole."""
    src = Path(src)
    if not src.is_file():
        raise FileNotFoundError(f"{src}: no such file")
    result = ImportResult()
    backend = SqliteBackend("import", db, Limits(3650, 10240, keep=True), RecordOptions(body="full"))
    if not backend._ensure_open():
        raise ExchangeError(f"cannot open {db}")
    importer = _Importer(backend, result)
    try:
        for lines in _members(src, result):
            for line in lines:
                if line is None or line.strip():
                    importer.add(line)
        importer.commit()
    except BaseException:
        if importer.pending:
            backend.conn.execute("ROLLBACK")  # type: ignore[union-attr]
        raise
    finally:
        backend.close()
    return result
