# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
# AI models: claude-opus-5-5
"""Where an API key is found (names only, never values); shared by the CLI and the web-ui."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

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


# ---- key references (schema v11, v13 profile paths; docs/design/2026-11-28-backends-and-routing.md sec. 1.4) ---

KEY_REF_SOURCES = ("env", "keystore", "dotenv")  # a bare NAME = today's order: env, then keystore, then .env
KEY_PROFILES = ("work", "personal", "free")  # the profile folder of a path ref /<profile>/NAME (lower case)
KEY_REF_MAX = 64
HINT_MIN_LENGTH = 16  # a shorter value gets no hint (4 of 15 characters would say too much)
_REF_HELP = "NAME, env:NAME, keystore:NAME, dotenv:NAME or /<profile>/NAME (profile work, personal or free)"


def parse_key_ref(text: object) -> tuple[str | None, str | None, str]:
    """A key reference -> (source or None, profile or None, NAME). ValueError for anything else: an unknown source
    or profile, a NAME that is not a key name, longer than 64 characters, or shaped like a key VALUE. The message
    never repeats the text.

    * ``/<profile>/NAME`` and ``keystore:/<profile>/NAME`` -> ("keystore", profile, NAME): the OS keystore only,
      target ``KIKO/<PROFILE>/NAME`` (``profile_get``); never the environment.
    * ``NAME``, ``env:NAME``, ``keystore:NAME``, ``dotenv:NAME`` -> (source, None, NAME), as in v11."""
    from .resolver import key_name_problem  # late: resolver -> db -> keys
    if not isinstance(text, str):
        raise ValueError(f"key_ref must be text: {_REF_HELP}")
    raw = text.strip()
    profile = None
    if raw.startswith("keystore:/"):
        raw = raw[len("keystore:"):]
    if raw.startswith("/"):
        parts = raw.split("/")
        if len(parts) != 3 or parts[1].lower() not in KEY_PROFILES:
            raise ValueError(f"key_ref path must be /<profile>/NAME with profile {', '.join(KEY_PROFILES)}")
        source, profile, name = "keystore", parts[1].lower(), parts[2]
    else:
        source, sep, name = raw.partition(":")
        if not sep:
            source, name = None, raw
        elif source not in KEY_REF_SOURCES:
            raise ValueError(f"key_ref source must be one of {', '.join(KEY_REF_SOURCES)} (or none, or a path)")
    problem = key_name_problem(name) if len(name) <= KEY_REF_MAX else "name"
    if problem == "value":
        raise ValueError("key_ref looks like a key VALUE; give the NAME of the key, never the key itself")
    if problem is not None:
        raise ValueError(f"key_ref NAME must be letters, digits and _ (not starting with a digit, at most "
                         f"{KEY_REF_MAX} characters)")
    return source, profile, name


def format_key_ref(source: str | None, name: str, profile: str | None = None) -> str:
    if profile:
        return f"/{profile.lower()}/{name}"
    return f"{source}:{name}" if source else name


def ref_name(ref: object) -> str | None:
    """The NAME of a key reference, None when it is not a valid one."""
    try:
        return parse_key_ref(ref)[2]
    except ValueError:
        return None


def ref_profile(ref: object) -> str | None:
    """The profile of a path reference (``work`` / ``personal`` / ``free``), None for any other or a bad one."""
    try:
        return parse_key_ref(ref)[1]
    except ValueError:
        return None


def effective_key_ref(row: Mapping[str, object], backend_ref: object = None) -> str | None:
    """The key_ref that applies to a model row: the stored one when its NAME is the row's ``api_key_env`` (a path
    ref keeps its profile), else the backend's reference when its NAME is ``api_key_env``, else (not set, broken,
    or stale because another writer changed the name) the bare ``api_key_env`` if it is a valid NAME; None when
    there is no valid NAME at all."""
    name = row.get("api_key_env")
    for stored in (row.get("key_ref"), backend_ref):
        if isinstance(stored, str) and stored:
            try:
                source, profile, rname = parse_key_ref(stored)
                if rname == name:
                    return format_key_ref(source, rname, profile)
            except ValueError:
                pass
    if not isinstance(name, str) or name.strip().startswith(("/", "keystore:/")):
        return None
    try:
        source, _, rname = parse_key_ref(name)
    except ValueError:
        return None
    return format_key_ref(source, rname)


# ---- profile folders in the OS keystore (KIKO/<PROFILE>/NAME) --------------------------------------------------
# kikolib 0.2.1 (pinned) knows only KIKO/KIKO_IDENTITY/NAME; the profile targets are reached here through its store
# objects, until kikolib gets them itself.

def _profile_target(store: object, profile: str, name: str) -> tuple[str, Any]:
    """(kind, address) of a profile entry in one store: wcm target, keychain service, libsecret attributes, or a
    generic entry name ``<PROFILE>/<NAME>`` for the other stores (kwallet, dcop, test stores)."""
    p, n = profile.upper(), name.upper()
    if isinstance(store, keystore.WcmStore):
        return "wcm", f"KIKO/{p}/{n}"
    if isinstance(store, keystore.KeychainStore):
        return "keychain", (f"KIKO/{p}", n)
    if isinstance(store, keystore.SecretToolStore):
        return "secret-tool", ["kiko-identity", n, "profile", p]
    return "generic", f"{p}/{n}"


def _stores() -> list[Any]:
    from kikolib import factory
    if os.environ.get("KIKO_KEYSTORE_IMPL"):
        try:
            return [factory.choose(keystore.KIND)]
        except (LookupError, RuntimeError):
            return []
    return [impl for _, impl in factory.available(keystore.KIND)]


def profile_get(profile: str, name: str) -> str | None:
    """The value at ``KIKO/<PROFILE>/NAME`` in the OS keystore (first store that has it), else None. Never env."""
    if not profile:
        return None
    for store in _stores():
        if store is None:
            continue
        try:
            kind, addr = _profile_target(store, profile, name)
            if kind == "wcm":
                value = keystore._wcm_read(addr)
            elif kind == "keychain":
                value = keystore._out(keystore._run(["security", "find-generic-password", "-s", addr[0], "-a",
                                                     addr[1], "-w"]))
            elif kind == "secret-tool":
                value = keystore._out(keystore._run(["secret-tool", "lookup", *addr]))
            else:
                value = store.get(addr)
        except Exception:
            value = None
        if value:
            return value
    return None


def profile_set(profile: str, name: str, value: str) -> bool:
    """Write ``value`` to ``KIKO/<PROFILE>/NAME`` in the chosen store (as ``keystore.set_secret`` picks it)."""
    from kikolib import factory
    try:
        store = factory.choose(keystore.KIND)
    except (LookupError, RuntimeError):
        return False
    try:
        kind, addr = _profile_target(store, profile, name)
        if kind == "wcm":
            return bool(keystore._wcm_write(addr, value))
        if kind == "keychain":
            return keystore._ok(keystore._run(["security", "add-generic-password", "-s", addr[0], "-a", addr[1],
                                               "-w", value, "-U"]))
        if kind == "secret-tool":
            return keystore._ok(keystore._run(["secret-tool", "store", "--label", f"kiko {addr[3]}/{addr[1]}",
                                               *addr], stdin=value))
        return bool(store.set(addr, value))
    except Exception:
        return False


def legacy_get(name: str) -> str | None:
    """The value at the pre-v13 target ``KIKO/KIKO_IDENTITY/NAME`` (keystore only, never env)."""
    return keystore.get_secret(name, env={})


def move_legacy_key(profile: str, name: str) -> str:
    """Copy a key from the legacy target to its profile folder, locally (the value never leaves this process and is
    never shown); the legacy entry is deleted only after the copy reads back equal. Returns "moved",
    "already" (the profile entry exists), "missing" (no legacy entry) or "failed"."""
    if profile_get(profile, name):
        return "already"
    value = legacy_get(name)
    if not value:
        return "missing"
    if not profile_set(profile, name, value) or profile_get(profile, name) != value:
        return "failed"
    from kikolib import factory
    try:
        factory.choose(keystore.KIND).delete(name)
    except Exception:
        pass
    return "moved"


def path_secret(secret: Callable[[str], str | None]) -> Callable[[str], str | None]:
    """The gateway's key lookup with path references: a key name ``/<profile>/NAME`` is looked up by its full path
    (profile folder, then the legacy target; keystore only, never env); any other name goes to ``secret``."""
    def lookup(name: str) -> str | None:
        if isinstance(name, str) and name.startswith("/"):
            try:
                _, profile, rname = parse_key_ref(name)
            except ValueError:
                return None
            return profile_get(profile or "", rname) or legacy_get(rname)
        return secret(name)

    version = getattr(secret, "version", None)
    if version is not None:
        lookup.version = version  # type: ignore[attr-defined]
    return lookup


def _lookup_value(source: str | None, name: str, env_file: Mapping[str, str] | None,
                  profile: str | None = None) -> tuple[str | None, str | None]:
    """(value, where) for one reference; the value never leaves this module except as ``key_status``'s hint.
    ``where``: env / store / dotenv, or "legacy" for a path ref found only at the old keystore target."""
    if profile:
        v = profile_get(profile, name)
        if v:
            return v, "store"
        v = legacy_get(name)
        return (v, "legacy") if v else (None, None)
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
    """``{"present", "source", "hint", "no_answer", "legacy"}`` for a key reference, honouring its source.
    ``hint`` is the last 4 characters of the value when it has at least 16, else None; ``no_answer`` = the keystore
    timed out (then "not present" may be wrong); ``legacy`` = a path ref found only at the old keystore target
    (doctor ``key_legacy_target``). Never the value; nothing is logged."""
    try:
        source, profile, name = parse_key_ref(ref)
    except ValueError:
        return {"present": False, "source": None, "hint": None, "no_answer": False, "legacy": False}
    before = keystore.timeout_count()
    value, where = _lookup_value(source, name, env_file, profile)
    hint = value[-4:] if value and len(value) >= HINT_MIN_LENGTH else None
    return {"present": bool(value), "source": "store" if where == "legacy" else where, "hint": hint,
            "no_answer": not value and keystore.timeout_count() > before, "legacy": where == "legacy"}
