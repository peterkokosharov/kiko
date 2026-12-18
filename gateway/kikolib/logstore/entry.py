# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""One log record in the shape every backend stores: capped, masked and ready to write.

Reserved ``extra=`` keys (all optional): ``rid``, ``model``, ``kind``, ``fields`` (small dict) and ``body``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .model import RecordOptions

MSG_MAX = 8 * 1024
FIELDS_MAX = 4 * 1024
JSONL_KEYS = ("ts", "level", "logger", "msg", "kind", "rid", "model", "fields")

_SECRETS = [
    (re.compile(r"(?i)\b(authorization|x-api-key)([\"']?\s*[:=]\s*[\"']?)(?:(?:Bearer|Basic|Token)\s+)?[^\s\"',}]+"), r"\1\2***"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer ***"),
    (re.compile(r"(?i)\bapi-key([\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"), r"api-key\1***"),
    (re.compile(r"nvapi-[A-Za-z0-9_-]{16,}"), "nvapi-***"),
    (re.compile(r"gsk_[A-Za-z0-9]{16,}"), "gsk_***"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"), "sk-ant-***"),
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "sk-***"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "AIza***"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "ghp_***"),
    (re.compile(r"xox[a-z]-[A-Za-z0-9-]{10,}"), "xox*-***"),
]


def redact(text: str) -> str:
    """Mask the secret shapes listed in the design. Prose is not searched for secrets; that is what body = none is for."""
    for pattern, repl in _SECRETS:
        text = pattern.sub(repl, text)
    return text


def cap_text(text: str, max_bytes: int) -> str:
    """``text`` cut to ``max_bytes`` of UTF-8, with a ``[truncated N bytes]`` tail when something was cut."""
    raw = text.encode("utf-8", "replace")
    if len(raw) <= max_bytes:
        return text
    kept = raw[:max_bytes].decode("utf-8", "ignore")
    return f"{kept}[truncated {len(raw) - len(kept.encode('utf-8'))} bytes]"


CUT_MARGIN = 512      # bytes kept past the cap while masking, so a key that starts before the cap is whole


def mask_and_cap(text: str, max_bytes: int, redact_on: bool) -> str:
    """Cut to ``max_bytes`` + a small margin, mask, then cut to ``max_bytes`` (a huge body is never regex-scanned in
    full, and a secret at the cap edge is masked before the cut). The marker counts the bytes of the original."""
    raw = text.encode("utf-8", "replace")
    pre_cut = redact_on and len(raw) > max_bytes + CUT_MARGIN
    if pre_cut:
        text = raw[:max_bytes + CUT_MARGIN].decode("utf-8", "ignore")
    if redact_on:
        text = redact(text)
    out = text.encode("utf-8", "replace")
    if len(out) <= max_bytes and not pre_cut:
        return text
    kept = out[:max_bytes].decode("utf-8", "ignore")
    return f"{kept}[truncated {len(raw) - len(kept.encode('utf-8'))} bytes]"


@dataclass(frozen=True)
class Entry:
    ts: float
    levelno: int
    level: str
    logger: str
    msg: str
    kind: str | None
    rid: str | None
    model: str | None
    fields: str | None    # JSON text, at most 4 KiB, or None
    body: str | None

    @property
    def size(self) -> int:
        """Payload bytes of this entry (what the size contract counts)."""
        parts = (self.msg, self.kind, self.rid, self.model, self.fields, self.body, self.logger)
        return sum(len(p.encode("utf-8", "replace")) for p in parts if p) + 64

    @property
    def uid(self) -> str:
        """Identity for idempotent import: SHA-256 of ``ts|logger|rid|msg|body``."""
        text = f"{self.ts!r}|{self.logger}|{self.rid or ''}|{self.msg}|{self.body or ''}"
        return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()

    @property
    def iso(self) -> str:
        return iso_utc(self.ts)


def iso_utc(ts: float) -> str:
    stamp = datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds")
    return stamp.replace("+00:00", "Z")


def _text_or_none(value: object) -> str | None:
    return None if value is None else str(value)


def _fields_text(value: object, redact_on: bool) -> str | None:
    if value is None:
        return None
    try:
        text = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
    except (TypeError, ValueError):
        text = json.dumps({"unserializable": type(value).__name__})
    if redact_on:
        text = redact(text)
    size = len(text.encode("utf-8", "replace"))
    return text if size <= FIELDS_MAX else json.dumps({"truncated_bytes": size})


def _message(record: logging.LogRecord) -> str:
    msg = record.getMessage()
    if record.exc_info and record.exc_info[0] is not None and not record.exc_text:
        record.exc_text = logging.Formatter().formatException(record.exc_info)
    return f"{msg}\n{record.exc_text}" if record.exc_text else msg


def build_entry(record: logging.LogRecord, options: RecordOptions) -> Entry:
    """Capped and (when ``options.redact``) masked entry of ``record``. May raise on a broken ``%`` format; the
    backends call it inside their never-raise guard."""
    msg = mask_and_cap(_message(record), MSG_MAX, options.redact)
    body = None
    raw_body = getattr(record, "body", None)
    if options.body == "full" and raw_body is not None:
        body = mask_and_cap(str(raw_body), options.body_max_kb * 1024, options.redact)
    fields = _fields_text(getattr(record, "fields", None), options.redact)
    kind, rid, model = (_text_or_none(getattr(record, k, None)) for k in ("kind", "rid", "model"))
    return Entry(record.created, record.levelno, record.levelname, record.name, msg, kind, rid, model, fields, body)


def to_jsonl(entry: Entry, with_body: bool) -> str:
    """One line: the stable collector fields in a fixed order, then ``body`` when stored. No newline inside."""
    values = {"ts": entry.iso, "level": entry.level, "logger": entry.logger, "msg": entry.msg,
              "kind": entry.kind, "rid": entry.rid, "model": entry.model}
    head = ",".join(f"{json.dumps(k)}:{json.dumps(values[k], ensure_ascii=False)}" for k in JSONL_KEYS[:-1])
    line = f'{{{head},"fields":{entry.fields if entry.fields is not None else "null"}'
    if with_body and entry.body is not None:
        line += f',"body":{json.dumps(entry.body, ensure_ascii=False)}'
    return line + "}"


def to_text(entry: Entry, with_body: bool) -> str:
    """``<iso ts> LEVEL logger message key=value ...``; the body only when stored, as a JSON string."""
    line = f"{entry.iso} {entry.level} {entry.logger} {entry.msg}"
    for key in ("rid", "model", "kind"):
        value = getattr(entry, key)
        if value:
            line += f" {key}={value}"
    if with_body and entry.body is not None:
        line += " body=" + json.dumps(entry.body, ensure_ascii=False)
    return line


def render(entry: Entry, options: RecordOptions) -> str:
    with_body = options.body == "full"
    return to_jsonl(entry, with_body) if options.fmt == "jsonl" else to_text(entry, with_body)
