# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Backends (schema v13): the places kiko routes to, and the rules for them. Plain data and checks, no DB access.

docs/design/2026-11-28-backends-and-routing.md is the design; this module holds its constants (catalogue, FREE
allowlist, account vendors) and the validation the DB, the management API and the CLI share:

* a backend name is ``[a-z][a-z0-9-]{0,31}``; a name equal to a built-in provider prefix is allowed only for
  ``kind = provider`` with that ``provider_type`` (so ``nvidia/x`` means the same before and after v13);
* ``base_url``: https for remote kinds, http only to loopback (``local_proxy`` / ``cli_gateway``); fixed for
  ``provider`` kinds whose base kiko fixes;
* key rules (M4): a path ref ``/<profile>/NAME`` must name the backend's profile (``key_profile_mismatch``); a
  backend with a profile and ``allow_env_keys = 0`` accepts only the path form (``key_source_not_allowed``);
* ``confidential_ok = 0`` (the provider may log or train on the data) never goes with profile WORK
  (``not_confidential``);
* ``config_dir`` (M5) is NULL or exactly ``<kiko home>/sessions/<backend>`` (``config_dir_not_allowed``).

A refused value raises ``BackendRuleError`` (a ValueError with a machine ``code``); the message never holds a key
value.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import providers as ptable

NAME = re.compile(r"[a-z][a-z0-9-]{0,31}\Z")
KINDS = ("provider", "openai_compat", "local_proxy", "cli_gateway")
LAUNCHERS = ("cgw",)  # P1; opencode / custom are P3
PROFILES = ("WORK", "PERSONAL", "FREE")
STATUSES = ("ok", "down", "starting", "auth_failed")
LOOPBACK = ("127.0.0.1", "localhost", "::1")

# FREE by default after the migration: only these built-in providers (and the prefixes that stand for them).
FREE_ALLOWLIST = frozenset({"nvidia", "groq", "gemini", "openrouter", "nvidia_nim", "google"})
REVIEWER = ("REVIEWER", "kiko-reviewer", "reviewer of the work (free providers, used explicitly)")

# Account vendors (sec. 2.1): the backends of one vendor are its accounts; these aliases and classes follow the
# active account (settings key account.active.<vendor>). Code constants in P1.
ACCOUNT_ALIASES: dict[str, tuple[str, ...]] = {"anthropic": ("haiku", "sonnet", "opus")}
ACCOUNT_CLASSES: dict[str, tuple[str, ...]] = {"anthropic": ("HAIKU", "SONNET", "OPUS")}
VENDORS = tuple(ACCOUNT_ALIASES)
ACTIVE_KEY = "account.active.{vendor}"

CGW_PORT = 4100
CLAUDE_COMP = "claude-comp"
CLAUDE_PERSONAL = "claude-personal"
SESSIONS_DIR = "sessions"

# The defaults kiko offers (sec. 1.0). claude-comp is made by the migration from today's cgw rows; the others are
# added on request ("from catalogue"). key_ref values are references, never values.
CATALOGUE: dict[str, dict[str, Any]] = {
    "nvidia": {"kind": "provider", "provider_type": "nvidia", "key_ref": "/free/NVIDIA_API_KEY", "profile": "FREE"},
    "gemini": {"kind": "provider", "provider_type": "gemini", "key_ref": "/free/GEMINI_API_KEY", "profile": "FREE"},
    "groq": {"kind": "provider", "provider_type": "groq", "key_ref": "/free/GROQ_API_KEY", "profile": "FREE"},
    "openai": {"kind": "provider", "provider_type": "openai", "key_ref": "OPENAI_API_KEY", "profile": None,
               "allow_env_keys": 1},
    "openrouter": {"kind": "provider", "provider_type": "openrouter", "key_ref": "/free/OPENROUTER_API_KEY",
                   "profile": "FREE"},
    "opencode": {"kind": "openai_compat", "base_url": "https://opencode.ai/inference/openai/v1",
                 "key_ref": "/free/OPENCODE_API_KEY", "profile": "FREE", "confidential_ok": 0},
    CLAUDE_COMP: {"kind": "cli_gateway", "base_url": f"http://127.0.0.1:{CGW_PORT}/v1", "managed": 1,
                  "launcher": "cgw", "port": CGW_PORT, "autostart": 1, "key_ref": "env:CGW_TOKEN",
                  "allow_env_keys": 1, "vendor": "anthropic", "profile": "WORK"},
    CLAUDE_PERSONAL: {"kind": "cli_gateway", "base_url": "http://127.0.0.1:4101/v1", "managed": 1, "launcher": "cgw",
                      "port": 4101, "autostart": 1, "key_ref": "env:CGW_TOKEN_CLAUDE_PERSONAL", "allow_env_keys": 1,
                      "vendor": "anthropic", "profile": "PERSONAL", "config_dir": "sessions", "enabled": 0,
                      "note": "log in first: claude-personal auth login, then enable"},
}

# Columns of the backends table that a create / update may set (status columns are written by the supervisor).
FIELDS = ("kind", "provider_type", "base_url", "quirks", "managed", "launcher", "port", "config_dir", "autostart",
          "auth", "key_ref", "allow_env_keys", "confidential_ok", "vendor", "profile", "enabled", "sort", "note")
BOOL_FIELDS = ("managed", "autostart", "allow_env_keys", "confidential_ok", "enabled")


class BackendRuleError(ValueError):
    """A refused backend / model value; ``code`` is the API error code (400 unless the caller says otherwise)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def host_of(url: str | None) -> str:
    try:
        return (urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""


def is_loopback_url(url: str | None) -> bool:
    return host_of(url) in LOOPBACK


def is_cgw_row(provider: Any, api_base: Any) -> bool:
    """A row made by ``kiko_chain --init``: provider ``cgw/<alias>`` on a loopback base (the Claude CLI gateway)."""
    prefix = str(provider or "").partition("/")[0].strip().lower()
    return prefix == "cgw" and "/" in str(provider or "") and is_loopback_url(api_base)


def port_of(url: str | None, default: int | None = None) -> int | None:
    try:
        return urlsplit(str(url or "")).port or default
    except ValueError:
        return default


def slug_name(prefix: str, host: str, taken: set[str]) -> str:
    """A free backend name ``<prefix>-<host slug>`` (``custom-llm-example-org``), unique among ``taken``."""
    slug = re.sub(r"[^a-z0-9]+", "-", host.lower()).strip("-") or "host"
    base = f"{prefix}-{slug}"[:32].rstrip("-")
    name, n = base, 2
    while name in taken:
        tail = f"-{n}"
        name = base[:32 - len(tail)].rstrip("-") + tail
        n += 1
    return name


def builtin(prefix: str) -> str | None:
    """The canonical built-in provider a prefix stands for (``google`` -> ``gemini``), else None."""
    return ptable.prefix_table().get((prefix or "").strip().lower())


def default_quirks(kind: str, provider_type: str | None) -> str:
    if kind == "provider" and provider_type in ptable.PROVIDERS:
        return str(ptable.PROVIDERS[provider_type].get("quirks") or provider_type)
    return "custom"


def sessions_dir(home: str | os.PathLike[str], name: str) -> Path:
    return Path(home) / SESSIONS_DIR / name


def _same_path(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> bool:
    norm = lambda p: os.path.normcase(os.path.normpath(os.path.abspath(str(p))))  # noqa: E731
    return norm(a) == norm(b)


def check_config_dir(name: str, value: Any, home: str | os.PathLike[str] | None) -> str | None:
    """M5: None (the CLI's default folder) or exactly ``<home>/sessions/<name>``; the text "sessions" (or "default")
    means that folder. Returns the value to store; BackendRuleError otherwise."""
    if value in (None, ""):
        return None
    if home is None:
        raise BackendRuleError("config_dir_not_allowed", "config_dir needs a kiko home (none is known here)")
    want = sessions_dir(home, name)
    if isinstance(value, str) and value.strip().lower() in (SESSIONS_DIR, "default"):
        return str(want)
    if not isinstance(value, str) or not _same_path(value, want):
        raise BackendRuleError("config_dir_not_allowed", f"config_dir must be empty (the CLI's default folder) or "
                                                         f"exactly {want}")
    return str(want)


def check_key_for_backend(ref: Any, profile: str | None, allow_env_keys: Any) -> None:
    """M4 for one key reference against a backend's profile and env-key switch (no-op for None)."""
    if ref in (None, ""):
        return
    from .keys import parse_key_ref  # late: keys imports resolver lazily
    try:
        _, ref_profile, _ = parse_key_ref(ref)
    except ValueError as e:
        raise BackendRuleError("bad_key_ref", str(e)) from None
    if ref_profile is not None and (profile or "").upper() != ref_profile.upper():
        raise BackendRuleError("key_profile_mismatch", f"the key path names profile {ref_profile}, the backend is "
                                                       f"{profile or 'without a profile'}")
    if profile and not allow_env_keys and ref_profile is None:
        raise BackendRuleError("key_source_not_allowed", f"a {profile} backend accepts only a keystore path "
                                                         f"/{profile.lower()}/NAME (allow_env_keys is off)")


def normalise(name: str, fields: Mapping[str, Any], current: Mapping[str, Any] | None = None,
              home: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Validate a create (``current`` None) or a partial update and return the full row to store.
    BackendRuleError for a bad value."""
    from .resolver import MappingError, check_api_base  # late: resolver imports db, db imports this lazily
    if not isinstance(name, str) or not NAME.match(name):
        raise BackendRuleError("bad_name", "backend name must be lower case letters, digits or '-' (1 to 32), "
                                           "starting with a letter")
    unknown = [k for k in fields if k not in FIELDS]
    if unknown:
        raise BackendRuleError("bad_request", f"unknown backend field {', '.join(sorted(unknown))}")
    row: dict[str, Any] = dict(current or {})
    row.update(fields)
    row["name"] = name
    kind = row.get("kind")
    if kind not in KINDS:
        raise BackendRuleError("bad_kind", f"kind must be one of {', '.join(KINDS)}")
    for f in BOOL_FIELDS:
        if f in row and row[f] is not None:
            if not isinstance(row[f], (bool, int)) or int(row[f]) not in (0, 1):
                raise BackendRuleError("bad_request", f"{f} must be true or false")
            row[f] = int(row[f])
    row.setdefault("managed", 0)
    row.setdefault("autostart", 0)
    row.setdefault("allow_env_keys", 0)
    row.setdefault("confidential_ok", 1)
    row.setdefault("enabled", 1)
    if row.get("confidential_ok") is None:
        row["confidential_ok"] = 1
    canonical = builtin(name)
    if kind == "provider":
        ptype = builtin(str(row.get("provider_type") or name))
        if ptype is None:
            raise BackendRuleError("bad_provider", f"provider_type must be a built-in provider "
                                                   f"({', '.join(ptable.PROVIDERS)})")
        if canonical is not None and canonical != ptype:
            raise BackendRuleError("bad_name", f"the name {name} is the built-in provider {canonical}; use it only "
                                               f"for that provider")
        row["provider_type"] = ptype
        default = str(ptable.PROVIDERS[ptype].get("base_url") or "")
        base = str(row.get("base_url") or "").strip()
        if ptype in ptable.BASE_OVERRIDABLE:
            base = base or default
            if not base:
                raise BackendRuleError("bad_url", f"provider {ptype} needs a base_url")
        else:
            from .resolver import _host_provider
            try:
                same_host = bool(base) and _host_provider(base) == ptype
            except ValueError:  # includes MappingError
                same_host = False
            if base and base.rstrip("/") != default.rstrip("/") and not same_host:
                raise BackendRuleError("bad_url", f"kiko fixes the base of {ptype}; leave base_url empty")
            base = base or default
        row["base_url"] = base
    else:
        if canonical is not None:
            raise BackendRuleError("bad_name", f"the name {name} is a built-in provider; use kind provider")
        row["provider_type"] = None
        base = str(row.get("base_url") or "").strip()
        if not base:
            raise BackendRuleError("bad_url", "base_url is required")
        loop = is_loopback_url(base)
        if kind == "openai_compat" and (loop or not base.lower().startswith("https://")):
            raise BackendRuleError("bad_url", "an openai_compat backend needs an https URL (use local_proxy for "
                                              "loopback)")
        if kind in ("local_proxy", "cli_gateway") and not loop:
            raise BackendRuleError("bad_url", f"a {kind} backend must be on loopback (127.0.0.1)")
        row["base_url"] = base
    try:
        check_api_base(row["base_url"])
    except ValueError as e:  # includes MappingError
        raise BackendRuleError("bad_url", str(e)) from None
    row["quirks"] = row.get("quirks") or default_quirks(kind, row.get("provider_type"))
    if row["quirks"] != "custom":
        from .providers import quirks as pquirks
        if row["quirks"] not in pquirks.QUIRKS:
            raise BackendRuleError("bad_request", f"unknown quirk set {row['quirks']}")
    if row.get("managed"):
        if kind != "cli_gateway":
            raise BackendRuleError("bad_launcher", "only a cli_gateway backend can be managed")
        if row.get("launcher") not in LAUNCHERS:
            raise BackendRuleError("bad_launcher", f"launcher must be one of {', '.join(LAUNCHERS)}")
        port = row.get("port")
        if port is None:
            port = port_of(base)
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
            raise BackendRuleError("bad_port", "port must be a number from 1024 to 65535")
        if port_of(base) != port:
            raise BackendRuleError("bad_port", "port must be the port of base_url")
        row["port"] = port
    else:
        row["launcher"], row["autostart"] = None, 0
        if row.get("port") is not None and not isinstance(row.get("port"), int):
            raise BackendRuleError("bad_port", "port must be a number")
    row["config_dir"] = check_config_dir(name, row.get("config_dir"), home) if (
        current is None or "config_dir" in fields) else row.get("config_dir")
    if row.get("config_dir") and kind != "cli_gateway":
        raise BackendRuleError("config_dir_not_allowed", "only a cli_gateway backend has a config folder")
    profile = row.get("profile")
    if profile in ("", None):
        profile = None
    elif not isinstance(profile, str) or profile.upper() not in PROFILES:
        raise BackendRuleError("bad_profile", f"profile must be one of {', '.join(PROFILES)} (or empty)")
    else:
        profile = profile.upper()
    row["profile"] = profile
    if profile == "WORK" and not row["confidential_ok"]:
        raise BackendRuleError("not_confidential", "a backend that may log or train on data (confidential_ok off) "
                                                   "cannot have profile WORK")
    vendor = row.get("vendor")
    if vendor in ("", None):
        row["vendor"] = None
    elif vendor not in VENDORS or kind != "cli_gateway":
        raise BackendRuleError("bad_vendor", f"vendor must be one of {', '.join(VENDORS)} on a cli_gateway backend")
    auth = row.get("auth") or ("key_ref" if row.get("key_ref") else "none")
    if auth not in ("none", "key_ref"):
        raise BackendRuleError("bad_request", "auth must be none or key_ref")
    row["auth"] = auth
    if auth == "none":
        row["key_ref"] = None
    elif row.get("key_ref"):
        from .keys import format_key_ref, parse_key_ref
        try:
            src, prof, kname = parse_key_ref(row["key_ref"])
        except ValueError as e:
            raise BackendRuleError("bad_key_ref", str(e)) from None
        row["key_ref"] = format_key_ref(src, kname, prof)
        check_key_for_backend(row["key_ref"], profile, row.get("allow_env_keys"))
    note = row.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 500 or any(ord(c) < 32 for c in note)):
        raise BackendRuleError("bad_request", "note must be one line of at most 500 characters")
    sort = row.get("sort")
    if sort is not None and (isinstance(sort, bool) or not isinstance(sort, int)):
        raise BackendRuleError("bad_request", "sort must be a number")
    return row


def catalogue_fields(name: str) -> dict[str, Any]:
    """The catalogue defaults of ``name`` (a copy); BackendRuleError when it is not in the catalogue."""
    entry = CATALOGUE.get(name)
    if entry is None:
        raise BackendRuleError("not_in_catalogue", f"{name} is not in the catalogue ({', '.join(CATALOGUE)})")
    return dict(entry)


def legacy_columns(backend: Mapping[str, Any], upstream: str) -> tuple[str, str | None]:
    """(provider, api_base) written into the legacy model columns, so kiko v12, kiko-full and the old CLI route the
    row the same way: ``<provider_type>/<upstream>`` for a built-in provider (its own base only where the provider
    takes one), else the valid LiteLLM string ``openai/<upstream>`` + the backend's base."""
    if backend.get("kind") == "provider":
        ptype = str(backend.get("provider_type"))
        base = str(backend.get("base_url") or "") or None
        return f"{ptype}/{upstream}", (base if ptype in ptable.BASE_OVERRIDABLE else None)
    return f"openai/{upstream}", str(backend.get("base_url") or "")


def full_id(backend: str | None, upstream: str | None) -> str | None:
    return f"{backend}/{upstream}" if backend and upstream else None
