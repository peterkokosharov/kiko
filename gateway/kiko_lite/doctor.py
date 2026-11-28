# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The model-list doctor as a JSON report (``GET /kiko/v1/doctor``, ``kiko-lite doctor --json [--ping]``) for the
trays' wizard and the web page (docs/design/2026-11-28-kiko-models-keys-ping-exchange.md, section 5).

Per model: is the key there (honouring its key_ref source), the last ping, optionally a live ping (bounded
concurrency, through the caller's ping function), and the config problems: duplicate names, unknown providers,
missing / bad / stale key references. Never a key value (``keys.key_status`` gives presence and a 4-character hint;
the report does not even carry the hint).
"""

from __future__ import annotations

import os

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from .db import SCHEMA_VERSION
from .keys import effective_key_ref, key_status, parse_key_ref
from .resolver import MappingError, custom_provider_names, map_row

CONCURRENCY = 4
# code -> severity
SEVERITY = {"duplicate_name": "error", "unknown_provider": "error", "bad_key_ref": "error", "key_missing": "error",
            "ping_failed": "warning", "missing_key_ref": "warning", "key_ref_stale": "warning",
            "key_not_in_source": "warning", "keystore_no_answer": "warning", "never_pinged": "info",
            "no_price": "info",
            # v13 (docs/design/2026-11-28-backends-and-routing.md sec. 6)
            "no_backend": "info", "backend_down": "warning", "profile_unset": "info",
            "key_profile_mismatch": "error", "key_source_not_allowed": "error", "key_legacy_target": "warning",
            "not_confidential": "error", "env_default_ignored": "info"}


def _paid(row: Mapping[str, Any]) -> bool:
    return any((row.get(c) or 0) > 0 for c in ("price_in_per_mtok", "price_out_per_mtok"))


def report(db: Any, env_file: Mapping[str, str] | None = None, *,
           ping: Callable[[str], dict[str, Any] | None] | None = None, live: bool = False,
           concurrency: int = CONCURRENCY, capped: Callable[[], str | None] | None = None) -> dict[str, Any]:
    """The JSON-ready doctor report for ``db`` (a ``Database``, read-only is fine without ``live``).

    ``live`` with ``ping``: every mappable model whose key is present is pinged, ``concurrency`` at a time;
    ``ping(alias)`` stores and returns ``{"ok", "ms", "error", "at"}`` (None = not pinged). A paid model is skipped
    while ``capped()`` returns a message (the monthly cap refuses traffic)."""
    rows = db.models()
    custom = custom_provider_names(db)
    problems: list[dict[str, Any]] = []
    models: list[dict[str, Any]] = []
    lower: dict[str, list[str]] = {}
    for r in rows:
        lower.setdefault(str(r["alias"]).strip().lower(), []).append(r["alias"])
    status_cache: dict[str, dict[str, Any]] = {}
    backends = {b["name"]: b for b in db.list_backends()} if hasattr(db, "list_backends") else {}
    has_backends = bool(backends)

    def add(entry: dict[str, Any], code: str, message: str) -> None:
        p = {"model": entry["name"], "code": code, "severity": SEVERITY[code], "message": message}
        entry["problems"].append(p)
        problems.append(p)

    for r in rows:
        alias = r["alias"]
        entry: dict[str, Any] = {"name": alias, "enabled": bool(r.get("enabled")), "provider": r.get("provider"),
                                 "class": r.get("model_class"), "key_ref": None, "key_present": False,
                                 "key_source": None, "mappable": True,
                                 "last_ping": None, "live_ping": None, "problems": []}
        others = [a for a in lower[str(alias).strip().lower()] if a != alias]
        if others:
            add(entry, "duplicate_name", f"the name differs only in case from {', '.join(others)}")
        try:
            map_row(r, custom)
        except MappingError as e:
            entry["mappable"] = False
            add(entry, "unknown_provider", f"kiko cannot serve it: {e}")
        b = backends.get(r.get("backend") or "")
        if has_backends and b is None and entry["mappable"]:
            add(entry, "no_backend", "the model has no backend; it is routed by its legacy columns")
        if b is not None:
            entry["backend"] = b["name"]
            if b.get("status") == "down":
                add(entry, "backend_down", f"backend {b['name']} is down: {b.get('status_error') or 'no answer'}")
            own = r.get("confidential_ok")
            conf = bool(own) if own is not None else bool(b.get("confidential_ok", 1))
            if b.get("profile") == "WORK" and not conf:
                add(entry, "not_confidential", "a WORK model points to a place that may log or train on data")
        stored = r.get("key_ref")
        ref = effective_key_ref(r, b.get("key_ref") if b else None)
        if b is not None and ref is not None:
            from .backends import BackendRuleError, check_key_for_backend
            try:
                check_key_for_backend(ref, b.get("profile"), b.get("allow_env_keys"))
            except BackendRuleError as e:
                if e.code in SEVERITY:
                    add(entry, e.code, str(e))
        entry["key_ref"] = ref
        if stored in (None, ""):
            add(entry, "missing_key_ref", "key_ref is not set; the key NAME in api_key_env is used")
        else:
            try:
                _, _, ref_name = parse_key_ref(stored)
                if ref_name != r.get("api_key_env"):
                    add(entry, "key_ref_stale", "key_ref names another key than api_key_env; api_key_env is used")
            except ValueError:
                add(entry, "bad_key_ref", "key_ref is not NAME / env:NAME / keystore:NAME / dotenv:NAME")
        if ref is None:
            add(entry, "key_missing", "the model has no valid key NAME (fix-key or add-model --api-key-env)")
        else:
            st = status_cache.get(ref)
            if st is None:
                st = status_cache[ref] = key_status(ref, env_file)
            entry["key_present"], entry["key_source"] = bool(st["present"]), st["source"]
            if st.get("legacy"):
                add(entry, "key_legacy_target", "the key is found only at the old keystore target; move it to "
                                                "its profile folder (kiko-lite move-keys)")
            if st["no_answer"]:
                add(entry, "keystore_no_answer", "the OS keystore did not answer (locked? unlock prompt open?)")
            elif not st["present"]:
                if ":" in ref and key_status(ref.partition(":")[2], env_file)["present"]:
                    add(entry, "key_not_in_source", f"the key is not where key_ref says ({ref.partition(':')[0]}),"
                                                    " but kiko finds it elsewhere")
                else:
                    add(entry, "key_missing", f"key {ref} is not found")
        if r.get("last_ping_at"):
            entry["last_ping"] = {"at": r["last_ping_at"], "ok": bool(r.get("last_ping_ok")),
                                  "ms": r.get("last_ping_ms"), "error": r.get("last_ping_error")}
        if r.get("price_in_per_mtok") is None or r.get("price_out_per_mtok") is None:
            add(entry, "no_price", "no price is stored (costs are recorded as 0)")
        entry["_row"] = r
        models.append(entry)

    if live and ping is not None:
        cap = capped() if capped is not None else None
        todo = [e for e in models if e["mappable"] and e["key_present"] and not (cap and _paid(e["_row"]))]
        for e in models:
            if e["mappable"] and e["key_present"] and cap and _paid(e["_row"]):
                e["live_ping"] = {"skipped": cap}
        with ThreadPoolExecutor(max_workers=max(1, int(concurrency))) as pool:
            results = list(pool.map(lambda e: ping(e["name"]), todo))
        for e, res in zip(todo, results):
            e["live_ping"] = res
            if res is not None:
                e["last_ping"] = {k: res.get(k) for k in ("at", "ok", "ms", "error")}

    for e in models:
        e.pop("_row", None)
        lp = e["last_ping"]
        if lp is None:
            add(e, "never_pinged", "the model was never pinged")
        elif not lp.get("ok"):
            add(e, "ping_failed", f"the last ping failed: {lp.get('error') or 'no answer'}")
    used = {r.get("backend") for r in rows}
    for name, b in backends.items():
        if name in used and not b.get("profile"):
            problems.append({"model": f"backend:{name}", "code": "profile_unset", "severity": "info",
                             "message": f"backend {name} has no profile (WORK, PERSONAL or FREE); it joins no "
                                        "chain of another profile"})
    for var in sorted(k for k in os.environ if k.upper().startswith("ANTHROPIC_DEFAULT_")
                      and k.upper().endswith("_MODEL")):
        problems.append({"model": "env", "code": "env_default_ignored", "severity": "info",
                         "message": f"{var} is set but no longer read (v13: use the account switch or an alias)"})
    problems.sort(key=lambda p: (["error", "warning", "info"].index(p["severity"]), str(p["model"]), p["code"]))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "schema_version": db.schema_version() if hasattr(db, "schema_version") else SCHEMA_VERSION,
        "live_ping": bool(live and ping is not None),
        "summary": {"models": len(models), "enabled": sum(1 for e in models if e["enabled"]),
                    "keys_missing": sum(1 for e in models if not e["key_present"]),
                    "errors": sum(1 for p in problems if p["severity"] == "error"),
                    "warnings": sum(1 for p in problems if p["severity"] == "warning")},
        "models": models,
        "problems": problems,
    }
