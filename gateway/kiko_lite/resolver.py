# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus, claude-opus-5-5
# AI models: claude-opus-5-5
"""DB-backed model resolution, billing writer and monthly cap for kiko-lite.

* ``map_row``      kiko-full ``models`` row (LiteLLM style provider string) -> kiko-lite provider table entry
* ``Catalog``      short-TTL cached snapshot of models / aliases / settings (CLI edits reach a running server)
* ``DBResolver``   ``ModelResolver`` (v13): alias -> full id ``<backend>/<upstream>`` -> globs, class routing, direct
* ``DBProviders``  provider table for ``build_app``: the static ``PROVIDERS`` plus one entry per DB row, so the
                   API key NAME of each row (``api_key_env``) is what the gateway looks up
* ``BillingWriter`` the ``on_result`` hook: one ``billing`` row per request (failures too, cost 0)
* ``cap_gate``     the ``gate`` hook: monthly spending cap
"""

from __future__ import annotations

import dataclasses
import fnmatch
import json
import logging
import os
import queue
import re
import threading
import time
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from kikolib import config as kconfig
from . import app as lite
from . import prices
from . import backends as B
from . import providers as ptable
from .db import DEFAULT_CLASSES, Database, check_timeout, now_iso
from .health import HealthProber

logger = logging.getLogger("kiko_lite.resolver")

TTL = 2.0
_KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")  # NOSONAR ASCII on purpose: Python's \w and \d also match non-ASCII letters and digits
# Start of well-known API key formats: a "name" that begins like this is a key VALUE.
_KEY_PREFIXES = ("gsk_", "AIza", "sk-", "sk_", "nvapi-", "xai-", "pplx-", "hf_", "ghp_", "AKIA")
HIDDEN = "<invalid name, value hidden>"
# provider-string prefixes (LiteLLM style, plus kiko-lite's own names) -> kiko-lite provider
# Derived from providers.PROVIDERS + ALIASES: there is no second hand-kept list.
_PREFIX = ptable.prefix_table()
# "anthropic/" stays unsupported on purpose (Anthropic upstream is not used): like any unknown prefix it is refused
# unless the row has its own https api_base (custom endpoint). "openrouter/" is a built-in provider again (v13).
_LOCAL = ("localhost", "127.0.0.1", "::1")


class MappingError(ValueError):
    """A models row that cannot be turned into a provider entry (the text never holds a secret)."""


def key_name_problem(name: str | None) -> str | None:
    """Why ``name`` is not a key NAME: None = it is one, "value" = it looks like a key VALUE, "name" = just
    not a valid name (empty, spaces, ...).

    Deliberately conservative (a real name that fails is merely refused, a real key that passes is a leak).
    A name is letters, digits and ``_``, not starting with a digit (upper or lower case: ``gemini_api_key`` is
    fine). It looks like a value when it starts like a known key format (``_KEY_PREFIXES``: gsk_, AIza, sk-,
    nvapi-, ...) AND is at least 20 characters long AND the part after the prefix looks like a token: it has a
    digit, or mixed case, or no ``_`` at all (so ``hf_token``, ``sk_api_key``, ``gsk_name``, ``ghp_x`` are
    names, while ``gsk_`` + 52 letters/digits is a value), or is a long (>= 32) string with a digit and almost no ``_`` (fewer than one per 8
    characters; real names such as ``KIKO_MY_ALIAS_API_KEY`` have many), or is a longer (>= 24) string that is
    not even name-shaped.
    """
    if not name:
        return "name"
    if name.startswith(_KEY_PREFIXES) and len(name) >= 20:
        tail = name[next(len(p) for p in _KEY_PREFIXES if name.startswith(p)):]
        if any(c.isdigit() for c in tail) or (tail != tail.lower() and tail != tail.upper()) or "_" not in tail:
            return "value"
    if len(name) >= 32 and any(c.isdigit() for c in name) and name.count("_") * 8 < len(name):
        return "value"
    if _KEY_NAME.match(name) is None:
        return "value" if len(name) >= 24 else "name"
    return None


def valid_key_name(name: str | None) -> bool:
    return key_name_problem(name) is None


def check_api_base(api_base: str) -> None:
    """ValueError unless ``api_base`` is a plain https URL (http only to localhost): no credentials, query or
    fragment. Every API base that is stored (provider default or model override) goes through here, because
    kiko-full (LiteLLM) honours the ``models.api_base`` column for every provider."""
    api_base = (api_base or "").strip()
    if any(c.isspace() or ord(c) < 32 for c in api_base):
        raise MappingError("api_base must be a plain URL (no spaces)")
    _generic_entry(api_base)  # https / localhost rule, no credentials (MappingError is a ValueError)
    u = _split(api_base)
    if u.query or u.fragment:
        raise MappingError("api_base must be a plain URL without query or fragment")


def check_provider(api_base: str, api_key_env: str) -> None:
    """ValueError unless ``api_base`` is a plain URL (``check_api_base``) and ``api_key_env`` a key NAME."""
    if not valid_key_name(api_key_env):
        raise ValueError("API key name must be an environment variable name (letters, digits, underscore), "
                         "not the key itself")
    check_api_base(api_base)


def custom_provider_names(db: Database) -> frozenset[str]:
    """Names in the ``providers`` table that kiko-lite does not know itself (served as custom endpoints)."""
    return frozenset(p["name"] for p in db.list_providers() if p["name"] not in _PREFIX)


def custom_names_in(con: Any) -> frozenset[str]:
    """``custom_provider_names`` inside an open connection (the v13 migration and ``_upsert_in``)."""
    return frozenset(r[0] for r in con.execute("SELECT name FROM providers") if r[0] not in _PREFIX)


def show_name(name: str | None) -> str:
    """The name for printing; anything that is not a valid name is never shown."""
    return name if name and valid_key_name(name) else HIDDEN


@dataclass(frozen=True)
class Mapped:
    provider: str  # canonical kiko-lite provider (nvidia, groq, dashscope, openai, gemini, or "custom")
    model_id: str
    entry: dict[str, Any] = field(repr=False)


def _split(api_base: str):
    try:
        u = urlsplit(api_base)
        u.port  # noqa: B018  (raises ValueError for a bad port)
        return u
    except ValueError as e:  # e.g. "https://[::1": one bad row must not break the snapshot or add-model
        raise MappingError("api_base is not a valid URL") from e


# A bare model id (no "provider/") is OpenAI only when it looks like an OpenAI model, as LiteLLM decides
# (litellm_core_utils/get_llm_provider_logic.py: open_ai_chat_completion_models, "ft:gpt-*", gpt-image).
_OPENAI_BARE = ("gpt-", "chatgpt-", "ft:gpt", "text-embedding-", "text-davinci", "text-moderation", "omni-moderation",
                "davinci", "babbage", "dall-e", "whisper-", "tts-", "codex-")


def _looks_openai(model: str) -> bool:
    m = model.lower()
    return m.startswith(_OPENAI_BARE) or re.match(r"o\d", m) is not None


def _host_provider(api_base: str) -> str | None:
    host = (_split(api_base).hostname or "").lower()
    if host == "integrate.api.nvidia.com":
        return "nvidia"
    if host == "api.groq.com":
        return "groq"
    if host.startswith("dashscope"):
        return "dashscope"
    if host == "api.openai.com":
        return "openai"
    if host == ptable.GEMINI_NATIVE_HOST:
        return "gemini"
    if host == "api.deepseek.com":
        return "deepseek"
    if host == "api.x.ai":
        return "xai"
    if host == "api.mistral.ai":
        return "mistral"
    if host.endswith((".openai.azure.com", ".services.ai.azure.com")):
        return "azure"
    return None


def _generic_entry(api_base: str) -> dict[str, Any]:
    u = _split(api_base)
    host = (u.hostname or "").lower()
    if u.username or u.password or not host:
        raise MappingError("api_base must be a plain URL without credentials")
    if u.scheme != "https" and not (u.scheme == "http" and host in _LOCAL):
        raise MappingError("api_base must be https (http only to localhost)")
    return {"base_url": api_base.rstrip("/"), "kind": "openai", "key_names": [], "auth": "bearer", "flags": {}}


def map_row(row: Mapping[str, Any], custom: Collection[str] = ()) -> Mapped:
    """Row (provider, api_base, api_key_env) -> ``Mapped``; raises ``MappingError`` when it cannot be served.

    ``custom``: names of the providers table that kiko-lite does not know itself. A row ``acme/m1`` whose prefix is
    one of them (and that has an api_base) is a custom OpenAI-compatible endpoint that is sent the bare id ``m1``.
    Any other unknown prefix keeps the old rule (the whole text is the model id)."""
    provider = str(row.get("provider") or "").strip()
    api_base = str(row.get("api_base") or "").strip()
    prefix, sep, rest = provider.partition("/")
    unknown = False
    if sep and prefix.lower() in _PREFIX:
        canonical, model_id = _PREFIX[prefix.lower()], rest
    elif sep and prefix.lower() in custom and api_base:
        canonical, model_id, unknown = "openai", rest, True
    elif sep:
        # Unknown LiteLLM prefix (anthropic/, ...): NEVER OpenAI, or its key would go to
        # api.openai.com. Only a row with its own api_base can be served (custom OpenAI-compatible endpoint).
        if not api_base:
            raise MappingError(f"provider prefix '{prefix}/' is not supported and the row has no api_base; "
                               "refused (it would be sent to OpenAI)")
        canonical, model_id, unknown = "openai", provider, True
    else:
        canonical, model_id = "openai", provider  # LiteLLM: a bare id such as "gpt-4o" is OpenAI
        if not api_base:
            keyname = str(row.get("api_key_env") or "")
            if provider and not _looks_openai(provider):
                raise MappingError(f"model id '{provider}' is not a known OpenAI model; use a provider prefix "
                                   "(e.g. mistral/...) or give an api_base; refused (it would be sent to OpenAI)")
            if keyname and "openai" not in keyname.lower():
                raise MappingError("a bare OpenAI model id may only use an OpenAI key name (e.g. OPENAI_API_KEY); "
                                   "refused (that key would be sent to OpenAI)")
    if not model_id:
        raise MappingError("provider has no model id")
    if canonical == "openai" and (api_base or unknown):
        generic = _generic_entry(api_base)  # validates the URL (https, or http to localhost)
        host_hit = _host_provider(api_base)
        if host_hit is None:
            entry, canonical = generic, "custom"
        elif host_hit == "gemini":  # the Gemini API host serves chat completions only under /v1beta/openai
            canonical, entry = "gemini", dict(ptable.normalize_entry({**ptable.PROVIDERS["gemini"], "kind": "gemini",
                                                                       "base_url": generic["base_url"]}))
        else:  # known host: that provider's quirks, but the row's own base URL (e.g. dashscope mainland)
            canonical, entry = host_hit, {**ptable.PROVIDERS[host_hit], "base_url": generic["base_url"]}
    elif canonical in ptable.BASE_OVERRIDABLE:  # azure and the local servers: the row's base, else the default
        base = api_base or str(ptable.PROVIDERS[canonical]["base_url"])
        if not base:
            raise MappingError(f"provider {canonical} needs an api_base (e.g. https://RESOURCE.openai.azure.com/openai/v1)")
        entry = {**ptable.PROVIDERS[canonical], "base_url": _generic_entry(base)["base_url"]}
    else:
        entry = dict(ptable.PROVIDERS[canonical])
    if canonical == "openai" and _split(entry["base_url"]).hostname != "api.openai.com":
        raise MappingError("internal: openai provider with a non-OpenAI base URL")  # key-leak guard
    name = str(row.get("api_key_env") or "")
    entry["key_names"] = [name] if valid_key_name(name) else []
    thinking = str(row.get("thinking") or "")
    if thinking in ("on", "off", "off-prompt") and entry.get("kind", "openai") == "openai":
        entry["flags"] = {**(entry.get("flags") or {}), "thinking": thinking}  # copy: never edit the shared table
    if row.get("toolshim") == "on":  # tool calls written as text become real ones (kiko_lite.toolshim)
        entry["flags"] = {**(entry.get("flags") or {}), "toolshim": True}
    try:
        timeout = check_timeout(row.get("timeout"))  # per-model upstream timeout (seconds), None = the global one
    except ValueError:
        timeout = None  # a hand-edited bad value in the DB: the global timeout
    if timeout is not None:
        entry["flags"] = {**(entry.get("flags") or {}), "timeout": timeout}  # every kind of upstream
    return Mapped(canonical, model_id, entry)


@dataclass(frozen=True)
class ModelInfo:
    row: dict[str, Any]
    pname: str  # key in the provider table handed to the gateway
    mapped: Mapped | None
    error: str | None
    backend: dict[str, Any] | None = None  # the v13 backend row (None: a legacy row without one)

    @property
    def profile(self) -> str | None:
        return (self.backend or {}).get("profile")

    @property
    def confidential(self) -> bool:
        """``confidential_ok`` of the row, else of its backend (default yes)."""
        own = self.row.get("confidential_ok")
        if own is not None:
            return bool(own)
        b = self.backend
        return True if b is None or b.get("confidential_ok") is None else bool(b.get("confidential_ok"))

    @property
    def full_id(self) -> str | None:
        return B.full_id(self.row.get("backend") if self.backend else None, self.row.get("upstream_model"))

    def live(self) -> bool:
        """Enabled, mappable, and its backend (if any) enabled."""
        return bool(self.mapped and self.row["enabled"] and (self.backend is None or self.backend.get("enabled")))


def has_role(info: "ModelInfo", cls: str) -> bool:
    """True when the model serves class ``cls``: any of its roles (``roles``, primary first), or its ``model_class``
    for a row read without roles."""
    return cls in info.row.get("roles", (info.row["model_class"],))


_RANK = {"ok": 0, "unknown": 1}


@dataclass
class Snapshot:
    aliases: list[tuple[str, str]]
    settings: dict[str, str]
    models: list[ModelInfo]
    by_alias: dict[str, ModelInfo]
    by_pname: dict[str, ModelInfo]
    classes: tuple[tuple[str, str], ...] = tuple((n, k) for n, k, _, _ in DEFAULT_CLASSES)  # (name, keyword)
    backends: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_lower: dict[str, ModelInfo] = field(default_factory=dict)  # alias.strip().lower() -> first row
    by_full: dict[str, list[ModelInfo]] = field(default_factory=dict)  # "<backend>/<upstream>" -> rows

    def active(self, vendor: str) -> str | None:
        return self.settings.get(B.ACTIVE_KEY.format(vendor=vendor)) or None

    def account_ok(self, m: ModelInfo) -> bool:
        """For a vendor's rows (its backends are its accounts) only the active account is an automatic candidate."""
        vendor = (m.backend or {}).get("vendor")
        if not vendor:
            return True
        active = self.active(vendor)
        return active is None or active == m.backend.get("name")  # type: ignore[union-attr]

    def ranked(self, cls: str) -> list[ModelInfo]:
        """Automatic candidates of a class, best first (sec. 2.2): enabled, mappable, backend enabled, only the
        active account of a vendor; a row of a ``down`` backend goes to the end; then ok, unknown, error; priority,
        id. FREE rows are candidates only for REVIEWER or when no other profile has one (a pure FREE setup keeps
        working); the chain keeps only rows of the best candidate's profile, and a WORK chain only confidential
        rows."""
        hits = [m for m in self.models if m.live() and has_role(m, cls) and self.account_ok(m)
                and not (m.profile == "WORK" and not m.confidential)]
        hits.sort(key=lambda m: (int((m.backend or {}).get("status") == "down"), _RANK.get(m.row["status"], 2),
                                 m.row["priority"], m.row["id"]))
        if cls != B.REVIEWER[0] and any(m.profile != "FREE" for m in hits):
            hits = [m for m in hits if m.profile != "FREE"]  # no automatic fallback into FREE (used explicitly)
        if not hits:
            return []
        profile = hits[0].profile
        return [m for m in hits if m.profile == profile]

    def best(self, cls: str) -> ModelInfo | None:
        """The first automatic candidate of a class whose status is ok or unknown (see ``ranked``)."""
        return next((m for m in self.ranked(cls) if m.row["status"] in ("ok", "unknown")), None)


class Catalog:
    """Snapshot of the DB, rebuilt at most every ``ttl`` seconds (a DB error keeps the last good snapshot)."""

    def __init__(self, db: Database, ttl: float = TTL, clock: Callable[[], float] = time.monotonic, *,
                 config_env: Mapping[str, str] | None = None) -> None:
        self.db, self.ttl, self._clock = db, ttl, clock
        # None: kiko.toml of the process config dir (KIKO_CONFIG_DIR / ~/.kiko); a mapping: that config dir only
        # (kiko_runtime_lib passes {"KIKO_CONFIG_DIR": <home>} so two homes in one process never mix)
        self.config_env = config_env
        self._snap: Snapshot | None = None
        self._expires = 0.0
        self._lock = threading.Lock()

    def invalidate(self) -> None:
        with self._lock:
            self._expires = 0.0

    def snapshot(self) -> Snapshot:
        with self._lock:
            if self._snap is not None and self._clock() < self._expires:
                return self._snap
            try:
                self._snap = self._load()
            except Exception:
                if self._snap is None:
                    raise
                logger.exception("DB read failed, using the previous snapshot")
            self._expires = self._clock() + self.ttl
            return self._snap

    def toml(self) -> dict[str, Any] | None:
        """The parsed kiko.toml of this catalog's config dir; None = the process one (read by kikolib itself)."""
        return None if self.config_env is None else kconfig.load_config(self.config_env)

    def _load(self) -> Snapshot:
        from .keys import effective_key_ref, ref_profile  # late: keys imports resolver lazily
        infos = []
        seen: dict[str, str] = {}
        custom = custom_provider_names(self.db)
        backends = {b["name"]: b for b in self.db.list_backends()}
        for row in self.db.models():
            pname = f"db/{row['alias'].strip().lower()}"  # the provider table lower-cases names
            b = backends.get(row.get("backend") or "")
            try:
                if pname in seen:
                    raise MappingError(f"alias differs only in case from '{seen[pname]}'")
                seen[pname] = row["alias"]
                mapped, err = map_row(row, custom), None
                ref = effective_key_ref(row, b.get("key_ref") if b else None)
                if ref is not None and ref_profile(ref):  # a path ref: the gateway looks it up by its full path
                    mapped = Mapped(mapped.provider, mapped.model_id, {**mapped.entry, "key_names": [ref]})
            except MappingError as e:
                mapped, err = None, str(e)
            infos.append(ModelInfo(row, pname, mapped, err, b))
        by_pname: dict[str, ModelInfo] = {}
        by_lower: dict[str, ModelInfo] = {}
        by_full: dict[str, list[ModelInfo]] = {}
        for i in infos:  # first row wins, in the same order as the collision check above
            by_pname.setdefault(i.pname, i)
            by_lower.setdefault(i.row["alias"].strip().lower(), i)
            if i.full_id:
                by_full.setdefault(i.full_id, []).append(i)
        classes = tuple((c["name"], c["keyword"]) for c in self.db.classes())
        return Snapshot(self.db.aliases(), (kconfig.overlay_settings(self.db.settings()) if self.config_env is None
                         else kconfig.overlay_settings(self.db.settings(), self.toml())), infos,
                        {i.row["alias"]: i for i in infos}, by_pname, classes, backends, by_lower, by_full)


class DBProviders(Mapping[str, Mapping[str, Any]]):
    """Provider table: static ``PROVIDERS`` plus a ``db/<alias>`` entry per mappable DB row."""

    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog

    def __getitem__(self, key: str) -> Mapping[str, Any]:
        info = self.catalog.snapshot().by_pname.get(key)
        if info is not None and info.mapped is not None:
            return info.mapped.entry
        return ptable.PROVIDERS[key]

    def __iter__(self) -> Iterator[str]:
        snap = self.catalog.snapshot()
        yield from ptable.PROVIDERS
        yield from (i.pname for i in snap.models if i.mapped)

    def __len__(self) -> int:
        return sum(1 for _ in self)


def _err(status: int, code: str, text: str) -> lite.HTTPError:
    """A routing error in both shapes the fronts translate (``code: text`` in the message)."""
    kind = {404: "not_found_error", 409: "invalid_request_error", 503: "api_error"}.get(status, "api_error")
    return lite.HTTPError(status, kind, f"{code}: {text}"[:300])


class DBResolver:
    """``ModelResolver`` over the DB (schema v13, docs/design/2026-11-28-backends-and-routing.md sec. 2), first hit
    wins:

    1. alias (exact, then case-insensitive); an account alias (``backends.ACCOUNT_ALIASES``) on a vendor backend
       follows ``account.active.<vendor>`` (the row with the same upstream on that backend, else 404
       ``model_not_on_active_account``);
    2. full id ``<backend>/<upstream>`` when the first part is a known backend: that backend only, never falling
       through (a built-in provider backend keeps the static ``provider/model`` form of its own provider); full ids
       ignore the account switch and the profile rules (an explicit choice);
    3. legacy: alias globs, class keywords (automatic routing: profile-pure chains, ``Snapshot.ranked``), the static
       direct ``provider/model`` form. ``ANTHROPIC_DEFAULT_<CLASS>_MODEL`` is no longer read (doctor
       ``env_default_ignored``)."""

    def __init__(self, catalog: Catalog, env: Mapping[str, str] | None = None) -> None:
        self.catalog = catalog
        self.env = os.environ if env is None else env  # kept for callers; v13 reads no routing variable from it

    @staticmethod
    def _target(info: ModelInfo) -> tuple[str, str]:
        assert info.mapped is not None
        return info.pname, info.mapped.model_id

    def _alias(self, snap: Snapshot, info: ModelInfo) -> list[tuple[str, str]]:
        if not (info.mapped and info.row["enabled"]):
            return []
        b = info.backend
        if b is not None and not b.get("enabled"):
            raise _err(409, "backend_disabled", f"backend {b['name']} is disabled")
        vendor = (b or {}).get("vendor")
        if vendor and info.row["alias"].strip().lower() in B.ACCOUNT_ALIASES.get(vendor, ()):
            active = snap.active(vendor)
            if active and active != b["name"]:  # type: ignore[index]
                ab = snap.backends.get(active)
                if ab is None or not ab.get("enabled"):
                    raise _err(409, "backend_disabled", f"the active {vendor} account {active} is disabled")
                hits = [m for m in snap.models if m.backend is not None and m.backend["name"] == active
                        and m.row.get("upstream_model") == info.row.get("upstream_model") and m.live()]
                if not hits:
                    raise _err(404, "model_not_on_active_account",
                               f"{info.row['alias']}: the active {vendor} account {active} has no "
                               f"{info.row.get('upstream_model')}")
                info = min(hits, key=lambda m: (m.row["priority"], m.row["id"]))
        return [self._target(info)]

    def _full(self, snap: Snapshot, b: Mapping[str, Any], upstream: str, model: str) -> list[tuple[str, str]]:
        if not b.get("enabled"):
            raise _err(409, "backend_disabled", f"backend {b['name']} is disabled")
        rows = [m for m in snap.by_full.get(f"{b['name']}/{upstream}", []) if m.mapped and m.row["enabled"]]
        if rows:
            return [self._target(min(rows, key=lambda m: (m.row["priority"], m.row["id"])))]
        if b.get("kind") == "provider" and b.get("provider_type") == b["name"]:
            hit = lite.split_target(f"{b['name']}/{upstream}")  # the built-in provider itself, as before v13
            if hit is not None:
                return [hit]
        raise _err(404, "model_not_found", f"{model[:100]} (backend {b['name']} has no enabled model {upstream[:80]})")

    @staticmethod
    def _keyword_alias(snap: Snapshot, info: ModelInfo, model: str) -> bool:
        """True for an alias that IS a class keyword (``opus``) on a row that is not an account alias of a vendor
        backend: it keeps v12's class routing ("as today"), so a catalog whose ``opus`` row has a worse priority
        than another OPUS model routes exactly as before. Account aliases (``opus`` on claude-comp) are rule 1."""
        ml = model.strip().lower()
        if not any(kw == ml for _, kw in snap.classes):
            return False
        vendor = (info.backend or {}).get("vendor")
        return not (vendor and ml in B.ACCOUNT_ALIASES.get(vendor, ()))

    def _named(self, snap: Snapshot, name: str) -> list[tuple[str, str]]:
        """An alias glob's target: an alias (rules of step 1), else the direct ``provider/model`` form."""
        info = snap.by_alias.get(name) or snap.by_lower.get(name.strip().lower())
        if info is not None:
            return self._alias(snap, info)
        hit = lite.split_target(name)
        return [hit] if hit else []

    def resolve(self, model: str, single: bool = False) -> list[tuple[str, str]]:
        """Ordered targets for ``model`` (failover order for a class), [] = unknown; ``HTTPError`` for a known
        backend that cannot serve it (404 / 409). ``single``: the one target ``__call__`` gives (for a class the
        best ok / unknown row, never an error row; none: the direct name), as before v13."""
        snap = self.catalog.snapshot()
        info = snap.by_alias.get(model) or snap.by_lower.get(model.strip().lower())
        if info is not None and not self._keyword_alias(snap, info, model):
            return self._alias(snap, info)
        prefix, sep, rest = model.partition("/")
        if sep and prefix in snap.backends:
            return self._full(snap, snap.backends[prefix], rest, model)
        for glob, target in snap.aliases:
            if fnmatch.fnmatchcase(model, glob):
                return self._named(snap, target)
        ml = model.lower()
        for name, kw in snap.classes:
            if kw in ml:
                rows = snap.ranked(name)
                if single:
                    best = next((m for m in rows if m.row["status"] in ("ok", "unknown")), None)
                    if best is not None:
                        return [self._target(best)]
                    break
                if rows:
                    ranked = [self._target(m) for m in rows]
                    if all(m.row["status"] == "error" for m in rows):
                        one = lite.split_target(model)  # a direct name may work while the class models are down
                        if one and one not in ranked:
                            ranked.insert(0, one)
                    return ranked
                break  # class matched but no usable model: the direct name (the env rule is gone in v13)
        hit = lite.split_target(model)
        return [hit] if hit else []

    def __call__(self, model: str) -> tuple[str, str] | None:
        hits = self.resolve(model, single=True)
        return hits[0] if hits else None

    def candidates(self, model: str) -> list[tuple[str, str]]:
        """Ordered targets for the gateway's failover (see ``resolve``)."""
        return self.resolve(model)

    def _quiet(self, model: str) -> tuple[str, str] | None:
        try:
            return self(model)
        except lite.HTTPError:
            return None

    def list_models(self) -> list[str]:
        """Ids a client may ask for (``GET /v1/models``): every alias and full id of an enabled row on an enabled
        backend, the alias globs without wildcards and the class keywords, each only when it resolves."""
        snap = self.catalog.snapshot()
        names = [m.row["alias"] for m in snap.models if m.live()]
        names += [m.full_id for m in snap.models if m.live() and m.full_id]  # type: ignore[misc]
        names += [g for g, _ in snap.aliases if not any(c in g for c in "*?[")]
        names += [kw for _, kw in snap.classes]
        seen: dict[str, None] = {}
        for n in names:
            if n not in seen and self._quiet(n) is not None:
                seen[n] = None
        return list(seen)

    def model_limits(self, model: str) -> tuple[int | None, int | None]:
        """(context window, max output) in tokens of what ``model`` resolves to; None = unknown."""
        snap = self.catalog.snapshot()
        hit = self._quiet(model)
        info = snap.by_pname.get(hit[0]) if hit else None
        if info is None:
            return None, None
        return info.row.get("context_window"), info.row.get("max_output")

    def model_meta(self, model: str) -> dict[str, Any]:
        """Extra ``GET /v1/models`` fields: ``owned_by`` = the backend, ``kiko_backend``, ``kiko_upstream``,
        ``kiko_alias`` of what ``model`` resolves to (empty for a static or unknown target)."""
        snap = self.catalog.snapshot()
        hit = self._quiet(model)
        info = snap.by_pname.get(hit[0]) if hit else None
        if info is None or info.backend is None:
            return {}
        return {"owned_by": info.backend["name"], "kiko_backend": info.backend["name"],
                "kiko_upstream": info.row.get("upstream_model"), "kiko_alias": info.row["alias"]}


def status_hook(db: Database, catalog: Catalog) -> Callable[[str, bool], None]:
    """``on_health`` for the gateway and the prober: write ``models.status`` (ok / error) when it changed."""
    def hook(pname: str, ok: bool) -> None:
        info = catalog.snapshot().by_pname.get(pname)
        if info is None:
            return  # a static provider (no row)
        want = "ok" if ok else "error"
        if info.row["status"] != want and db.set_status(info.row["alias"], want):
            catalog.invalidate()
    return hook


def _truthy(v: str | None) -> bool:
    return (v or "").strip().lower() in ("1", "true", "yes", "on")


class BillingWriter:
    """``on_result`` hook: one ``billing`` row per request (route "messages"), per request refused before the
    upstream (tokens 0, cost 0) and per health probe that reached the upstream (route "probe").
    Failed requests are recorded with the tokens the provider reported (none: cost 0)."""

    def __init__(self, db: Database, catalog: Catalog) -> None:
        self.db, self.catalog = db, catalog

    def price(self, snap: Snapshot, provider: str, upstream: str) -> tuple[float | None, float | None, float | None]:
        info = snap.by_pname.get(provider)
        if info is not None:
            r = info.row
            if r.get("price_in_per_mtok") is not None or r.get("price_out_per_mtok") is not None:
                return r.get("price_in_per_mtok"), r.get("price_out_per_mtok"), r.get("price_cache_read_per_mtok")
            if info.mapped is not None:
                hit = prices.lookup(info.mapped.provider, info.mapped.model_id)
                return hit if hit else (None, None, None)
        hit = prices.lookup(provider, upstream)
        return hit if hit else (None, None, None)

    def __call__(self, res: lite.RequestResult) -> None:
        snap = self.catalog.snapshot()
        self.store_text(res)
        if _truthy(snap.settings.get("disable_billing")):
            return
        usage = res.usage or {}
        cache = int(usage.get("cache_read_input_tokens") or 0)
        t_in, t_out = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
        info = snap.by_pname.get(res.provider)
        canonical = info.mapped.provider if info is not None and info.mapped else res.provider
        # Tokens the provider reported are billed even when the request ended in an error (zero tokens: 0).
        p_in, p_out, p_cache = self.price(snap, res.provider, res.upstream_model)
        cost = prices.cost(t_in, t_out, cache, p_in, p_out, p_cache)
        self.db.add_billing(
            res.upstream_model or res.client_model, t_in + cache, t_out, cost,
            ts=now_iso(), route=res.route, attempts=res.attempts, latency_ms=int(res.latency * 1000),
            upstream_model=f"{canonical}/{res.upstream_model}" if res.upstream_model else None, error=res.error,
            request_id=res.request_id if res.route == "messages" else None)

    def store_text(self, res: lite.RequestResult) -> None:
        """The Text log: one ``responses`` row per /v1/messages exchange (``id`` = ``billing.request_id``), the
        client's JSON body and the final message or error body. ``[logs] store_text`` = false stores nothing.
        A failure is one warning, never an error for the client."""
        if res.route != "messages" or res.request is None or res.response is None:
            return
        try:
            toml = getattr(self.catalog, "toml", None)
            cfg = toml() if callable(toml) else None
            if not (kconfig.value("logs.store_text") if cfg is None else kconfig.value("logs.store_text", cfg)):
                return
            self.db.add_response(res.request_id, json.dumps(res.request, ensure_ascii=False, default=str),
                                 json.dumps(res.response, ensure_ascii=False, default=str))
        except Exception as e:
            logger.warning("could not store the request text: %s", type(e).__name__)


def _billing_only(res: lite.RequestResult) -> lite.RequestResult:
    """A copy without the request and response bodies: ``store_text`` skips it, the billing row is unchanged."""
    return dataclasses.replace(res, request=None, response=None)


def _approx_bytes(res: lite.RequestResult) -> int:
    """Rough memory a queued result holds: the text (str) and bytes in the request and response bodies (the only
    big parts). Walks at most a few thousand nodes, so it stays cheap even for a huge body."""
    total, budget = 256, 5000
    stack: list[Any] = [res.request, res.response]
    while stack and budget > 0:
        budget -= 1
        x = stack.pop()
        if isinstance(x, (str, bytes, bytearray)):
            total += len(x)
        elif isinstance(x, dict):
            stack.extend(x.values())
        elif isinstance(x, (list, tuple)):
            stack.extend(x)
    return total


class AsyncWriter:
    """``on_result`` hook that keeps the request thread off the database: the result goes into a bounded queue and ONE
    background thread runs ``writer(res)`` (the billing row and the text row, JSON serialisation included).

    * BILLING IS NEVER DROPPED (the monthly cap gate reads ``billing``). Only the text can be dropped:
      - byte bound (``max_bytes``, default 32 MiB, approximate bytes of the queued request and response texts; an
        empty queue always takes one result, however large): a billing-only copy (request/response None, so
        ``store_text`` skips it) is queued instead; the text is dropped and counted in ``dropped``;
      - count bound (``maxsize``) / queue full: the billing-only copy is written INLINE on the request thread
        (a single small INSERT), text dropped, one warning per minute. This is the only case where a request
        thread touches the database while the writer runs, and it is the price of never losing a billing row;
    * not started (``start`` not called, e.g. in tests) or stopping / stopped: ``writer`` runs inline, as before;
    * every ``writer`` call from the thread, and every inline call when not started / stopping / stopped, is
      serialised by one lock, so such an inline write never runs next to the writer thread, even when ``stop``
      timed out and the old thread is still busy (it then waits for it: only at shutdown). The queue-full inline
      billing write does NOT take that lock (it must not wait behind a stuck writer; the database serialises its
      own writes);
    * ``stop(timeout)`` lets the thread drain what is queued, for at most ``timeout`` seconds in total (the
      sentinel wait and the join share one deadline), then gives up. It does not hold the main lock while it
      waits, so ``__call__`` never blocks on it; results arriving meanwhile are written inline. If the sentinel
      cannot be queued in time (queue full, writer stuck) the thread is told to stop by an event instead and
      exits as soon as it is idle;
    * lag: a row appears a moment after the answer, so the monthly cap gate may miss the spend of the results still
      queued (normally a few, written within milliseconds; at most the queue bound when the database is slow)."""

    def __init__(self, writer: Callable[[lite.RequestResult], None], maxsize: int = 1000,
                 max_bytes: int = 32 * 1024 * 1024) -> None:
        self.writer = writer
        self.queue: queue.Queue[Any] = queue.Queue(maxsize)
        self.max_bytes = max_bytes
        self.thread: threading.Thread | None = None
        self.dropped = 0  # results whose text was dropped (billing was kept)
        self._pending = 0  # approximate bytes in the queue
        self._lock = threading.Lock()  # start / stop / the thread switch (never held while waiting)
        self._plock = threading.Lock()  # the byte count (the writer thread takes only this one, so stop cannot stall it)
        self._wlock = threading.Lock()  # serialises every writer(res) call
        self._stopping: threading.Event | None = None  # set by stop for the running thread
        self._last_warn = 0.0

    def start(self) -> None:
        with self._lock:
            if self.thread is None:
                self._stopping = threading.Event()
                self.thread = threading.Thread(target=self._run, args=(self._stopping,), name="kiko-log-writer",
                                               daemon=True)
                self.thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        with self._lock:
            t, ev = self.thread, self._stopping
            if t is None or ev is None:
                return
            # From here on __call__ writes inline (serialised with the writer by _wlock) and ``start`` may make a
            # new thread; nothing more is queued behind the sentinel. The lock is NOT held while waiting below.
            self.thread = None
            ev.set()
        try:
            self.queue.put(None, timeout=max(0.0, deadline - time.monotonic()))
        except queue.Full:
            pass  # queue full and the writer stuck: the event makes the thread exit once it is idle (queue empty)
        t.join(max(0.0, deadline - time.monotonic()))  # a thread that outlives the timeout is harmless: _wlock

    def _inline(self, res: lite.RequestResult, serialise: bool = True) -> None:
        if serialise:
            with self._wlock:
                self._write(res)
        else:
            self._write(res)

    def _write(self, res: lite.RequestResult) -> None:
        try:
            self.writer(res)
        except Exception:
            logger.exception("log writer failed")

    def __call__(self, res: lite.RequestResult) -> None:
        if self.thread is None:  # a cheap peek (not started: inline); the real decision is made under the lock
            self._inline(res)
            return
        size = _approx_bytes(res)  # outside the lock
        with self._lock:
            ev = self._stopping
            full = False
            if self.thread is None or ev is None or ev.is_set():
                inline = True
            else:
                inline = False
                with self._plock:
                    over = bool(self._pending) and self._pending + size > self.max_bytes
                    if over:  # byte bound: keep the billing, drop the text
                        res = _billing_only(res)
                        size = 256
                        self.dropped += 1
                        self._warn()
                    try:
                        self.queue.put_nowait((size, res))
                        self._pending += size
                    except queue.Full:  # count bound: billing-only, written inline below
                        if not over:
                            res = _billing_only(res)
                            self.dropped += 1
                            self._warn()
                        inline = full = True
        if inline:
            self._inline(res, serialise=not full)

    def _warn(self) -> None:
        now = time.monotonic()
        if now - self._last_warn > 60:
            self._last_warn = now
            logger.warning("log writer queue is full: dropping request texts, billing rows are kept "
                           "(%d dropped so far)", self.dropped)

    def _run(self, stopping: threading.Event) -> None:
        while True:
            try:
                item = self.queue.get(timeout=0.5)
            except queue.Empty:
                if stopping.is_set():
                    return
                continue
            if item is None:
                return
            size, res = item
            with self._plock:
                self._pending -= size
            self._inline(res)


def cap_gate(db: Database, catalog: Catalog) -> Callable[[], str | None]:
    """Gate for ``build_app``: message when this month's spend reached ``settings.monthly_cap_usd``."""
    def gate() -> str | None:
        raw = catalog.snapshot().settings.get("monthly_cap_usd")
        try:
            cap = float(raw) if raw not in (None, "") else None
        except ValueError:
            logger.warning("settings.monthly_cap_usd is not a number: cap not enforced")
            return None
        if cap is None or cap <= 0 or db.month_spent() < cap:  # 0 = no cap
            return None
        return f"Monthly spending cap of {cap:.2f} USD reached"
    return gate


def build_db_app(db: Database, master_key: str | None, *, secret: Callable[[str], str | None] | None = None,
                 env: Mapping[str, str] | None = None, ttl: float = TTL,
                 config_env: Mapping[str, str] | None = None, **kw: Any) -> Any:
    """The kiko-lite app wired to ``db`` (resolver, provider table, billing, cap). ``kw`` goes to ``build_app``.
    ``config_env`` names the config dir whose kiko.toml is read (see ``Catalog``); None = the process one."""
    from .keys import path_secret  # key refs /<profile>/NAME are looked up by their full path
    if secret is not None:
        secret = path_secret(secret)
    catalog = Catalog(db, ttl, config_env=config_env)
    hook = status_hook(db, catalog)
    results = AsyncWriter(BillingWriter(db, catalog))  # ``serve`` starts it; until then it writes inline
    app = lite.build_app(DBResolver(catalog, env), master_key, providers=DBProviders(catalog), secret=secret,
                         on_result=results, gate=cap_gate(db, catalog), on_health=hook, **kw)
    app.results = results  # type: ignore[attr-defined]
    app.health = HealthProber(app.gateway, catalog, hook)  # type: ignore[attr-defined]  # started by ``serve``
    return app
