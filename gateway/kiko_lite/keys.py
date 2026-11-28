# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
# AI models: claude-opus-5-5
"""Where an API key is found (names only, never values); shared by the CLI and the web-ui."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from pathlib import Path

from kikolib import config as kconfig
from kikolib import dotenv, keystore

logger = logging.getLogger("kiko_lite.keys")


_warned: set[str] = set()


def env_file_path(db_path: Path | None = None) -> Path:
    """The ``.env`` file: ``<config dir>/.env``. Fallback for an older install: when that file is missing and the
    database folder has one (the old place), that one is read and a single warning is logged."""
    primary = kconfig.env_path()
    if db_path is not None:
        legacy = Path(db_path).parent / kconfig.ENV_NAME
        if legacy != primary and not primary.is_file() and legacy.is_file():
            if str(legacy) not in _warned:
                _warned.add(str(legacy))
                logger.warning("reading API keys from the old place %s; move it to %s", legacy, primary)
            return legacy
    return primary


def dotenv_values(db_path: Path | None = None) -> dict[str, str]:
    """Values of the ``.env`` file (see ``env_file_path``; only there, never the current folder)."""
    try:
        return dotenv.parse(env_file_path(db_path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        return {}


class WatchedEnv:
    """The ``.env`` of the config dir, re-read when it changes, plus the old place (next to the database) as a
    fallback for keys the new file does not have; the first value taken from the old place logs one warning."""

    def __init__(self, db_path: Path | None = None, env_path: Path | None = None) -> None:
        # env_path: the .env to watch (kiko_runtime_lib: <home>/.env); None = the process config dir's one
        primary = Path(env_path) if env_path is not None else kconfig.env_path()
        self._primary_path = primary
        self.primary = dotenv.WatchedFile(primary)
        legacy = Path(db_path).parent / kconfig.ENV_NAME if db_path is not None else None
        self.legacy = dotenv.WatchedFile(legacy) if legacy is not None and legacy != primary else None
        self._legacy_path = legacy

    @property
    def ttl(self) -> float:
        return self.primary.ttl

    @ttl.setter
    def ttl(self, seconds: float) -> None:  # how often the files are re-checked (tests set 0)
        self.primary.ttl = seconds
        if self.legacy is not None:
            self.legacy.ttl = seconds

    def get(self, name: str) -> str | None:
        value = self.primary.get(name)
        if value or self.legacy is None:
            return value
        value = self.legacy.get(name)
        if value and str(self._legacy_path) not in _warned:
            _warned.add(str(self._legacy_path))
            logger.warning("reading API keys from the old place %s; move it to %s", self._legacy_path,
                           self._primary_path)
        return value

    def version(self) -> int:
        return self.primary.version() + (self.legacy.version() if self.legacy is not None else 0)


def key_source(name: str, env_file: Mapping[str, str] | None = None) -> str | None:
    """Where the key ``name`` is found: "env", "store" or "dotenv" (that order); never the value."""
    if os.environ.get(name) or os.environ.get(name.upper()):
        return "env"
    if keystore.get_secret(name, env={}):
        return "store"
    if env_file and env_file.get(name):
        return "dotenv"
    return None


# ---- key references (schema v11, docs/design/2026-11-28-kiko-models-keys-ping-exchange.md) --------------------

KEY_REF_SOURCES = ("env", "keystore", "dotenv")  # a bare NAME = today's order: env, then keystore, then .env
KEY_REF_MAX = 64
HINT_MIN_LENGTH = 16  # a shorter value gets no hint (4 of 15 characters would say too much)


def parse_key_ref(text: object) -> tuple[str | None, str]:
    """``[SOURCE:]NAME`` -> (source or None, NAME). ValueError for anything else: an unknown source, a NAME that is
    not a key name, longer than 64 characters, or shaped like a key VALUE. The message never repeats the text."""
    from .resolver import key_name_problem  # late: resolver -> db -> keys
    if not isinstance(text, str):
        raise ValueError("key_ref must be text: NAME, env:NAME, keystore:NAME or dotenv:NAME")
    raw = text.strip()
    source, sep, name = raw.partition(":")
    if not sep:
        source, name = None, raw
    elif source not in KEY_REF_SOURCES:
        raise ValueError(f"key_ref source must be one of {', '.join(KEY_REF_SOURCES)} (or none)")
    problem = key_name_problem(name) if len(name) <= KEY_REF_MAX else "name"
    if problem == "value":
        raise ValueError("key_ref looks like a key VALUE; give the NAME of the key, never the key itself")
    if problem is not None:
        raise ValueError(f"key_ref NAME must be letters, digits and _ (not starting with a digit, at most "
                         f"{KEY_REF_MAX} characters)")
    return source, name


def format_key_ref(source: str | None, name: str) -> str:
    return f"{source}:{name}" if source else name


def effective_key_ref(row: Mapping[str, object]) -> str | None:
    """The key_ref that applies to a model row: the stored one when its NAME is the row's ``api_key_env``, else
    (not set, broken, or stale because another writer changed the name) the bare ``api_key_env`` if it is a valid
    NAME; None when there is no valid NAME at all."""
    name = row.get("api_key_env")
    stored = row.get("key_ref")
    if isinstance(stored, str) and stored:
        try:
            source, ref_name = parse_key_ref(stored)
            if ref_name == name:
                return format_key_ref(source, ref_name)
        except ValueError:
            pass
    try:
        return format_key_ref(*parse_key_ref(name)) if isinstance(name, str) else None
    except ValueError:
        return None


def _lookup_value(source: str | None, name: str, env_file: Mapping[str, str] | None) -> tuple[str | None, str | None]:
    """(value, where) for one reference; the value never leaves this module except as ``key_status``'s hint."""
    if source in (None, "env"):
        v = os.environ.get(name) or os.environ.get(name.upper())
        if v:
            return v, "env"
    if source in (None, "keystore"):
        v = keystore.get_secret(name, env={})
        if v:
            return v, "store"
    if source in (None, "env", "dotenv") and env_file:
        v = env_file.get(name)
        if v:
            return v, "dotenv"
    return None, None


def key_status(ref: str | None, env_file: Mapping[str, str] | None = None) -> dict[str, object]:
    """``{"present", "source", "hint", "no_answer"}`` for a key reference, honouring its source. ``hint`` is the
    last 4 characters of the value when it has at least 16, else None; ``no_answer`` = the keystore timed out
    (then "not present" may be wrong). Never the value; nothing is logged."""
    try:
        source, name = parse_key_ref(ref)
    except ValueError:
        return {"present": False, "source": None, "hint": None, "no_answer": False}
    before = keystore.timeout_count()
    value, where = _lookup_value(source, name, env_file)
    hint = value[-4:] if value and len(value) >= HINT_MIN_LENGTH else None
    return {"present": bool(value), "source": where, "hint": hint,
            "no_answer": not value and keystore.timeout_count() > before}
