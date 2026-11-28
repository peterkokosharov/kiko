# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
# AI models: claude-opus-5-5
"""SQLite store shared with kiko-full: the SAME file (default ``~/.kiko/kiko.db``) and the same three tables.

``billing``, ``models`` and ``responses`` keep kiko-full's columns, so an existing kiko.db keeps working in both
directions. kiko-lite adds only nullable columns and new tables, guarded by ``PRAGMA user_version`` (12):

* ``models``  + ``price_in_per_mtok``, ``price_out_per_mtok``, ``price_cache_read_per_mtok``
* ``models``  + ``thinking`` (v6; NULL = send nothing, else on / off / off-prompt, see ``THINKING_MODES``)
* ``models``  + ``timeout`` (v7; seconds, NULL = the global ``[proxy] upstream_timeout``, see ``check_timeout``)
* ``models``  + ``toolshim`` (v8; NULL = off, "on" = turn tool calls written as text into real ones, see ``TOOLSHIM_MODES``)
* ``models``  + ``context_window``, ``max_output`` (v9; tokens, NULL = unknown)
* ``models``  + ``display_name`` (v10; human name for the catalog export, NULL = the alias is shown)
* ``models``  + ``key_ref`` (v11; where the key lives: ``[env:|keystore:|dotenv:]NAME``, see ``keys.parse_key_ref``;
  NULL = not set, ``api_key_env`` is used), ``last_ping_at`` (UTC ISO), ``last_ping_ok`` (1/0), ``last_ping_ms``,
  ``last_ping_error`` (short, redacted). The migration writes ``key_ref = api_key_env`` for every valid key NAME.
* (v12) kiko talks only OpenAI chat completions upstream: ``providers`` rows on the native Gemini API host get
  the OpenAI-compatible base ``.../v1beta/openai``, and so do model rows of a custom provider on that host;
  ``gemini/`` and ``google/`` model rows are left as they are (kiko-lite fixes their base, kiko-full reads them as
  native LiteLLM ``gemini/`` models). Every changed value is recorded in ``settings`` key ``migration.v12.gemini``.
* ``model_roles(model_id, class_name)`` (v10): the roles (classes) a model serves. ``models.model_class`` stays
  the PRIMARY role (display, sort, kiko-full compatibility); a class alias such as ``opus`` or ``coder`` picks
  its candidates among the models that HAVE that role, then by status and priority as before. A model without
  role rows (written by kiko-full) serves its ``model_class`` only.
* ``billing`` + ``attempts``, ``latency_ms``, ``upstream_model``, ``error``, ``request_id`` (v5: the id of the
  ``responses`` row that holds the text of the request, see ``add_response``)
* ``aliases(glob PK, target)`` and ``settings(key PK, value)`` (what kiko-full kept in its YAML)
* ``model_classes(name PK, keyword, role, sort)`` (v2): the model classes, seeded with the four kiko-full ones
* (v3) the planned and proposed classes (VOICE, EYES, ...) are added once to an existing DB
* ``providers(name PK, api_base, api_key_env, sort)`` (v4): the providers the web form and the CLI offer, seeded
  with the ones kiko-lite supports; a model row still stores ``<provider>/<model id>``, ``api_base``, ``api_key_env``

A model row stores only the NAME of its API key (``api_key_env``), never a key value.

Threads: every operation opens a short-lived connection (WAL, ``synchronous=NORMAL``, 5 s busy timeout) and
writes are serialised by a lock, so one ``Database`` can be shared by all server threads.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from kikolib import config as kconfig
from kikolib import posix

from .backends import FIELDS as _BACKEND_FIELDS

SCHEMA_VERSION = 13
# Per-model "thinking" switch for OpenAI-compatible upstreams (NULL in the column = default = send nothing):
# on / off use the chat_template_kwargs enable_thinking body field, off-prompt adds a "/no_think" system line.
THINKING_MODES = ("default", "on", "off", "off-prompt")
# Per-model "toolshim" (NULL in the column = off): on = a tool call a weak model wrote as text becomes a real one.
TOOLSHIM_MODES = ("off", "on")


def fmt_tokens(n: Any) -> str:
    """Token count for people: 1000000 -> "1M", 128000 -> "128k", None -> "?" (unknown)."""
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        return "?"
    if n % 1_000_000 == 0:
        return f"{n // 1_000_000}M"
    if n % 1000 == 0:
        return f"{n // 1000}k"
    return str(n)


def check_timeout(value: float | str | None) -> float | None:
    """A per-model timeout as stored: None, 0 and "default" (any case) mean "use the global one" and give None;
    otherwise seconds, finite, more than 0 and at most ``kconfig.MAX_TIMEOUT_SECONDS``. ValueError otherwise."""
    if value is None or (isinstance(value, str) and value.strip().lower() in ("", "default")):
        return None
    try:
        x = float(value.strip() if isinstance(value, str) else value)
    except (TypeError, ValueError):
        raise ValueError("timeout must be a number of seconds or 'default'") from None
    if isinstance(value, bool) or not math.isfinite(x) or x < 0 or x > kconfig.MAX_TIMEOUT_SECONDS:
        raise ValueError(f"timeout must be 0 (default) or more than 0 and at most {int(kconfig.MAX_TIMEOUT_SECONDS)} seconds")
    return None if x == 0 else x


def fmt_timeout(value: object) -> str:
    """A stored per-model timeout for display, e.g. "600"; "" when unset or a bad (hand-edited) value."""
    try:
        x = check_timeout(value)  # type: ignore[arg-type]
    except ValueError:
        return ""
    return "" if x is None else f"{x:g}"


# (name, keyword found in the lower-cased requested model name, role, sort); keyword order as in kiko-full.
_CLASSES_V2 = (
    ("OPUS", "opus", "manager and evaluator of the work", 10),
    ("SONNET", "sonnet", "craftsman (main implementation work)", 20),
    ("HAIKU", "haiku", "laborer (bulk simple work)", 30),
    ("FABLE", "fable", "external auditor", 40),
)
# Planned and proposed classes (docs/site/en/MODEL-CLASSES.md), added by schema v3. Keywords are chosen so that
# no ordinary model name used today (claude-*, gemini-*, gpt-*, deepseek-*, llama-*, openrouter/*) contains one:
# the risky words (coder, guard, router, ocr, realtime, action) carry a "kiko-" prefix.
_CLASSES_V3 = (
    ("VOICE", "voice", "text-to-speech", 50),
    ("EYES", "eyes", "understands images and screenshots", 60),
    ("EARS", "ears", "speech-to-text", 70),
    ("MEMORY", "memory", "embeddings for search and memory (also called EMBED)", 80),
    ("RERANK", "rerank", "reorders search results by relevance", 90),
    ("GUARD", "kiko-guard", "moderation and safety filter", 100),
    ("CODER", "kiko-coder", "code-specialized model", 110),
    ("ROUTER", "kiko-router",
     "tiny fast model that decides which class or handler a request needs (also called CLASSIFIER)", 120),
    ("TUTOR", "tutor", "cheap long-context reader that digests big documents (also called SCOUT)", 130),
    ("OCR", "kiko-ocr", "text and tables from scans or PDFs (also called DOC)", 140),
    ("PAINTER", "painter", "image generation", 150),
    ("VIDEO", "video", "video generation or understanding", 160),
    ("MUSIC", "music", "music and audio generation", 170),
    ("WATCH", "watch",
     "object detection on camera streams, including plates and faces (also called DETECT)", 180),
    ("SENSOR", "sensor", "models over sensor or time-series data, e.g. anomaly detection", 190),
    ("REALTIME", "kiko-realtime", "low-latency voice or chat sessions, streaming both ways", 200),
    ("ACTION", "kiko-action", "computer-use or tool-acting models", 210),
)
# v13: the reviewer class (free providers, reached explicitly by alias, full id or kiko-reviewer)
_CLASSES_V13 = (("REVIEWER", "kiko-reviewer", "reviewer of the work (free providers, used explicitly)", 220),)
DEFAULT_CLASSES = _CLASSES_V2 + _CLASSES_V3 + _CLASSES_V13
CLASSES = tuple(c[0] for c in DEFAULT_CLASSES)  # the seeded names; the model_classes table is the truth
CLASS_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,31}\Z")
# (name, default api_base, conventional key NAME, sort): the providers kiko_lite.providers supports, with the
# base URLs it already uses (schema v4; gemini: the OpenAI-compatible base since v12). A provider the owner deleted
# later is not re-added.
_PROVIDERS_V4 = (
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", 10),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", 20),
    ("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", 30),
    ("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", 40),
    ("dashscope", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY", 50),
    ("mistral", "https://api.mistral.ai/v1", "MISTRAL_API_KEY", 60),
)
DEFAULT_PROVIDERS = _PROVIDERS_V4
PROVIDER_NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")

# Copied from kiko-full litellm/proxy/integrations/kiko_sqlite_logger.py (_SCHEMA); keep identical.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS billing (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    model      TEXT    NOT NULL,
    tokens_in  INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_usd   REAL    NOT NULL DEFAULT 0.0,
    ts         TEXT    NOT NULL,
    route      TEXT
);
CREATE TABLE IF NOT EXISTS models (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    alias       TEXT UNIQUE NOT NULL,
    provider    TEXT NOT NULL,
    api_base    TEXT,
    api_key_env TEXT NOT NULL,
    enabled     INTEGER NOT NULL DEFAULT 1,
    status      TEXT NOT NULL DEFAULT 'unknown',
    last_check  TEXT,
    model_class TEXT NOT NULL DEFAULT 'SONNET',
    priority    INTEGER NOT NULL DEFAULT 100
);
CREATE TABLE IF NOT EXISTS responses (
    id          TEXT PRIMARY KEY,
    input_json  TEXT NOT NULL,
    output_json TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# (table, column, definition) added when missing; the first three are kiko-full's own old ad-hoc migrations.
_COLUMNS = (
    ("billing", "route", "TEXT"),
    ("models", "model_class", "TEXT NOT NULL DEFAULT 'SONNET'"),
    ("models", "priority", "INTEGER NOT NULL DEFAULT 100"),
    ("models", "price_in_per_mtok", "REAL"),
    ("models", "price_out_per_mtok", "REAL"),
    ("models", "price_cache_read_per_mtok", "REAL"),
    ("models", "thinking", "TEXT"),
    ("models", "timeout", "REAL"),
    ("models", "toolshim", "TEXT"),
    ("models", "context_window", "INTEGER"),
    ("models", "max_output", "INTEGER"),
    ("models", "display_name", "TEXT"),
    ("models", "key_ref", "TEXT"),
    ("models", "last_ping_at", "TEXT"),
    ("models", "last_ping_ok", "INTEGER"),
    ("models", "last_ping_ms", "INTEGER"),
    ("models", "last_ping_error", "TEXT"),
    ("models", "backend", "TEXT"),
    ("models", "upstream_model", "TEXT"),
    ("models", "confidential_ok", "INTEGER"),
    ("billing", "attempts", "INTEGER"),
    ("billing", "latency_ms", "INTEGER"),
    ("billing", "upstream_model", "TEXT"),
    ("billing", "error", "TEXT"),
    ("billing", "request_id", "TEXT"),
)

_V1 = """
CREATE TABLE IF NOT EXISTS aliases (glob TEXT PRIMARY KEY, target TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS billing_ts ON billing(ts);
"""

_V2 = """
CREATE TABLE IF NOT EXISTS model_classes (
    name    TEXT PRIMARY KEY,
    keyword TEXT NOT NULL UNIQUE,
    role    TEXT NOT NULL DEFAULT '',
    sort    INTEGER NOT NULL DEFAULT 100
);
"""

_V5 = """
CREATE INDEX IF NOT EXISTS billing_request_id ON billing(request_id);
CREATE INDEX IF NOT EXISTS responses_created_at ON responses(created_at);
"""

_V10 = """
CREATE TABLE IF NOT EXISTS model_roles (
    model_id   INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    class_name TEXT    NOT NULL REFERENCES model_classes(name),
    PRIMARY KEY (model_id, class_name)
);
"""

# Keep model_roles in step when something else (kiko-full, a SQL client) changes models.model_class or deletes a
# model. CREATE ... IF NOT EXISTS: also applied to a database that is already at v10 (see _migrate).
_V10_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS models_role_follow_class AFTER UPDATE OF model_class ON models
WHEN OLD.model_class IS NOT NEW.model_class
BEGIN
    DELETE FROM model_roles WHERE model_id = OLD.id AND class_name = OLD.model_class;
    INSERT OR IGNORE INTO model_roles(model_id, class_name)
        SELECT NEW.id, NEW.model_class WHERE EXISTS (SELECT 1 FROM model_classes WHERE name = NEW.model_class);
END;
CREATE TRIGGER IF NOT EXISTS models_roles_cleanup AFTER DELETE ON models
BEGIN
    DELETE FROM model_roles WHERE model_id = OLD.id;
END;
"""
_V10_TRIGGER_NAMES = {"models_role_follow_class", "models_roles_cleanup"}

_V13 = """
CREATE TABLE IF NOT EXISTS backends (
    name            TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    provider_type   TEXT,
    base_url        TEXT,
    quirks          TEXT,
    managed         INTEGER NOT NULL DEFAULT 0,
    launcher        TEXT,
    port            INTEGER,
    config_dir      TEXT,
    autostart       INTEGER NOT NULL DEFAULT 0,
    auth            TEXT NOT NULL DEFAULT 'key_ref',
    key_ref         TEXT,
    allow_env_keys  INTEGER NOT NULL DEFAULT 0,
    confidential_ok INTEGER NOT NULL DEFAULT 1,
    vendor          TEXT,
    profile         TEXT,
    enabled         INTEGER NOT NULL DEFAULT 1,
    sort            INTEGER NOT NULL DEFAULT 100,
    note            TEXT,
    status          TEXT,
    status_at       TEXT,
    status_error    TEXT,
    status_ms       INTEGER
);
"""
_ALIAS = re.compile(r"[A-Za-z0-9._:-]{1,64}\Z")  # v13: a new alias has no "/" (legacy aliases with "/" still route)


def ptable_overridable() -> frozenset[str]:
    from . import providers
    return providers.BASE_OVERRIDABLE


def _default_base(canonical: str) -> str:
    from . import providers
    return str(providers.PROVIDERS[canonical].get("base_url") or "").rstrip("/")


_V4 = """
CREATE TABLE IF NOT EXISTS providers (
    name        TEXT PRIMARY KEY,
    api_base    TEXT NOT NULL,
    api_key_env TEXT NOT NULL,
    sort        INTEGER NOT NULL DEFAULT 100
);
"""


def default_path(cli_value: str | os.PathLike[str] | None = None,
                 env: Mapping[str, str] | None = None) -> Path:
    """``--db`` flag, else what ``kikolib.config`` says (env ``KIKO_DB_PATH``, ``[database] path`` of kiko.toml, or
    ``kiko.db`` in the config folder). kiko-lite and the web both resolve the file here. ``env`` replaces the
    process environment (tests)."""
    if cli_value:
        return Path(cli_value)
    return kconfig.database_path(env=env)


BUSY_TIMEOUT = 5.0  # seconds a connection waits for a lock (tests shorten it)


def check_display_name(name: str | None) -> None:
    """ValueError for a display name with a control character (it goes into the catalog XML and the UI)."""
    if name is not None and any(ord(ch) < 32 for ch in name):
        raise ValueError("the display name must not contain control characters")


def ro_uri(path: str | os.PathLike[str]) -> str:
    """SQLite ``mode=ro`` URI for an absolute path (Windows drive, UNC and POSIX; ``?``, ``#``, ``%`` encoded).

    ``C:\\a b\\k.db`` -> ``file:///C:/a%20b/k.db?mode=ro``; ``\\\\server\\share\\k.db`` ->
    ``file:////server/share/k.db?mode=ro``; ``/tmp/k.db`` -> ``file:///tmp/k.db?mode=ro``.
    """
    posix = str(path).replace("\\", "/")
    if posix.startswith("//?/"):  # Windows long-path prefix
        posix = posix[4:]
        if posix[:4].upper() == "UNC/":
            posix = "//" + posix[4:]
    quoted = quote(posix, safe="/:")
    if posix.startswith("//"):  # UNC: empty authority, then the //server/share path
        return "file:" + "//" + quoted + "?mode=ro"
    if len(posix) > 1 and posix[1] == ":":  # drive letter
        return "file:///" + quoted + "?mode=ro"
    return "file://" + quoted + "?mode=ro"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Open (and migrate) one kiko.db. Creating the object creates the file and parent folder.

    On POSIX a folder created here gets mode 0o700 and the file 0o600 (a no-op on Windows).

    ``readonly=True`` opens an EXISTING file read-only (SQLite ``mode=ro``): no folder, no migration, no
    write; a kiko-full DB that was never migrated reads as ``schema_version() == 0``. Used by the commands
    that only look (doctor, list-models, costs).
    """

    def __init__(self, path: str | os.PathLike[str], readonly: bool = False,
                 busy_timeout: float | None = None) -> None:
        self.path = Path(path)
        self.readonly = readonly
        self._busy = BUSY_TIMEOUT if busy_timeout is None else busy_timeout
        self._wlock = threading.Lock()
        if readonly:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)  # mode: only a folder created here
        if sys.platform != "win32" and not self.path.exists():  # the file (and its WAL / SHM) is born 0o600
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        with self._wlock:
            con = self._connect()
            try:
                self._migrate(con)
            finally:
                con.close()
        posix.make_private(self.path)  # an older, world-readable file too; no-op on Windows

    # -- plumbing --
    def _connect(self) -> sqlite3.Connection:
        if self.readonly:
            con = sqlite3.connect(ro_uri(self.path.resolve()), uri=True, timeout=self._busy)
            con.row_factory = sqlite3.Row
            return con
        con = sqlite3.connect(str(self.path), timeout=self._busy)
        con.row_factory = sqlite3.Row
        end = time.monotonic() + self._busy
        while True:  # switching to WAL may fail at once with "locked" (no busy wait): retry within the timeout
            try:
                con.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as e:
                if "locked" not in str(e).lower() or time.monotonic() >= end:
                    con.close()
                    raise
                time.sleep(0.02)
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    @staticmethod
    def _columns(con: sqlite3.Connection, table: str) -> set[str]:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        con = self._connect()
        try:
            yield con
        finally:
            con.close()

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Run one read-only SELECT (callers pass constant SQL, values only via ``params``); rows as dicts."""
        with self._read() as con:
            return [dict(r) for r in con.execute(sql, params).fetchall()]

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._wlock:
            con = self._connect()
            try:
                yield con
                con.commit()
            except BaseException:
                con.rollback()
                raise
            finally:
                con.close()

    @staticmethod
    def _migrate(con: sqlite3.Connection) -> None:
        if con.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
            have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            if not {"billing_request_id", "responses_created_at"} <= have:
                try:
                    con.executescript(_V5)  # on every open: an index dropped or lost is rebuilt
                except sqlite3.OperationalError:
                    pass  # a write-protected file must still open
            triggers = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            if not _V10_TRIGGER_NAMES <= triggers:
                try:
                    con.executescript(_V10_TRIGGERS)  # a v10 database made before the triggers existed
                except sqlite3.OperationalError:
                    pass  # a write-protected file must still open
            return  # already migrated and complete: no write at all
        con.executescript(_SCHEMA)
        for table, column, definition in _COLUMNS:
            if column not in Database._columns(con, table):
                try:
                    con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                except sqlite3.OperationalError as e:
                    if "duplicate column name" not in str(e).lower():  # locked, read-only, disk full ...
                        raise
        con.executescript(_V1)
        con.executescript(_V2)
        con.executescript(_V4)
        con.executescript(_V5)
        con.executescript(_V10)
        con.executescript(_V10_TRIGGERS)
        con.executescript(_V13)
        for table, column, _ in _COLUMNS:  # never mark a half-migrated DB as migrated
            if column not in Database._columns(con, table):
                raise sqlite3.OperationalError(f"migration incomplete: {table}.{column} is missing")
        con.commit()
        # The seeding runs under one write lock: two processes opening the same old DB at once must not both
        # insert (the second waits for the busy timeout, re-reads user_version and finds nothing to do).
        con.execute("BEGIN IMMEDIATE")
        try:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version >= SCHEMA_VERSION:
                con.rollback()
                return
            if version < 2:  # the four kiko-full classes, seeded once
                con.executemany("INSERT OR IGNORE INTO model_classes(name, keyword, role, sort) VALUES(?,?,?,?)",
                                _CLASSES_V2)
            if version < 3:  # the planned classes, added once; a class deleted later is not re-added
                have = [(n, k.lower()) for n, k in con.execute("SELECT name, keyword FROM model_classes")]
                top = con.execute("SELECT COALESCE(MAX(sort), 0) FROM model_classes").fetchone()[0]
                base = max(c[3] for c in _CLASSES_V2)
                for name, keyword, role, sort in _CLASSES_V3:
                    if any(n == name or k in keyword or keyword in k for n, k in have):
                        continue  # the user already has this name or an overlapping keyword: leave theirs alone
                    # after every class that exists now (the owner's own too), in the order of the table
                    con.execute("INSERT OR IGNORE INTO model_classes(name, keyword, role, sort) VALUES(?,?,?,?)",
                                (name, keyword, role, int(top) + sort - base))
                    have.append((name, keyword))
            if version < 4:  # the supported providers, seeded once; one deleted later is not re-added
                con.executemany("INSERT OR IGNORE INTO providers(name, api_base, api_key_env, sort) VALUES(?,?,?,?)",
                                _PROVIDERS_V4)
            if version < 10:  # every model keeps its current class as its first (primary) role
                con.execute("INSERT OR IGNORE INTO model_roles(model_id, class_name)"
                            " SELECT id, model_class FROM models")
            if version < 11:  # today's key resolution written down: the key NAME (no keystore call here)
                from .resolver import valid_key_name  # late: resolver imports this module
                for mid, name in con.execute("SELECT id, api_key_env FROM models WHERE key_ref IS NULL").fetchall():
                    if valid_key_name(name) and len(name) <= 64:
                        con.execute("UPDATE models SET key_ref=? WHERE id=?", (name, mid))
            if version < 12:  # upstream = OpenAI chat completions only: native Gemini bases -> the compat base
                Database._migrate_gemini_v12(con)
            if version < 13:  # backends (only additions; v12 code ignores the new table and columns)
                Database._migrate_backends_v13(con, upgrade=version > 0)
            con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            con.commit()
        except BaseException:
            if con.in_transaction:
                con.rollback()
            raise

    @staticmethod
    def _migrate_gemini_v12(con: sqlite3.Connection) -> None:
        """Schema v12 (inside the caller's transaction): see the module docstring. Nothing is deleted; every
        changed value is recorded as JSON ``[{"table", "key", "old", "new"}, ...]`` in settings."""
        from . import providers as ptable  # late: keep the module import light

        def native(base: Any) -> bool:
            if not isinstance(base, str) or not base.strip():
                return False
            try:
                u = urlsplit(base.strip())
            except ValueError:
                return False
            return (u.hostname or "").lower() == ptable.GEMINI_NATIVE_HOST and "/openai" not in u.path

        new = ptable.GEMINI_OPENAI_BASE
        changed: list[dict[str, str]] = []
        for name, base in con.execute("SELECT name, api_base FROM providers").fetchall():
            if native(base):
                con.execute("UPDATE providers SET api_base=? WHERE name=?", (new, name))
                changed.append({"table": "providers", "key": name, "old": base, "new": new})
        for alias, provider, base in con.execute("SELECT alias, provider, api_base FROM models").fetchall():
            prefix = str(provider or "").partition("/")[0].strip().lower()
            if native(base) and ptable.prefix_table().get(prefix) != "gemini":
                con.execute("UPDATE models SET api_base=? WHERE alias=?", (new, alias))
                changed.append({"table": "models", "key": alias, "old": base, "new": new})
        if changed:
            con.execute("INSERT INTO settings(key, value) VALUES('migration.v12.gemini', ?)"
                        " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(changed),))

    # -- schema v13: backends ----------------------------------------------------------------------------------
    @staticmethod
    def _backend_names(con: sqlite3.Connection) -> set[str]:
        return {r[0] for r in con.execute("SELECT name FROM backends")}

    @staticmethod
    def _insert_backend(con: sqlite3.Connection, row: Mapping[str, Any]) -> None:
        cols = ("name",) + tuple(c for c in _BACKEND_FIELDS if c in row)
        con.execute(f"INSERT INTO backends({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                    tuple(row[c] for c in cols))

    @staticmethod
    def _ensure_claude_comp(con: sqlite3.Connection, api_base: str, record: list[dict[str, Any]] | None) -> str:
        from . import backends as B
        name = B.CLAUDE_COMP
        if con.execute("SELECT 1 FROM backends WHERE name=?", (name,)).fetchone() is None:
            port = B.port_of(api_base, B.CGW_PORT)
            row = {**B.CATALOGUE[name], "name": name, "base_url": str(api_base).rstrip("/"), "port": port, "quirks": "custom",
                   "auth": "key_ref", "config_dir": None, "sort": 5}
            Database._insert_backend(con, row)
            if record is not None:
                record.append({"backend": name, "kind": row["kind"], "profile": row["profile"], "from": "cgw rows"})
        if con.execute("SELECT 1 FROM settings WHERE key=?", (B.ACTIVE_KEY.format(vendor="anthropic"),)
                       ).fetchone() is None:
            con.execute("INSERT INTO settings(key, value) VALUES(?, ?)",
                        (B.ACTIVE_KEY.format(vendor="anthropic"), name))
        return name

    @staticmethod
    def _assign_backend(con: sqlite3.Connection, mid: int, record: dict[str, Any] | None = None,
                        reviewer: bool = False) -> str | None:
        """Map one model row to a backend the way the v13 migration does (creating ``custom-<host>`` or a missing
        built-in provider backend when needed); writes ``backend`` + ``upstream_model``. Returns the backend name
        (None = unmappable, legacy path, doctor ``no_backend``)."""
        from . import backends as B
        from .resolver import MappingError, custom_names_in, map_row, valid_key_name
        row = con.execute("SELECT id, alias, provider, api_base, api_key_env, thinking, toolshim, timeout"
                          " FROM models WHERE id=?", (mid,)).fetchone()
        if row is None:
            return None
        made: list[dict[str, Any]] = record.setdefault("backends", []) if record is not None else []
        r = dict(row)
        try:
            mapped = map_row(r, custom_names_in(con))
        except MappingError:
            con.execute("UPDATE models SET backend=NULL, upstream_model=NULL WHERE id=?", (mid,))
            if record is not None:
                record.setdefault("models", []).append({"alias": r["alias"], "backend": None})
            return None
        provider, base = str(r["provider"] or ""), str(r["api_base"] or "").strip()
        key = r["api_key_env"] if valid_key_name(r["api_key_env"]) else None
        names = Database._backend_names(con)
        prefix = provider.partition("/")[0].strip().lower() if "/" in provider else ""
        canonical = B.builtin(prefix) if prefix else None
        if B.is_cgw_row(provider, base):
            name = Database._ensure_claude_comp(con, base, made)
        elif canonical is not None and not (base and canonical in ptable_overridable() and
                                            base.rstrip("/") != _default_base(canonical)):
            name = canonical
            if name not in names:
                Database._insert_backend(con, {
                    "kind": "provider", "provider_type": canonical, "name": name,
                    "base_url": _default_base(canonical) or base, "quirks": B.default_quirks("provider", canonical),
                    "auth": "key_ref" if key else "none", "key_ref": key, "allow_env_keys": 1,
                    "profile": "FREE" if canonical in B.FREE_ALLOWLIST else None, "sort": 100})
                made.append({"backend": name, "kind": "provider", "from": f"model {r['alias']}"})
        elif base:
            hit = None
            for b in con.execute("SELECT name, kind, provider_type, base_url, key_ref FROM backends ORDER BY sort, name"):
                same_base = str(b["base_url"] or "").rstrip("/") == base.rstrip("/")
                same_key = (b["key_ref"] or "").rpartition(":")[2].rpartition("/")[2] == (key or "")
                if same_base and same_key and (canonical is None or b["provider_type"] == canonical):
                    hit = b["name"]
                    break
            if hit is None:
                host = B.host_of(base)
                if canonical is not None:  # a base-overridable provider on its own base (azure resource, proxy)
                    hit = B.slug_name(canonical, host, names)
                    row_b = {"kind": "provider", "provider_type": canonical, "quirks": B.default_quirks("provider", canonical)}
                else:
                    hit = B.slug_name("custom", host, names)
                    row_b = {"kind": "local_proxy" if B.is_loopback_url(base) else "openai_compat",
                             "provider_type": None, "quirks": "custom"}
                Database._insert_backend(con, {**row_b, "name": hit, "base_url": base.rstrip("/"),
                                               "auth": "key_ref" if key else "none", "key_ref": key,
                                               "allow_env_keys": 1, "profile": None, "sort": 200})
                made.append({"backend": hit, "kind": row_b["kind"], "from": f"model {r['alias']}"})
            name = hit
        else:  # a bare OpenAI id (map_row allowed it): the built-in openai backend
            name = "openai"
            if name not in names:
                Database._insert_backend(con, {"name": name, "kind": "provider", "provider_type": "openai",
                                               "base_url": _default_base("openai"), "quirks": "openai",
                                               "auth": "key_ref" if key else "none", "key_ref": key,
                                               "allow_env_keys": 1, "profile": None, "sort": 100})
                made.append({"backend": name, "kind": "provider", "from": f"model {r['alias']}"})
        upstream = provider.partition("/")[2] if B.is_cgw_row(provider, base) else mapped.model_id
        con.execute("UPDATE models SET backend=?, upstream_model=? WHERE id=?", (name, upstream, mid))
        if record is not None:
            record.setdefault("models", []).append({"alias": r["alias"], "backend": name,
                                                    "upstream_model": upstream})
        if reviewer:
            prof = con.execute("SELECT profile FROM backends WHERE name=?", (name,)).fetchone()
            if prof is not None and prof[0] == "FREE" and con.execute(
                    "SELECT 1 FROM model_classes WHERE name='REVIEWER'").fetchone() is not None:
                con.execute("INSERT OR IGNORE INTO model_roles(model_id, class_name) VALUES(?, 'REVIEWER')", (mid,))
        return name

    @staticmethod
    def _migrate_backends_v13(con: sqlite3.Connection, upgrade: bool = True) -> None:
        """Schema v13 (inside the caller's transaction; only additions): class REVIEWER, one backend per providers
        row (FREE only for the allowlist), every model row mapped to a backend (cgw rows -> claude-comp, aliases
        unchanged), the active Anthropic account, and the record in settings ``migration.v13.backends``."""
        from . import backends as B
        from .resolver import valid_key_name
        record: dict[str, Any] = {"backends": [], "models": [], "skipped_providers": []}
        name, keyword, role = B.REVIEWER
        have = [(n, k.lower()) for n, k in con.execute("SELECT name, keyword FROM model_classes")]
        if not any(n == name or k in keyword or keyword in k for n, k in have):
            top = con.execute("SELECT COALESCE(MAX(sort), 0) FROM model_classes").fetchone()[0]
            con.execute("INSERT OR IGNORE INTO model_classes(name, keyword, role, sort) VALUES(?,?,?,?)",
                        (name, keyword, role, int(top) + 10))
            record["class"] = name
        names = Database._backend_names(con)
        for pname, base, key, sort in con.execute("SELECT name, api_base, api_key_env, sort FROM providers"
                                                  " ORDER BY sort, name").fetchall():
            if pname in names:
                continue
            if pname == "cgw" and B.is_loopback_url(base):
                record["skipped_providers"].append(pname)  # the Claude CLI gateway: claude-comp (from its rows)
                continue
            canonical = B.builtin(pname)
            if canonical is not None and canonical != pname:
                record["skipped_providers"].append(pname)  # an alias (google, nvidia_nim): its canonical backend
                continue
            if not B.NAME.match(pname):  # e.g. a custom name with "_": its models get custom-<host> backends
                record["skipped_providers"].append(pname)
                continue
            if canonical is not None:
                row = {"kind": "provider", "provider_type": canonical, "quirks": B.default_quirks("provider", canonical)}
            else:
                row = {"kind": "local_proxy" if B.is_loopback_url(base) else "openai_compat", "provider_type": None,
                       "quirks": "custom"}
            ok_key = key if valid_key_name(key) else None
            row.update(name=pname, base_url=str(base or "").rstrip("/"), auth="key_ref" if ok_key else "none",
                       key_ref=ok_key, allow_env_keys=1, profile="FREE" if pname in B.FREE_ALLOWLIST else None,
                       sort=int(sort or 100))
            Database._insert_backend(con, row)
            names.add(pname)
            record["backends"].append({"backend": pname, "kind": row["kind"], "profile": row["profile"],
                                       "from": "providers"})
        for (mid,) in con.execute("SELECT id FROM models WHERE backend IS NULL ORDER BY id").fetchall():
            Database._assign_backend(con, int(mid), record, reviewer=True)
        if not upgrade and not record["models"]:
            return  # a brand-new file: nothing was migrated, no record
        con.execute("INSERT INTO settings(key, value) VALUES('migration.v13.backends', ?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(record),))

    def list_backends(self) -> list[dict[str, Any]]:
        """Every backend row plus ``models`` (rows that use it); [] for a DB without the table (read-only v12)."""
        with self._read() as con:
            if not self._has_table(con, "backends"):
                return []
            rows = [dict(r) for r in con.execute("SELECT * FROM backends ORDER BY sort, name")]
            counts = dict(con.execute("SELECT backend, COUNT(*) FROM models WHERE backend IS NOT NULL"
                                      " GROUP BY backend").fetchall())
        for r in rows:
            r["models"] = int(counts.get(r["name"], 0))
        return rows

    def get_backend(self, name: str) -> dict[str, Any] | None:
        return next((b for b in self.list_backends() if b["name"] == name), None)

    def create_backend(self, name: str, fields: Mapping[str, Any], home: Any = None) -> dict[str, Any]:
        """Insert a backend (``backends.normalise`` validates; BackendRuleError for a bad value, code
        ``exists`` when the name is taken)."""
        from . import backends as B
        row = B.normalise(name, fields, None, home)
        with self._write() as con:
            if con.execute("SELECT 1 FROM backends WHERE name=?", (name,)).fetchone():
                raise B.BackendRuleError("exists", f"backend {name} already exists")
            if row.get("sort") is None:
                row["sort"] = int(con.execute("SELECT COALESCE(MAX(sort), 0) FROM backends").fetchone()[0]) + 10
            self._insert_backend(con, row)
        return self.get_backend(name) or row

    def update_backend(self, name: str, fields: Mapping[str, Any], home: Any = None) -> dict[str, Any] | None:
        """Partial update (rename refused); the legacy columns of its models are rewritten when the base or the
        provider changes. None when the backend does not exist."""
        from . import backends as B
        if "name" in fields and fields["name"] != name:
            raise B.BackendRuleError("bad_request", "a backend cannot be renamed")
        fields = {k: v for k, v in fields.items() if k != "name"}
        with self._write() as con:
            cur = con.execute("SELECT * FROM backends WHERE name=?", (name,)).fetchone()
            if cur is None:
                return None
            current = {k: cur[k] for k in cur.keys()}
            row = B.normalise(name, fields, {k: v for k, v in current.items() if k in _BACKEND_FIELDS}, home)
            sets = [c for c in _BACKEND_FIELDS if c in row and row[c] != current.get(c)]
            if sets:
                con.execute(f"UPDATE backends SET {', '.join(c + '=?' for c in sets)} WHERE name=?",
                            (*[row[c] for c in sets], name))
            if {"base_url", "provider_type", "kind"} & set(sets):
                for mid, up in con.execute("SELECT id, upstream_model FROM models WHERE backend=?",
                                           (name,)).fetchall():
                    if up:
                        provider, base = B.legacy_columns(row, up)
                        con.execute("UPDATE models SET provider=?, api_base=? WHERE id=?", (provider, base, mid))
        return self.get_backend(name)

    def delete_backend(self, name: str, disable_models: bool = False) -> bool:
        """Delete a backend. BackendRuleError ``in_use`` (409) while models use it, unless ``disable_models``: then
        those models are disabled and lose the backend (they keep their legacy columns)."""
        from . import backends as B
        with self._write() as con:
            used = con.execute("SELECT COUNT(*) FROM models WHERE backend=?", (name,)).fetchone()[0]
            if used and not disable_models:
                raise B.BackendRuleError("in_use", f"backend {name} is used by {used} model(s)")
            con.execute("UPDATE models SET enabled=0, backend=NULL WHERE backend=?", (name,))
            return con.execute("DELETE FROM backends WHERE name=?", (name,)).rowcount > 0

    def set_backend_status(self, name: str, status: str, error: str | None = None, ms: int | None = None,
                           ts: str | None = None) -> bool:
        """The last health result of a backend; ``error`` is cut to 200 characters (the caller redacts it)."""
        with self._write() as con:
            if not self._has_table(con, "backends"):
                return False
            return con.execute("UPDATE backends SET status=?, status_at=?, status_error=?, status_ms=? WHERE name=?",
                               (status, ts or now_iso(), None if not error else str(error)[:200],
                                None if ms is None else int(ms), name)).rowcount > 0

    def _check_model_key(self, con: sqlite3.Connection, alias: str, source: str | None, profile: str | None) -> None:
        """M4 for a model's key reference against its backend (no backend: no rule)."""
        from . import backends as B
        from .keys import format_key_ref
        if not self._has_table(con, "backends"):
            return
        row = con.execute("SELECT b.profile, b.allow_env_keys FROM models m JOIN backends b ON b.name = m.backend"
                          " WHERE m.alias=?", (alias,)).fetchone()
        if row is not None:
            B.check_key_for_backend(format_key_ref(source, "X", profile), row[0], row[1])

    def create_model(self, alias: str, backend: str, upstream_model: str, roles: Any = None,
                     key_ref: str | None = None, confidential_ok: bool | None = None,
                     context_window: int | None = None, max_output: int | None = None,
                     priority: int = 100) -> bool:
        """A new model on a backend, added DISABLED (enabling pings first). The legacy columns are derived from the
        backend. BackendRuleError / ValueError for a bad value; ``exists`` when the alias is taken."""
        from . import backends as B
        self._check_new_alias(alias)
        with self._write() as con:
            if con.execute("SELECT 1 FROM models WHERE alias=?", (alias,)).fetchone():
                raise B.BackendRuleError("exists", f"model {alias} already exists")
            b = self._backend_for_model(con, backend, upstream_model)
            provider, base, key_name, ref = self._model_key(b, upstream_model, key_ref)
            known = [c["name"] for c in self._classes_in(con)]
            wanted = self._check_roles(known, roles if roles is not None else ["SONNET"])
            self._upsert_in(con, alias, provider, key_name, base, wanted[0], priority, enabled=False,
                            context_window=context_window, max_output=max_output, roles=wanted, key_ref=ref,
                            backend=backend, upstream_model=upstream_model,
                            confidential_ok=None if confidential_ok is None else bool(confidential_ok))
            con.execute("UPDATE models SET key_ref=? WHERE alias=?", (ref, alias))  # NULL = the backend's key
        return True

    def update_model(self, alias: str, fields: Mapping[str, Any]) -> str | None:
        """Partial update of a model: ``alias`` (rename), ``backend`` / ``upstream_model`` (the model is disabled),
        ``key_ref``, ``roles``, ``confidential_ok``, ``context_window``, ``max_output``, ``priority``,
        ``enabled`` (False only; enabling pings first and goes through ``set_enabled``). Returns the (new) alias,
        None when the model does not exist."""
        from . import backends as B
        allowed = {"alias", "backend", "upstream_model", "key_ref", "roles", "confidential_ok", "context_window",
                   "max_output", "priority", "enabled"}
        bad = sorted(set(fields) - allowed)
        if bad:
            raise B.BackendRuleError("bad_request", f"unknown model field {', '.join(bad)}")
        new_alias = fields.get("alias", alias)
        if new_alias != alias:
            self._check_new_alias(new_alias)
        with self._write() as con:
            cur = con.execute("SELECT * FROM models WHERE alias=?", (alias,)).fetchone()
            if cur is None:
                return None
            cur = dict(cur)
            if new_alias != alias:
                if con.execute("SELECT 1 FROM models WHERE alias=?", (new_alias,)).fetchone():
                    raise B.BackendRuleError("exists", f"model {new_alias} already exists")
                self._check_alias(con, new_alias)
                con.execute("UPDATE models SET alias=? WHERE id=?", (new_alias, cur["id"]))
            retarget = any(k in fields and fields[k] != cur.get(k) for k in ("backend", "upstream_model"))
            backend = fields.get("backend", cur.get("backend"))
            upstream = fields.get("upstream_model", cur.get("upstream_model"))
            if retarget or "key_ref" in fields:
                if not backend or not upstream:
                    raise B.BackendRuleError("bad_request", "backend and upstream_model are both needed")
                b = self._backend_for_model(con, backend, upstream)
                ref_in = fields["key_ref"] if "key_ref" in fields else (
                    cur.get("key_ref") if not retarget else None)
                provider, base, key_name, ref = self._model_key(b, upstream, ref_in)
                con.execute("UPDATE models SET provider=?, api_base=?, api_key_env=?, key_ref=?, backend=?,"
                            " upstream_model=? WHERE id=?", (provider, base, key_name, ref, backend, upstream,
                                                             cur["id"]))
                if retarget:
                    con.execute("UPDATE models SET enabled=0 WHERE id=?", (cur["id"],))
            if "confidential_ok" in fields:
                v = fields["confidential_ok"]
                if v is not None and not isinstance(v, bool):
                    raise B.BackendRuleError("bad_request", "confidential_ok must be true, false or null")
                con.execute("UPDATE models SET confidential_ok=? WHERE id=?",
                            (None if v is None else int(v), cur["id"]))
            for f in ("context_window", "max_output"):
                if f in fields:
                    v = fields[f]
                    if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v <= 0):
                        raise B.BackendRuleError("bad_request", f"{f} must be a positive integer (tokens)")
                    con.execute(f"UPDATE models SET {f}=? WHERE id=?", (v, cur["id"]))
            if "priority" in fields:
                v = fields["priority"]
                if isinstance(v, bool) or not isinstance(v, int):
                    raise B.BackendRuleError("bad_request", "priority must be a number")
                con.execute("UPDATE models SET priority=? WHERE id=?", (v, cur["id"]))
            if "enabled" in fields:
                if fields["enabled"] is not False:
                    raise B.BackendRuleError("bad_request", "enable a model with POST .../enabled (it pings first)")
                con.execute("UPDATE models SET enabled=0 WHERE id=?", (cur["id"],))
            if "roles" in fields:
                known = [c["name"] for c in self._classes_in(con)]
                wanted = self._check_roles(known, fields["roles"])
                primary = cur["model_class"] if cur["model_class"] in wanted else wanted[0]
                wanted = [primary] + [r for r in wanted if r != primary]
                con.execute("UPDATE models SET model_class=? WHERE id=?", (primary, cur["id"]))
                self._store_roles(con, int(cur["id"]), wanted)
        return new_alias

    @staticmethod
    def _check_new_alias(alias: Any) -> None:
        from . import backends as B
        if not isinstance(alias, str) or not _ALIAS.match(alias):
            raise B.BackendRuleError("bad_name", "alias must be 1 to 64 letters, digits, '.', '_', ':' or '-' "
                                                 "(no '/')")

    @staticmethod
    def _backend_for_model(con: sqlite3.Connection, backend: Any, upstream: Any) -> dict[str, Any]:
        from . import backends as B
        if not isinstance(upstream, str) or not upstream.strip() or len(upstream) > 200 or any(
                c.isspace() or ord(c) < 32 for c in upstream):
            raise B.BackendRuleError("bad_request", "upstream_model must be a model id without spaces")
        b = con.execute("SELECT * FROM backends WHERE name=?", (backend,)).fetchone() if isinstance(
            backend, str) else None
        if b is None:
            raise B.BackendRuleError("unknown_backend", f"unknown backend {backend}")
        return dict(b)

    @staticmethod
    def _model_key(b: Mapping[str, Any], upstream: str, key_ref: Any) -> tuple[str, str | None, str, str | None]:
        """(provider, api_base, api_key_env, key_ref) for a model on backend ``b``: the legacy columns from the
        backend, the key NAME from the override ``key_ref`` (M4-checked) or the backend's key."""
        from . import backends as B
        from .keys import format_key_ref, parse_key_ref
        provider, base = B.legacy_columns(b, upstream)
        ref = None
        if key_ref not in (None, ""):
            try:
                src, prof, name = parse_key_ref(key_ref)
            except ValueError as e:
                raise B.BackendRuleError("bad_key_ref", str(e)) from None
            ref = format_key_ref(src, name, prof)
            B.check_key_for_backend(ref, b.get("profile"), b.get("allow_env_keys"))
        elif b.get("key_ref"):
            name = parse_key_ref(b["key_ref"])[2]
        else:
            name = "KIKO_NO_KEY"
        return provider, base, name, ref

    def schema_version(self) -> int:
        with self._read() as con:
            return int(con.execute("PRAGMA user_version").fetchone()[0])

    # -- model classes --
    def classes(self) -> list[dict[str, Any]]:
        """Classes (name, keyword, role, sort, models = enabled models of the class) in detection order.

        A DB without the table (v1, read-only) reads as the four defaults.
        """
        with self._read() as con:
            return self._classes_in(con)

    def _classes_in(self, con: sqlite3.Connection) -> list[dict[str, Any]]:
        if not self._has_table(con, "model_classes"):
            counts = dict(con.execute("SELECT model_class, COUNT(*) FROM models WHERE enabled=1"
                                      " GROUP BY model_class").fetchall()) if self._has_table(con, "models") else {}
            return [{"name": n, "keyword": k, "role": r, "sort": o, "models": counts.get(n, 0)}
                    for n, k, r, o in DEFAULT_CLASSES]
        roles = (" OR m.id IN (SELECT model_id FROM model_roles r WHERE r.class_name=c.name)"
                 if self._has_table(con, "model_roles") else "")
        rows = con.execute(
            "SELECT c.name, c.keyword, c.role, c.sort,"
            f" (SELECT COUNT(*) FROM models m WHERE (m.model_class=c.name{roles}) AND m.enabled=1) AS models"
            " FROM model_classes c ORDER BY c.sort, c.name").fetchall()
        return [dict(r) for r in rows]

    def class_names(self) -> list[str]:
        return [c["name"] for c in self.classes()]

    def add_class(self, name: str, keyword: str, role: str = "") -> None:
        """Add a class; ValueError for a bad name/keyword or one that already exists."""
        if not CLASS_NAME.match(name or ""):
            raise ValueError("class name must match ^[A-Z][A-Z0-9_]{0,31}$")
        if len(keyword or "") < 3 or keyword != keyword.lower() or keyword != keyword.strip() or len(keyword) > 64:
            raise ValueError("keyword must be lower-case text of 3 to 64 characters")
        with self._write() as con:
            for n, k in con.execute("SELECT name, keyword FROM model_classes"):
                if n == name:
                    raise ValueError(f"class {name} already exists")
                if k == keyword:
                    raise ValueError(f"keyword '{keyword}' is already used by class {n}")
                if k.lower() in keyword or keyword in k.lower():  # detection is a first-substring-match
                    raise ValueError(f"keyword '{keyword}' overlaps keyword '{k}' of class {n} "
                                     "(one contains the other, so one class would hide the other)")
            top = con.execute("SELECT COALESCE(MAX(sort), 0) FROM model_classes").fetchone()[0]
            con.execute("INSERT INTO model_classes(name, keyword, role, sort) VALUES(?,?,?,?)",
                        (name, keyword, role or "", int(top) + 10))

    # -- providers --
    def list_providers(self) -> list[dict[str, Any]]:
        """Providers (name, api_base, api_key_env, sort, models = rows using it) in display order.

        A DB without the table (older version, read-only) reads as the seeded defaults.
        """
        with self._read() as con:
            if not self._has_table(con, "providers"):
                return [{"name": n, "api_base": b, "api_key_env": k, "sort": o, "models": 0}
                        for n, b, k, o in DEFAULT_PROVIDERS]
            rows = [dict(r) for r in con.execute("SELECT name, api_base, api_key_env, sort FROM providers"
                                                 " ORDER BY sort, name")]
            used = self._provider_use(con)
        for r in rows:
            r["models"] = used.get(r["name"], 0)
        return rows

    @staticmethod
    def _provider_use(con: sqlite3.Connection) -> dict[str, int]:
        """Model rows per provider prefix (the text before the first '/', lower case)."""
        used: dict[str, int] = {}
        for (prov,) in con.execute("SELECT provider FROM models"):
            text = str(prov)
            prefix = text.partition("/")[0].strip().lower() if "/" in text else ""
            used[prefix] = used.get(prefix, 0) + 1
        return used

    def get_provider(self, name: str) -> dict[str, Any] | None:
        return next((p for p in self.list_providers() if p["name"] == name), None)

    def set_provider(self, name: str, api_base: str, api_key_env: str, sort: int | None = None) -> bool:
        """Insert or update a provider. True if new. ValueError for a bad name or an empty base / key name."""
        if not PROVIDER_NAME.match(name or ""):
            raise ValueError("provider name must be lower case letters, digits, '_' or '-' (1 to 32), "
                             "starting with a letter")
        api_base, api_key_env = (api_base or "").strip(), (api_key_env or "").strip()
        if not api_base or not api_key_env:
            raise ValueError("a provider needs an API base and an API key name")
        from .resolver import check_provider  # late: resolver imports this module
        check_provider(api_base, api_key_env)  # a key NAME (never a value) and a plain https URL
        with self._write() as con:
            existed = con.execute("SELECT 1 FROM providers WHERE name=?", (name,)).fetchone() is not None
            top = con.execute("SELECT COALESCE(MAX(sort), 0) FROM providers").fetchone()[0]
            con.execute("INSERT INTO providers(name, api_base, api_key_env, sort) VALUES(?,?,?,?)"
                        " ON CONFLICT(name) DO UPDATE SET api_base=excluded.api_base,"
                        " api_key_env=excluded.api_key_env, sort=COALESCE(?, providers.sort)",
                        (name, api_base, api_key_env, int(top) + 10 if sort is None else int(sort),
                         None if sort is None else int(sort)))
        return not existed

    def delete_provider(self, name: str) -> bool:
        """Delete a provider; ValueError while a model still uses it. False when it does not exist."""
        with self._write() as con:
            used = self._provider_use(con).get(name.lower(), 0)
            if used:
                raise ValueError(f"provider {name} is still used by {used} model(s)")
            return con.execute("DELETE FROM providers WHERE name=?", (name,)).rowcount > 0

    # -- models --
    def models(self) -> list[dict[str, Any]]:
        """All rows (``SELECT *``) plus ``roles``: the list of class names, the primary (``model_class``) first."""
        with self._read() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM models ORDER BY model_class, priority, id")]
            self._attach_roles(con, rows)
        return rows

    def get_model(self, alias: str) -> dict[str, Any] | None:
        with self._read() as con:
            row = con.execute("SELECT * FROM models WHERE alias=?", (alias,)).fetchone()
            out = [dict(row)] if row else []
            self._attach_roles(con, out)
        return out[0] if out else None

    def _attach_roles(self, con: sqlite3.Connection, rows: list[dict[str, Any]]) -> None:
        """Add ``roles`` to every row: primary first, the others in class order; a row without role rows (kiko-full
        wrote it, or the DB is not migrated) serves its ``model_class`` only."""
        extra: dict[int, list[str]] = {}
        if self._has_table(con, "model_roles"):
            if self._has_table(con, "model_classes"):
                sql = ("SELECT r.model_id, r.class_name FROM model_roles r"
                       " LEFT JOIN model_classes c ON c.name = r.class_name"
                       " ORDER BY COALESCE(c.sort, 99999), r.class_name")
            else:
                sql = "SELECT model_id, class_name FROM model_roles ORDER BY class_name"
            for mid, name in con.execute(sql):
                extra.setdefault(int(mid), []).append(name)
        for row in rows:
            primary = row["model_class"]
            row["roles"] = [primary] + [n for n in extra.get(int(row["id"]), []) if n != primary]

    @staticmethod
    def _check_roles(known: list[str], roles: Any) -> list[str]:
        """Normalise a role list (upper case, no duplicates); ValueError when empty or a role is not a class."""
        if isinstance(roles, str):
            roles = roles.split(",")
        out = list(dict.fromkeys(str(x).strip().upper() for x in roles if str(x).strip()))
        if not out:
            raise ValueError("a model must keep at least one role")
        bad = [x for x in out if x not in known]
        if bad:
            raise ValueError(f"unknown role {', '.join(bad)}; roles must be among {', '.join(known)}")
        return out

    @staticmethod
    def _store_roles(con: sqlite3.Connection, model_id: int, roles: list[str]) -> None:
        con.execute("DELETE FROM model_roles WHERE model_id=?", (model_id,))
        con.executemany("INSERT INTO model_roles(model_id, class_name) VALUES(?,?)",
                        [(model_id, r) for r in roles])

    def set_roles(self, alias: str, roles: Any, primary: str | None = None) -> bool:
        """Replace all roles of a model. The primary (``model_class``) is ``primary`` if given, else the current one
        when it is still among the roles, else the first role (it is always one of the roles). ValueError for an
        empty list or an unknown class. True if the row exists."""
        with self._write() as con:
            known = [c["name"] for c in self._classes_in(con)]
            wanted = self._check_roles(known, roles)
            row = con.execute("SELECT id, model_class FROM models WHERE alias=?", (alias,)).fetchone()
            if row is None:
                return False
            if primary is not None:
                primary = primary.strip().upper()
                if primary not in known:
                    raise ValueError(f"model class must be one of {', '.join(known)}")
            else:
                primary = row["model_class"] if row["model_class"] in wanted else wanted[0]
            wanted = [primary] + [r for r in wanted if r != primary]
            con.execute("UPDATE models SET model_class=? WHERE id=?", (primary, row["id"]))
            self._store_roles(con, int(row["id"]), wanted)
            return True

    def upsert_model(self, *args: Any, **kwargs: Any) -> bool:
        """Insert or update one model by alias, in its own transaction (arguments: ``_upsert_in`` minus ``con``)."""
        with self._write() as con:
            return self._upsert_in(con, *args, **kwargs)

    def upsert_models(self, items: list[dict[str, Any]], delete: Any = ()) -> list[bool]:
        """Upsert several models in ONE transaction: all or none (a ValueError rolls everything back). Each item holds
        the keyword arguments of ``_upsert_in`` (``alias``, ``provider``, ``api_key_env``, ...). One bool per item:
        True if new. ``delete``: aliases removed in the same transaction (an import with prune)."""
        with self._write() as con:
            out = [self._upsert_in(con, **item) for item in items]
            for alias in delete:
                con.execute("DELETE FROM model_roles WHERE model_id IN (SELECT id FROM models WHERE alias=?)",
                            (alias,))
                con.execute("DELETE FROM models WHERE alias=?", (alias,))
            return out


    def _upsert_in(self, con: sqlite3.Connection, alias: str, provider: str, api_key_env: str, api_base: str | None = None,
                     model_class: str = "SONNET", priority: int = 100, price_in: float | None = None,
                     price_out: float | None = None, price_cache: float | None = None,
                     enabled: bool | None = None, status: str | None = None,
                     thinking: str | None = None, timeout: float | str | None = None, toolshim: str | None = None,
                     context_window: int | None = None, max_output: int | None = None,
                     roles: Any = None, display_name: str | None = None, key_ref: str | None = None,
                     backend: str | None = None, upstream_model: str | None = None,
                     confidential_ok: bool | None = None) -> bool:
        """Insert or update by alias (id, status, enabled and given prices are kept on update). True if new.

        ``thinking``: one of ``THINKING_MODES``; None keeps the stored value on update ("default" clears it).
        ``timeout``: upstream timeout in seconds for this model (see ``check_timeout``); None keeps the stored value
        on update, 0 or "default" clears it (the global timeout applies again).
        ``toolshim``: "on" / "off" (see ``TOOLSHIM_MODES``); None keeps the stored value on update.
        ``context_window`` / ``max_output``: tokens (positive int); None keeps the stored value on update.
        ``roles``: classes the model serves (list or "A,B"); ``model_class`` is the primary and is always one of
        them. None keeps the stored roles on update (a changed ``model_class`` replaces the old primary role).
        ``display_name``: human name for the catalog export; None keeps it on update, "" clears it.
        ``key_ref``: where the key lives (``keys.parse_key_ref``; its NAME must be ``api_key_env``); None keeps the
        stored one on update, a new row gets ``api_key_env`` when that is a valid NAME.
        ``backend`` / ``upstream_model`` (v13): the row's backend; when not given, the row is mapped to a backend the
        way the v13 migration does (old ``--provider/--api-base`` callers keep working and pick or create one)."""
        check_display_name(display_name)
        if key_ref is not None:
            from .keys import parse_key_ref, format_key_ref  # late: keys imports nothing of this module at load
            source, profile, ref_name = parse_key_ref(key_ref)
            if ref_name != api_key_env:
                raise ValueError("the NAME in key_ref must be the model's API key name")
            key_ref = format_key_ref(source, ref_name, profile)
        for name, val in (("context_window", context_window), ("max_output", max_output)):
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or val <= 0):
                raise ValueError(f"{name} must be a positive integer (tokens)")
        cls = model_class.upper()
        tmo = check_timeout(timeout)
        if thinking is not None and thinking not in THINKING_MODES:
            raise ValueError(f"thinking must be one of {', '.join(THINKING_MODES)}")
        if toolshim is not None and toolshim not in TOOLSHIM_MODES:
            raise ValueError(f"toolshim must be one of {', '.join(TOOLSHIM_MODES)}")
        known = [c["name"] for c in self._classes_in(con)]
        if cls not in known:
            raise ValueError(f"model class must be one of {', '.join(known)}")
        wanted = None if roles is None else self._check_roles(known, roles)
        self._check_alias(con, alias)
        old = con.execute("SELECT id, model_class FROM models WHERE alias=?", (alias,)).fetchone()
        existed = old is not None
        old_roles = [r[0] for r in con.execute("SELECT class_name FROM model_roles WHERE model_id=?",
                                               (old["id"],))] if existed else []
        con.execute(
            "INSERT INTO models(alias, provider, api_base, api_key_env, model_class, priority, enabled, status,"
            " price_in_per_mtok, price_out_per_mtok, price_cache_read_per_mtok, thinking, timeout, toolshim, context_window, max_output, display_name) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(alias) DO UPDATE SET provider=excluded.provider, api_base=excluded.api_base,"
            " api_key_env=excluded.api_key_env, model_class=excluded.model_class, priority=excluded.priority,"
            " enabled=COALESCE(?, models.enabled), status=COALESCE(?, models.status),"
            " price_in_per_mtok=COALESCE(excluded.price_in_per_mtok, models.price_in_per_mtok),"
            " price_out_per_mtok=COALESCE(excluded.price_out_per_mtok, models.price_out_per_mtok),"
            " price_cache_read_per_mtok=COALESCE(excluded.price_cache_read_per_mtok,"
            " models.price_cache_read_per_mtok),"
            " thinking=CASE WHEN ? THEN models.thinking ELSE excluded.thinking END,"
            " timeout=CASE WHEN ? THEN models.timeout ELSE excluded.timeout END,"
            " toolshim=CASE WHEN ? THEN models.toolshim ELSE excluded.toolshim END,"
            " context_window=COALESCE(excluded.context_window, models.context_window),"
            " max_output=COALESCE(excluded.max_output, models.max_output),"
            " display_name=CASE WHEN ? THEN models.display_name ELSE excluded.display_name END",
            (alias, provider, api_base, api_key_env, cls, int(priority),
             1 if enabled is None else int(enabled), status or "unknown", price_in, price_out, price_cache,
             None if thinking in (None, "default") else thinking, None if timeout is None else tmo,
             "on" if toolshim == "on" else None, context_window, max_output,
             None if display_name is None else (display_name.strip() or None),
             None if enabled is None else int(enabled), status, int(thinking is None), int(timeout is None),
             int(toolshim is None), int(display_name is None)),
        )
        mid = int(con.execute("SELECT id FROM models WHERE alias=?", (alias,)).fetchone()[0])
        if wanted is not None:
            final = wanted
        elif existed:  # a changed primary class replaces the old primary role; the other roles stay
            final = [r for r in old_roles if r != old["model_class"]] if old["model_class"] != cls else old_roles
        else:
            final = []
        self._store_roles(con, mid, [cls] + [r for r in final if r != cls])
        if key_ref is not None:
            con.execute("UPDATE models SET key_ref=? WHERE id=?", (key_ref, mid))
        elif not existed:
            from .resolver import valid_key_name  # late: resolver imports this module
            if valid_key_name(api_key_env) and len(api_key_env) <= 64:
                con.execute("UPDATE models SET key_ref=? WHERE id=?", (api_key_env, mid))
        if self._has_table(con, "backends"):
            if backend is not None:
                con.execute("UPDATE models SET backend=?, upstream_model=?, confidential_ok=? WHERE id=?",
                            (backend, upstream_model, None if confidential_ok is None else int(confidential_ok), mid))
            else:
                self._assign_backend(con, mid)
        return not existed

    @staticmethod
    def _check_alias(con: sqlite3.Connection, alias: str) -> None:
        norm = alias.strip().lower()
        for (other,) in con.execute("SELECT alias FROM models WHERE alias<>?", (alias,)):
            if other.strip().lower() == norm:  # provider table names are case-insensitive
                raise ValueError(f"alias '{alias}' differs only in case from existing '{other}'")

    def check_alias(self, alias: str) -> None:
        """Raise ValueError if ``alias`` would collide (in case) with another row."""
        with self._read() as con:
            self._check_alias(con, alias)

    def next_model_id(self, alias: str) -> int:
        """The id the row for ``alias`` has, or will get when it is inserted next (AUTOINCREMENT)."""
        with self._read() as con:
            row = con.execute("SELECT id FROM models WHERE alias=?", (alias,)).fetchone()
            if row:
                return int(row[0])
            return int(con.execute(
                "SELECT MAX(COALESCE((SELECT seq FROM sqlite_sequence WHERE name='models'), 0),"
                " COALESCE((SELECT MAX(id) FROM models), 0)) + 1").fetchone()[0])

    def key_names_in_use(self, except_alias: str) -> set[str]:
        with self._read() as con:
            return {r[0] for r in con.execute("SELECT api_key_env FROM models WHERE alias<>?", (except_alias,))}

    def checkpoint(self) -> bool:
        """Fold the WAL into the DB file and truncate it. False if a reader kept it from finishing (busy)."""
        con = self._connect()
        try:
            row = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            con.close()
        return not (row and row[0])

    def set_key_name(self, alias: str, name: str) -> tuple[bool, bool]:
        """Replace a row's ``api_key_env``. Returns (row found, old text wiped from the file).

        Uses ``secure_delete`` and a WAL checkpoint; wiped is False when the checkpoint was blocked by a reader
        (the old value may then stay in the file/WAL until the last reader is gone).
        """
        with self._write() as con:
            con.execute("PRAGMA secure_delete=ON")
            found = con.execute("UPDATE models SET api_key_env=? WHERE alias=?", (name, alias)).rowcount > 0
        return found, self.checkpoint()

    def set_key_ref(self, alias: str, ref: str) -> bool:
        """Set where the key of a model lives (``keys.parse_key_ref``; ValueError for a bad one). ``api_key_env``
        becomes its NAME, so the gateway uses that key. True if the row exists."""
        from .keys import format_key_ref, parse_key_ref  # late, as above
        from .resolver import valid_key_name  # late: resolver imports this module
        source, profile, name = parse_key_ref(ref)
        with self._write() as con:
            old = con.execute("SELECT api_key_env FROM models WHERE alias=?", (alias,)).fetchone()
            if old is not None:
                self._check_model_key(con, alias, source, profile)
            legacy = old is not None and not valid_key_name(old[0])
            if legacy:  # the old text may be a key VALUE: overwrite it in the file (see set_key_name)
                con.execute("PRAGMA secure_delete=ON")
            found = con.execute("UPDATE models SET key_ref=?, api_key_env=? WHERE alias=?",
                                (format_key_ref(source, name, profile), name, alias)).rowcount > 0
        if found and legacy:
            self.checkpoint()
        return found

    def record_ping(self, alias: str, ok: bool, ms: int | None, error: str | None, ts: str | None = None) -> bool:
        """Store the result of one ping (management API / doctor). ``error`` is cut to 200 characters (the caller
        redacts it). True if the row exists."""
        text = None if ok or not error else str(error)[:200]
        with self._write() as con:
            return con.execute("UPDATE models SET last_ping_at=?, last_ping_ok=?, last_ping_ms=?, last_ping_error=?"
                               " WHERE alias=?", (ts or now_iso(), int(bool(ok)),
                                                  None if ms is None else int(ms), text, alias)).rowcount > 0

    def set_enabled(self, alias: str, enabled: bool) -> bool:
        with self._write() as con:
            return con.execute("UPDATE models SET enabled=? WHERE alias=?", (int(enabled), alias)).rowcount > 0

    def set_model_class(self, alias: str, model_class: str) -> bool:
        """Move a model to another PRIMARY class (its old primary role is replaced, other roles stay). True if the
        row exists (the caller validates the class name)."""
        with self._write() as con:
            row = con.execute("SELECT id, model_class FROM models WHERE alias=?", (alias,)).fetchone()
            if row is None:
                return False
            keep = [r[0] for r in con.execute("SELECT class_name FROM model_roles WHERE model_id=?", (row["id"],))
                    if r[0] != row["model_class"]]
            con.execute("UPDATE models SET model_class=? WHERE id=?", (model_class, row["id"]))
            self._store_roles(con, int(row["id"]), [model_class] + [r for r in keep if r != model_class])
            return True

    def set_display_name(self, alias: str, name: str | None) -> bool:
        """Set the human name used by the catalog export (None or "" clears it). True if the row exists."""
        check_display_name(name)
        with self._write() as con:
            return con.execute("UPDATE models SET display_name=? WHERE alias=?",
                               ((name or "").strip() or None, alias)).rowcount > 0

    def set_thinking(self, alias: str, mode: str) -> bool:
        """Set the per-model thinking switch (one of ``THINKING_MODES``; "default" clears it). True if the row exists."""
        if mode not in THINKING_MODES:
            raise ValueError(f"thinking must be one of {', '.join(THINKING_MODES)}")
        with self._write() as con:
            return con.execute("UPDATE models SET thinking=? WHERE alias=?",
                               (None if mode == "default" else mode, alias)).rowcount > 0

    def set_toolshim(self, alias: str, mode: str) -> bool:
        """Set the per-model toolshim switch (one of ``TOOLSHIM_MODES``; "off" clears it). True if the row exists."""
        if mode not in TOOLSHIM_MODES:
            raise ValueError(f"toolshim must be one of {', '.join(TOOLSHIM_MODES)}")
        with self._write() as con:
            return con.execute("UPDATE models SET toolshim=? WHERE alias=?",
                               ("on" if mode == "on" else None, alias)).rowcount > 0

    def set_timeout(self, alias: str, seconds: float | str) -> bool:
        """Set the per-model upstream timeout (``check_timeout``; 0 or "default" clears it). True if the row exists."""
        value = check_timeout(seconds)
        with self._write() as con:
            return con.execute("UPDATE models SET timeout=? WHERE alias=?", (value, alias)).rowcount > 0

    def set_status(self, alias: str, status: str, ts: str | None = None) -> bool:
        """Record a health result (``ok`` / ``error``) and when it was checked. True if the row exists."""
        with self._write() as con:
            return con.execute("UPDATE models SET status=?, last_check=? WHERE alias=?",
                               (status, ts or now_iso(), alias)).rowcount > 0

    def delete_model(self, alias: str) -> bool:
        with self._write() as con:
            con.execute("DELETE FROM model_roles WHERE model_id IN (SELECT id FROM models WHERE alias=?)", (alias,))
            return con.execute("DELETE FROM models WHERE alias=?", (alias,)).rowcount > 0

    # -- aliases / settings --
    def delete_class(self, name: str) -> bool:
        """Delete a class; ValueError while a model still uses it. False when it does not exist."""
        with self._write() as con:
            if con.execute("SELECT 1 FROM models WHERE model_class=?"
                           " UNION SELECT 1 FROM model_roles WHERE class_name=? LIMIT 1", (name, name)).fetchone():
                raise ValueError(f"class {name} is still used by a model")
            return con.execute("DELETE FROM model_classes WHERE name=?", (name,)).rowcount > 0

    def _has_table(self, con: sqlite3.Connection, name: str) -> bool:
        return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None

    def aliases(self) -> list[tuple[str, str]]:
        with self._read() as con:
            if self.readonly and not self._has_table(con, "aliases"):
                return []
            return [(r[0], r[1]) for r in con.execute("SELECT glob, target FROM aliases ORDER BY rowid")]

    def set_alias(self, glob: str, target: str) -> None:
        with self._write() as con:
            con.execute("INSERT INTO aliases(glob, target) VALUES(?,?)"
                        " ON CONFLICT(glob) DO UPDATE SET target=excluded.target", (glob, target))

    def delete_alias(self, glob: str) -> bool:
        with self._write() as con:
            return con.execute("DELETE FROM aliases WHERE glob=?", (glob,)).rowcount > 0

    def settings(self) -> dict[str, str]:
        with self._read() as con:
            if self.readonly and not self._has_table(con, "settings"):
                return {}
            return {r[0]: r[1] for r in con.execute("SELECT key, value FROM settings ORDER BY key")}

    def set_setting(self, key: str, value: str) -> None:
        with self._write() as con:
            con.execute("INSERT INTO settings(key, value) VALUES(?,?)"
                        " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def delete_setting(self, key: str) -> bool:
        with self._write() as con:
            return con.execute("DELETE FROM settings WHERE key=?", (key,)).rowcount > 0

    # -- billing --
    def add_billing(self, model: str, tokens_in: int, tokens_out: int, cost_usd: float, ts: str | None = None,
                    route: str | None = "messages", attempts: int | None = None, latency_ms: int | None = None,
                    upstream_model: str | None = None, error: str | None = None,
                    request_id: str | None = None) -> None:
        with self._write() as con:
            con.execute(
                "INSERT INTO billing(model, tokens_in, tokens_out, cost_usd, ts, route, attempts, latency_ms,"
                " upstream_model, error, request_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (model, int(tokens_in), int(tokens_out), float(cost_usd), ts or now_iso(), route, attempts,
                 latency_ms, upstream_model, error, request_id))

    def add_response(self, request_id: str, input_json: str, output_json: str) -> None:
        """Store the text of one exchange (the Text log). ``request_id`` is also ``billing.request_id``."""
        with self._write() as con:
            con.execute("INSERT OR REPLACE INTO responses(id, input_json, output_json) VALUES(?,?,?)",
                        (request_id, input_json, output_json))

    def prune_logs(self, days: int) -> int:
        """Delete ``billing`` rows and stored ``responses`` older than ``days`` days; returns the rows deleted
        (``[logs] retention_days``). Newer rows are never touched."""
        now = datetime.now(timezone.utc)
        cutoff = (now - timedelta(days=days)).isoformat()  # billing.ts is ISO 8601
        cutoff_sql = (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")  # responses.created_at: datetime('now')
        deleted = 0
        with self._write() as con:
            for table, column, bound in (("billing", "ts", cutoff), ("responses", "created_at", cutoff_sql)):
                if self._has_table(con, table):
                    deleted += con.execute(f"DELETE FROM {table} WHERE {column} < ?", (bound,)).rowcount
        return deleted

    def month_spent(self) -> float:
        """SUM(cost_usd) of the current (UTC) calendar month, the same query as kiko-full's cap check."""
        with self._read() as con:
            row = con.execute("SELECT COALESCE(SUM(cost_usd), 0.0) FROM billing"
                              " WHERE strftime('%Y-%m', ts) = strftime('%Y-%m', 'now')").fetchone()
        return float(row[0])

    def billing_summary(self, days: int = 30) -> list[dict[str, Any]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._read() as con:
            err = "SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END)" if "error" in self._columns(con, "billing") \
                else "0"
            live = " AND route IS NOT 'probe'" if "route" in self._columns(con, "billing") else ""
            rows = con.execute(
                "SELECT model, COUNT(*) AS calls, SUM(tokens_in) AS tokens_in, SUM(tokens_out) AS tokens_out,"
                f" SUM(cost_usd) AS cost_usd, {err} AS errors"
                f" FROM billing WHERE ts >= ?{live} GROUP BY model ORDER BY cost_usd DESC", (cutoff,)).fetchall()
        return [dict(r) for r in rows]

    def probe_summary(self, days: int = 30) -> tuple[int, float]:
        """(calls, cost USD) of the background health probes (billing route "probe") in the last ``days`` days."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._read() as con:
            if "route" not in self._columns(con, "billing"):
                return 0, 0.0
            row = con.execute("SELECT COUNT(*), COALESCE(SUM(cost_usd), 0.0) FROM billing"
                              " WHERE ts >= ? AND route = 'probe'", (cutoff,)).fetchone()
        return int(row[0]), float(row[1])
