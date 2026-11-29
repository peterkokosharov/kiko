# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus, claude-opus-5-5
# AI models: claude-opus-5-5
"""``python -m kiko_lite <command>``: serve, import, add-model, list-models, enable/disable/delete-model,
costs, doctor (plus small helpers: add-alias, delete-alias, set-setting, unset-setting, list-classes, add-class,
list-providers, add-provider, delete-provider).

Auth: ``serve`` needs MASTER_KEY (clients send it as x-api-key). ``serve --no-auth`` (or env KIKO_AUTH=none) is the
explicit home mode: no client key at all; use it only on a trusted LAN. It wins over a MASTER_KEY that exists.

Secrets: API key VALUES live in env / the OS keystore / a ``.env`` file in the config folder (only there); the
DB holds only key NAMES (``fix-key`` repairs legacy rows that hold a value). Nothing in
this module prints a key value (``import`` and ``doctor`` print names and "where", never values).

Notes for users coming from kiko-full:

* kiko-full ``add_model`` uses INSERT OR REPLACE. That gives the row a new id and NULL kiko-lite price columns,
  so a re-import afterwards creates a new ``KIKO_<ALIAS>_<ID>_API_KEY`` name. The old keystore entry can be
  removed by hand.
* Aliases that differ only in case collide; the winner is the first row in model_class, priority, id order.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kikolib import config as kconfig, dotenv, factory, http as _http, keystore, logs as klogs, server as kserver  # noqa: F401
from . import yaml_lite
from . import app as lite
from . import catalog_xml, doctor, management, prices, ui
from .keys import WatchedEnv, dotenv_values as _dotenv_values, key_source as _key_source
from . import providers as ptable
from .db import CLASSES, Database, SCHEMA_VERSION, THINKING_MODES, TOOLSHIM_MODES, check_timeout, default_path, fmt_timeout, fmt_tokens
from .resolver import (HIDDEN, MappingError, build_db_app, check_api_base, check_provider, custom_provider_names,
                       key_name_problem, map_row, show_name, valid_key_name)

SETTING_KEYS = ("monthly_cap_usd", "disable_billing", "health_check_interval", "health_no_probe")
_ENV_REF = "os.environ/"
PENDING_WIPE = "fix_key_pending"  # setting: fix-key moved a key but could not wipe the old value from the file


# ---- helpers ----------------------------------------------------------------------------------------

def _store_name() -> str:
    for r in factory.report():
        if r["kind"] == keystore.KIND:
            return r["chosen"] or "no keystore"
    return "no keystore"


def _master_source() -> str | None:
    if os.environ.get("MASTER_KEY"):
        return "env"
    return "store" if keystore.get_secret("MASTER_KEY", env={}) else None


def _lookup(fn: Any, *args: Any) -> tuple[Any, bool]:
    """(``fn(*args)``, did a keystore tool run into its timeout meanwhile): an empty answer is then not "not found"."""
    before = keystore.timeout_count()
    result = fn(*args)
    return result, keystore.timeout_count() > before


def _open(args: argparse.Namespace, create: bool = False, readonly: bool = False) -> Database | None:
    path = default_path(args.db)
    if not create and not path.exists():
        print(f"kiko: no database at {path}")
        return None
    return Database(path, readonly=readonly)


def _unmigrated_note(db: Database) -> None:
    v = db.schema_version()
    if v < SCHEMA_VERSION:
        print(f"kiko: schema not migrated (user_version {v}); opened read-only, nothing was changed. "
              "serve, import, add-model or fix-key migrate it.")


def _err(msg: str) -> int:
    print(f"kiko: {msg}", file=sys.stderr)
    return 2


def _class(value: str) -> str:
    return value.upper()  # checked against the model_classes table where the DB is open


def _auth_off(args: argparse.Namespace) -> bool:
    """Explicit home mode: ``serve --no-auth``, env KIKO_AUTH=none or ``[proxy] no_auth`` of kiko.toml."""
    return (bool(getattr(args, "no_auth", False)) or os.environ.get("KIKO_AUTH", "").strip().lower() == "none"
            or bool(kconfig.value("proxy.no_auth")))


def _class_names(db_path: Path) -> list[str]:
    """Class names of the DB (read-only); the four defaults when there is no DB yet or it is a v1 file."""
    if db_path.exists():
        try:
            return Database(db_path, readonly=True).class_names()
        except Exception:
            pass
    return list(CLASSES)


# ---- serve ------------------------------------------------------------------------------------------

def cmd_serve(args: argparse.Namespace) -> int:
    """The server, assembled from kiko_runtime_lib with the kiko-lite rules (legacy: KIKO_CONFIG_DIR / ~/.kiko,
    KIKO_DB_PATH, MASTER_KEY from env or the OS keystore, KIKO_API_TOKEN); no shutdown route, as before."""
    from kiko_runtime_lib import Config, ConfigError, Server  # here: kiko_runtime_lib imports kiko_lite
    try:
        cfg = Config.from_namespace(args, name="kiko-lite", legacy=True, stop_endpoint=False, setup_logging=True,
                                    banner=True, log_name="kiko_lite.cli")
        Server(cfg).serve_forever()
    except ConfigError as e:
        return _err(str(e))
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    path = default_path(args.db)
    db_settings: dict[str, str] = {}
    if path.exists():  # the DB settings are the fallback of the moved settings; read-only, never created here
        try:
            db_settings = Database(path, readonly=True).settings()
        except Exception:
            db_settings = {}
    info = kconfig.resolved(args.db, db_settings)
    if args.get:
        if args.get not in info or isinstance(info[args.get], dict):
            return _err(f"unknown key {args.get}; known: {', '.join(k for k, v in info.items() if not isinstance(v, dict))}")
        print(str(info[args.get]).lower() if isinstance(info[args.get], bool) else info[args.get])
        return 0
    if args.json:
        print(json.dumps(info, indent=2, sort_keys=False))
        return 0
    for k, v in info.items():
        if isinstance(v, dict):
            print("settings:")
            for name, val in v.items():
                print(f"  {name} = {'' if val is None else val}")
        else:
            print(f"{k}: {v}")
    return 0


# ---- import -----------------------------------------------------------------------------------------

@dataclass
class PlanModel:
    alias: str
    provider: str
    api_base: str | None
    key_name: str  # the NAME stored in the DB
    literal_key: str | None = field(default=None, repr=False)  # a key value found in the YAML: goes to the keystore
    model_class: str = "SONNET"
    priority: int = 100
    enabled: bool | None = None
    status: str | None = None


@dataclass
class Plan:
    models: list[PlanModel] = field(default_factory=list)
    aliases: list[tuple[str, str]] = field(default_factory=list)
    settings: dict[str, str] = field(default_factory=dict)
    ignored: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def generated_key_name(alias: str, row_id: int, taken: set[str] | frozenset[str] = frozenset()) -> str:
    """Keystore name for a key moved out of YAML / a legacy row: unique per row (the row id is in it).

    ``KIKO_<ALIAS>_<ID>_API_KEY``; if that is not a valid name (a long alias can look like a token) or is
    taken by another row, ``KIKO_MODEL_<ID>_API_KEY``. The result always passes ``valid_key_name``.
    """
    san = "".join(c if c.isalnum() else "_" for c in alias.upper()).strip("_")
    for cand in ([f"KIKO_{san}_{row_id}_API_KEY"] if san else []) + [f"KIKO_MODEL_{row_id}_API_KEY"]:
        if valid_key_name(cand) and cand not in taken:
            return cand
    n = 1
    while f"KIKO_MODEL_{row_id}_{n}_API_KEY" in taken:
        n += 1
    return f"KIKO_MODEL_{row_id}_{n}_API_KEY"


def _store_key(name: str, value: str) -> bool:
    """Put ``value`` in the keystore under ``name``; refuses to store a key as its own name."""
    return value != name and keystore.set_secret(name, value)


def _drop_key(name: str) -> bool:
    """Delete the keystore entry ``name``; False if the store has no delete or it failed."""
    store = keystore._store()
    try:
        return bool(store is not None and store.delete(name))
    except Exception:
        return False


def build_plan(conf: Any, classes: Sequence[str] = CLASSES) -> Plan:
    """kiko-full YAML (already parsed) -> what to import. Pure: no DB, no keystore."""
    plan = Plan()
    if not isinstance(conf, dict):
        plan.problems.append("the YAML top level is not a mapping")
        return plan
    for top in conf:
        if top not in ("model_list", "model_aliases", "general_settings"):
            plan.ignored.append(f"{top}" if top != "litellm_settings" else "litellm_settings (LiteLLM only)")
    for i, entry in enumerate(conf.get("model_list") or []):
        if not isinstance(entry, dict) or not entry.get("model_name"):
            plan.problems.append(f"model_list[{i}]: no model_name, skipped")
            continue
        alias = str(entry["model_name"])
        params = entry.get("litellm_params") or {}
        if not isinstance(params, dict):
            params = {}
        for k in entry:
            if k not in ("model_name", "litellm_params", "model_class", "priority", "enabled", "status"):
                plan.ignored.append(f"model_list[{alias}].{k}")
        for k in params:
            if k not in ("model", "api_base", "api_key"):
                plan.ignored.append(f"model_list[{alias}].litellm_params.{k}")
        provider = str(params.get("model") or entry.get("provider") or "")
        ref = str(params.get("api_key") or "")
        flat = False
        if not ref and entry.get("api_key_env"):  # flat kiko-full form: a NAME, but may hold a key value
            ref, flat = str(entry["api_key_env"]), True
        literal = None
        key_name = ""
        if ref.startswith(_ENV_REF):
            key_name = ref[len(_ENV_REF):]
        elif ref and flat and key_name_problem(ref) is None:
            key_name = ref
        elif ref and flat and key_name_problem(ref) == "name":
            plan.problems.append(f"model_list[{alias}]: api_key_env is not a valid NAME, skipped")
            continue
        elif ref:  # a literal key value (never kept in the DB, never printed): the name is made at import time
            literal = ref
        if key_name and not valid_key_name(key_name):
            plan.problems.append(f"model_list[{alias}]: the key name is not a valid NAME, skipped")
            continue
        cls = str(entry.get("model_class") or "SONNET").upper()
        if cls not in classes:
            plan.problems.append(f"model_list[{alias}]: unknown model_class, using SONNET")
            cls = "SONNET"
        try:
            prio = int(entry.get("priority", 100))
        except (TypeError, ValueError):
            plan.problems.append(f"model_list[{alias}]: bad priority, using 100")
            prio = 100
        plan.models.append(PlanModel(
            alias, provider, str(params.get("api_base") or entry.get("api_base") or "") or None, key_name, literal,
            cls, prio, bool(entry["enabled"]) if "enabled" in entry else None,
            str(entry["status"]) if entry.get("status") else None))
    aliases = conf.get("model_aliases") or {}
    if isinstance(aliases, dict):
        plan.aliases = [(str(g), str(t)) for g, t in aliases.items()]
    else:
        plan.problems.append("model_aliases is not a mapping, skipped")
    gs = conf.get("general_settings") or {}
    for k, v in (gs.items() if isinstance(gs, dict) else []):
        if k in SETTING_KEYS:
            if k == "monthly_cap_usd":
                try:
                    float(v)
                except (TypeError, ValueError):
                    plan.problems.append("general_settings.monthly_cap_usd is not a number, skipped")
                    continue
            plan.settings[k] = str(v).lower() if isinstance(v, bool) else str(v)
        elif k == "billing_db":
            plan.ignored.append("general_settings.billing_db (use --db or env KIKO_DB_PATH)")
        else:
            plan.ignored.append(f"general_settings.{k}")
    return plan


def cmd_import(args: argparse.Namespace) -> int:
    try:
        conf = yaml_lite.load_file(args.yaml)
    except (OSError, ValueError) as e:  # YamlError is a ValueError
        return _err(f"cannot read {args.yaml}: {e}")
    path = default_path(args.db)
    plan = build_plan(conf, _class_names(path))
    dry = args.dry_run
    print(f"kiko import {'(dry run, nothing is written) ' if dry else ''}-> {path}")
    db = None if dry else Database(path)
    done = 0
    for m in plan.models:
        try:
            mapped = map_row({"provider": m.provider, "api_base": m.api_base,
                              "api_key_env": m.key_name or ("KIKO_PENDING_API_KEY" if m.literal_key is not None else "")})
        except MappingError as e:
            plan.problems.append(f"model {m.alias}: {e}, skipped")
            continue
        if not m.key_name and m.literal_key is None:  # no key in the YAML: the provider's default name, if any
            defaults = ptable.PROVIDERS.get(mapped.provider, {}).get("key_names") or []
            if not defaults:
                plan.problems.append(f"model {m.alias}: no api_key in the YAML, skipped")
                continue
            m.key_name = defaults[0]
        price = prices.lookup(mapped.provider, mapped.model_id)
        where = f"{mapped.provider}/{mapped.model_id}"
        if dry:
            via = ("store its key in the keystore under a generated KIKO_..._API_KEY name" if m.literal_key
                   else f"key name {m.key_name}")
            print(f"  would import model {m.alias} -> {where} ({via}), class {m.model_class}, priority {m.priority},"
                  f" price {'known' if price else 'unknown'}")
            done += 1
            continue
        assert db is not None
        if m.literal_key is not None:
            try:
                db.check_alias(m.alias)
            except ValueError as e:
                plan.problems.append(f"model {m.alias}: {e}, skipped")
                continue
            m.key_name = generated_key_name(m.alias, db.next_model_id(m.alias), db.key_names_in_use(m.alias))
            existed = bool(keystore.get_secret(m.key_name, env={}))
            if not _store_key(m.key_name, m.literal_key):
                plan.problems.append(f"model {m.alias}: could not store its key in the keystore, skipped")
                continue
            print(f"  stored key for {m.alias} in {_store_name()} as {m.key_name}")
        try:
            new = db.upsert_model(m.alias, m.provider, m.key_name, m.api_base, m.model_class, m.priority,
                                  price[0] if price else None, price[1] if price else None,
                                  price[2] if price else None, m.enabled, m.status)
        except ValueError as e:
            plan.problems.append(f"model {m.alias}: {e}, skipped")
            if m.literal_key is not None and not existed and not _drop_key(m.key_name):
                plan.problems.append(f"model {m.alias}: orphaned keystore entry {m.key_name} (remove it by hand)")
            continue
        print(f"  {'added' if new else 'updated'} model {m.alias} -> {where}"
              f"{'' if price else '  (no known price: cost 0)'}")
        done += 1
    for glob, target in plan.aliases:
        print(f"  {'would set' if dry else 'alias'} {glob} -> {target}")
        if db is not None:
            db.set_alias(glob, target)
    for k, v in plan.settings.items():
        print(f"  {'would set' if dry else 'setting'} {k} = {v}")
        if db is not None:
            db.set_setting(k, v)
    for item in plan.ignored:
        print(f"  ignored: {item}")
    for p in plan.problems:
        print(f"  problem: {p}")
    print(f"kiko import: {done} model(s), {len(plan.aliases)} alias(es), {len(plan.settings)} setting(s)"
          f"{'' if not plan.problems else ', ' + str(len(plan.problems)) + ' problem(s)'}")
    if not dry and not plan.problems:
        print(f"{args.yaml} is no longer needed and can be deleted.")
    return 1 if plan.problems else 0


# ---- model commands ---------------------------------------------------------------------------------

def _add_model_v13(args: argparse.Namespace) -> int:
    db = _open(args, create=True)
    assert db is not None
    roles = [x.strip().upper() for x in (args.role or "").split(",") if x.strip()] or (
        [args.model_class] if args.model_class else None)
    try:
        if db.get_model(args.alias) is None:
            db.create_model(args.alias, args.backend, args.upstream, roles=roles, key_ref=args.key_ref,
                            context_window=args.context_window, max_output=args.max_output, priority=args.priority)
            db.set_enabled(args.alias, True)  # the CLI never pinged; the API's create leaves it disabled
            print(f"kiko: added model '{args.alias}' ({args.backend}/{args.upstream}) in {db.path}")
        else:
            fields: dict[str, Any] = {"backend": args.backend, "upstream_model": args.upstream}
            if args.key_ref:
                fields["key_ref"] = args.key_ref
            if roles:
                fields["roles"] = roles
            db.update_model(args.alias, fields)
            print(f"kiko: updated model '{args.alias}' ({args.backend}/{args.upstream}); it is disabled until "
                  f"enable-model")
    except ValueError as e:
        return _err(str(e))
    return 0


def cmd_add_model(args: argparse.Namespace) -> int:
    if args.backend or args.upstream:
        if not (args.backend and args.upstream) or args.provider:
            return _err("give --backend and --upstream together (and no --provider)")
        return _add_model_v13(args)
    if not args.provider or not args.api_key_env:
        return _err("give --provider and --api-key-env (or --backend and --upstream)")
    if not valid_key_name(args.api_key_env):
        return _err("--api-key-env must be a NAME such as GEMINI_API_KEY, not a key value")
    path = default_path(args.db)
    custom = custom_provider_names(Database(path, readonly=True)) if path.exists() else frozenset()
    try:
        fixed = ptable.fixed_base_provider(args.provider.partition("/")[0]) if "/" in args.provider else None
        if args.api_base and fixed:
            return _err(f"kiko fixes the API base for {fixed}; leave --api-base out "
                        "(an override is only used for openai and for providers you added yourself)")
        if args.api_base:
            check_api_base(args.api_base)  # kiko-full honours the column for every provider: https, no credentials
        mapped = map_row({"provider": args.provider, "api_base": args.api_base, "api_key_env": args.api_key_env},
                         custom)
    except MappingError as e:
        return _err(str(e))
    if not lite.valid_model_id(mapped.model_id, str(mapped.entry.get("kind", "openai"))):
        return _err("the model id in --provider has characters that are not allowed")
    known = prices.lookup(mapped.provider, mapped.model_id) or (None, None, None)  # (in, out, cache)
    p_in = args.price_in if args.price_in is not None else known[0]
    p_out = args.price_out if args.price_out is not None else known[1]
    p_cache = args.price_cache if args.price_cache is not None else known[2]
    db = _open(args, create=True)
    assert db is not None
    roles = [x.strip().upper() for x in (args.role or "").split(",") if x.strip()] if args.role is not None else None
    if args.role is not None and not roles:
        return _err("--role needs at least one class (a model must keep at least one role)")
    primary = args.model_class or (roles[0] if roles else "SONNET")  # --class = the primary role
    try:
        new = db.upsert_model(args.alias, args.provider, args.api_key_env, args.api_base, primary,
                              args.priority, p_in, p_out, p_cache, thinking=args.thinking,
                              timeout=args.timeout, toolshim=args.toolshim,
                              context_window=args.context_window, max_output=args.max_output,
                              roles=roles, display_name=args.display_name)
    except ValueError as e:
        return _err(str(e))
    print(f"kiko: {'added' if new else 'updated'} model '{args.alias}' in {db.path}")
    if p_in is None or p_out is None:
        print("kiko: warning: no price known for this model, its cost is recorded as 0 (use --price-in/--price-out)")
    return 0


def cmd_list_classes(args: argparse.Namespace) -> None:
    db = _open(args, readonly=True)
    if db is None:
        return
    _unmigrated_note(db)
    print(f"Model classes in {db.path}:")
    print(f"  {'NAME':<14} {'KEYWORD':<14} {'MODELS':>6}  ROLE")
    for c in db.classes():
        print(f"  {c['name']:<14} {c['keyword']:<14} {c['models']:>6}  {c['role']}")


def cmd_add_class(args: argparse.Namespace) -> int:
    db = _open(args, create=True)
    assert db is not None
    try:
        db.add_class(args.name, args.keyword, args.role)
    except (ValueError, sqlite3.IntegrityError) as e:  # IntegrityError: another process added it first
        return _err(str(e))
    print(f"kiko: added class {args.name} (keyword '{args.keyword}')")
    return 0


def cmd_list_providers(args: argparse.Namespace) -> None:
    db = _open(args, readonly=True)
    if db is None:
        return
    _unmigrated_note(db)
    print(f"Providers in {db.path}:")
    print(f"  {'NAME':<12} {'MODELS':>6}  {'KEY NAME':<20} API BASE")
    for p in db.list_providers():
        print(f"  {p['name']:<12} {p['models']:>6}  {show_name(p['api_key_env']):<20} {p['api_base']}")


def cmd_add_provider(args: argparse.Namespace) -> int:
    try:
        check_provider(args.api_base, args.api_key_env)
    except ValueError as e:
        return _err(str(e))
    db = _open(args, create=True)
    assert db is not None
    try:
        new = db.set_provider(args.name, args.api_base.strip(), args.api_key_env)
    except ValueError as e:
        return _err(str(e))
    print(f"kiko: {'added' if new else 'updated'} provider '{args.name}' in {db.path}")
    return 0


def cmd_delete_provider(args: argparse.Namespace) -> int:
    db = _open(args)
    if db is None:
        return 1
    try:
        ok = db.delete_provider(args.name)
    except ValueError as e:
        return _err(str(e))
    if not ok:
        print(f"kiko: provider '{args.name}' not found in {db.path}")
        return 1
    print(f"kiko: deleted provider '{args.name}'")
    return 0


def cmd_list_models(args: argparse.Namespace) -> None:
    db = _open(args, readonly=True)
    if db is None:
        return
    _unmigrated_note(db)
    models = db.models()
    print(f"Models in {db.path}:" if models else f"No models in {db.path}")
    custom = custom_provider_names(db)
    for r in models:
        try:
            m = map_row(r, custom)
            target = f"{m.provider}/{m.model_id}"
        except MappingError as e:
            target = f"UNUSABLE ({e})"
        key = show_name(r["api_key_env"])
        think = f"  thinking={r['thinking']}" if r.get("thinking") else ""
        if fmt_timeout(r.get("timeout")):
            think += f"  timeout={fmt_timeout(r.get('timeout'))}s"
        if r.get("toolshim") == "on":
            think += "  toolshim=on"
        ctx = f"  ctx={fmt_tokens(r.get('context_window'))}/{fmt_tokens(r.get('max_output'))}"
        if len(r.get("roles") or ()) > 1:
            ctx += "  roles=" + ",".join(r["roles"])
        print(f"  {r['alias']:<28} {r['model_class']:<7} prio {r['priority']:<4} {r['status']:<8} "
              f"{'on ' if r['enabled'] else 'OFF'} {target}  key={key}{ctx}{think}")
    for glob, target in db.aliases():
        print(f"  alias {glob} -> {target}")
    for k, v in db.settings().items():
        print(f"  setting {k} = {v}")


def cmd_export_models(args: argparse.Namespace) -> int:
    """The model catalog as XML (docs/schema/kiko-models.xsd): to stdout or ``--out FILE``. Key NAMES only."""
    if not args.xml:
        return _err("name the format: export-models --xml")
    db = _open(args, readonly=True)
    if db is None:
        return 1
    data = catalog_xml.export_xml(db.models())
    if args.out:
        out = Path(args.out)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, out)
        except OSError as e:
            return _err(f"cannot write {out}: {e}")
        print(f"kiko: wrote {len(db.models())} model(s) to {out}")
        return 0
    sys.stdout.flush()
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
    return 0


def cmd_import_models(args: argparse.Namespace) -> int:
    """Upsert models from a catalog XML file (the format of export-models), all or nothing."""
    if not args.xml:
        return _err("name the format: import-models --xml FILE")
    try:
        data = Path(args.xml).read_bytes()
    except OSError as e:
        return _err(f"cannot read {args.xml}: {e}")
    return catalog_xml.run_import(default_path(args.db), data, dry_run=args.dry_run,
                                  allow_retarget=args.allow_retarget, pinger=catalog_xml.ping_model)


def cmd_set_thinking(args: argparse.Namespace) -> int:
    db = _open(args)
    if db is None:
        return 1
    if not db.set_thinking(args.alias, args.mode):
        print(f"kiko: model '{args.alias}' not found in {db.path}")
        return 1
    print(f"kiko: thinking of '{args.alias}' = {args.mode}")
    return 0


def cmd_set_toolshim(args: argparse.Namespace) -> int:
    db = _open(args)
    if db is None:
        return 1
    if not db.set_toolshim(args.alias, args.mode):
        print(f"kiko: model '{args.alias}' not found in {db.path}")
        return 1
    print(f"kiko: toolshim of '{args.alias}' = {args.mode}")
    return 0


def cmd_set_timeout(args: argparse.Namespace) -> int:
    try:
        value = check_timeout(args.seconds)
    except ValueError as e:
        return _err(str(e))
    db = _open(args)
    if db is None:
        return 1
    if not db.set_timeout(args.alias, args.seconds):
        return _err(f"model '{args.alias}' not found in {db.path}")
    print(f"kiko: timeout of '{args.alias}' = " + (f"{value:g} s" if value else "default ([proxy] upstream_timeout)"))
    return 0


def _change(args: argparse.Namespace, what: str) -> int:
    db = _open(args)
    if db is None:
        return 1
    if what == "delete":
        ok = db.delete_model(args.alias)
    else:
        ok = db.set_enabled(args.alias, what == "enable")
    if not ok:
        print(f"kiko: model '{args.alias}' not found in {db.path}")
        return 1
    print(f"kiko: {what}d '{args.alias}'")
    return 0


def cmd_add_alias(args: argparse.Namespace) -> int:
    db = _open(args, create=True)
    assert db is not None
    db.set_alias(args.glob, args.target)
    print(f"kiko: alias {args.glob} -> {args.target}")
    return 0


def cmd_delete_alias(args: argparse.Namespace) -> int:
    db = _open(args)
    if db is None or not db.delete_alias(args.glob):
        print(f"kiko: alias '{args.glob}' not found")
        return 1
    print(f"kiko: deleted alias {args.glob}")
    return 0


def cmd_set_setting(args: argparse.Namespace) -> int:
    if args.key not in SETTING_KEYS:
        return _err(f"unknown setting; known: {', '.join(SETTING_KEYS)}")
    if args.key == "monthly_cap_usd":
        try:
            float(args.value)
        except ValueError:
            return _err("monthly_cap_usd must be a number")
    db = _open(args, create=True)
    assert db is not None
    db.set_setting(args.key, args.value)
    print(f"kiko: setting {args.key} = {args.value}")
    moved = next((m for m in kconfig.SETTINGS if m.db_key == args.key), None)
    if moved is not None and kconfig.in_file(moved.name):
        print(f"kiko: note: {moved.name} is set in {kconfig.TOML_NAME}; the file wins over this value")
    return 0


def cmd_unset_setting(args: argparse.Namespace) -> int:
    db = _open(args)
    if db is None or not db.delete_setting(args.key):
        print(f"kiko: setting '{args.key}' not set")
        return 1
    print(f"kiko: removed setting {args.key}")
    return 0


# ---- costs / doctor ---------------------------------------------------------------------------------

def cmd_fix_key(args: argparse.Namespace) -> int:
    """Legacy kiko-full row whose api_key_env holds a key VALUE: move it to the keystore, keep only a name."""
    db = _open(args)
    if db is None:
        return 1
    row = db.get_model(args.alias)
    if row is None:
        print(f"kiko: model '{args.alias}' not found in {db.path}")
        return 1
    value = str(row["api_key_env"] or "")
    problem = key_name_problem(value)
    if problem is None:  # a valid name: nothing to move (never store a name as a key)
        print(f"kiko: '{args.alias}' already uses the key name {value}; nothing to fix")
        if db.settings().get(PENDING_WIPE):  # an earlier fix-key could not wipe the old value from the file
            return _finish_wipe(db)
        return 0
    if problem == "name":
        return _err(f"api_key_env of '{args.alias}' is not a valid NAME and does not look like a key value, so "
                    f"fix-key does not apply; use `kiko add-model {args.alias} --provider PROVIDER/ID "
                    "--api-key-env NAME`")
    name = generated_key_name(args.alias, int(row["id"]), db.key_names_in_use(args.alias))
    if not _store_key(name, value):
        return _err("could not store the key in the keystore; the row was not changed")
    _, wiped = db.set_key_name(args.alias, name)
    print(f"kiko: moved the key of '{args.alias}' to {_store_name()} as {name}; the DB now holds only the name")
    if not wiped:
        db.set_setting(PENDING_WIPE, "1")
        return _wipe_blocked()
    return 0


def _wipe_blocked() -> int:
    print("kiko: the old value may stay in the DB file until the server stops (a reader holds the database). "
          "Stop kiko, then run `kiko fix-key <alias>` again to finish.", file=sys.stderr)
    return 1


def _finish_wipe(db: Database) -> int:
    if db.checkpoint():
        db.delete_setting(PENDING_WIPE)
        print("kiko: the old value is now wiped from the DB file")
        return 0
    return _wipe_blocked()


def cmd_costs(args: argparse.Namespace) -> None:
    db = _open(args, readonly=True)
    if db is None:
        return
    _unmigrated_note(db)
    rows = db.billing_summary(args.days)
    probes, probe_cost = db.probe_summary(args.days)
    if not rows and not probes:
        print(f"No billing data in {db.path} for the last {args.days} day(s)")
        return
    col = f"{'Model':<35} {'Calls':>6} {'Errors':>6} {'Tokens In':>10} {'Tokens Out':>11} {'Cost USD':>12}"
    print(f"Cost summary - last {args.days} day(s)  [{db.path}]")
    print(col)
    print("-" * len(col))
    total = 0.0
    for r in rows:
        print(f"  {r['model']:<33} {r['calls']:>6} {r['errors']:>6} {r['tokens_in']:>10} {r['tokens_out']:>11} "
              f"{r['cost_usd']:>12.6f}")
        total += r["cost_usd"]
    print("-" * len(col))
    print(f"  {'TOTAL':<33} {'':>6} {'':>6} {'':>10} {'':>11} {total:>12.6f}")
    if probes:  # background health checks, kept out of the table above (they count toward the monthly cap)
        print(f"  {'Health probes (background)':<33} {probes:>6} {'':>6} {'':>10} {'':>11} {probe_cost:>12.6f}")
        print(f"  {'TOTAL incl. probes':<33} {'':>6} {'':>6} {'':>10} {'':>11} {total + probe_cost:>12.6f}")


def _doctor_json(args: argparse.Namespace, path: Path, env_file: Mapping[str, str]) -> int:
    """``doctor --json [--ping]``: the model-list report of ``kiko_lite.doctor`` (the same as GET /kiko/v1/doctor).
    Without --ping the DB is opened read-only; --ping builds the gateway in this process (no server, no port) and
    pings every model whose key is present through its probe, 4 at a time, storing the results."""
    if not path.exists():
        print(json.dumps({"error": f"no database at {path}"}))
        return 1
    if not args.ping:
        print(json.dumps(doctor.report(Database(path, readonly=True), env_file), indent=2))
        return 0
    db = Database(path)

    def secret(name: str) -> str | None:
        return keystore.get_secret(name) or env_file.get(name) or None

    app = build_db_app(db, None, secret=secret, auth=False)
    api = management.ManagementAPI(db, path, 0, "unused-in-process", env_file)
    api.pinger, _ = management.gateway_pinger(app)
    api.capped = app.gateway.gate_message
    rep = doctor.report(db, env_file, ping=api.ping_and_store, live=True, capped=api.capped)
    print(json.dumps(rep, indent=2))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int | None:
    path = default_path(args.db)
    env_file = _dotenv_values(path)
    if getattr(args, "json", False):
        return _doctor_json(args, path, env_file)
    warnings = 0
    print(f"Python {platform.python_version()} on {sys.platform}")
    print("Implementations (kikolib factory):")
    for r in factory.report():
        print(f"  {r['kind']:<10} {r['chosen'] or 'NONE'} ({r['source'] or '-'}; {r['reason']})")
        warnings += r["chosen"] is None
    src, no_answer = _lookup(_master_source)
    if src:
        print(f"Master key: found in {src}")
    elif no_answer:
        print(f"Master key: {keystore.NO_ANSWER}")
    else:
        print("Master key: NOT FOUND (serve will refuse to start without --no-auth)")
    if _auth_off(args):
        print("Auth mode: OFF (env KIKO_AUTH=none or [proxy] no_auth): home mode, serve takes requests without a client key"
              f"{'; the master key is ignored' if src else ''}")
        warnings += 1
    else:
        print("Auth mode: client key required (home mode: serve --no-auth, env KIKO_AUTH=none or [proxy] no_auth)")
        warnings += src is None
    if not path.exists():
        print(f"Database: {path} (does not exist yet; created by serve / import / add-model)")
        print(f"\n{warnings} warning(s)")
        return
    db = Database(path, readonly=True)  # doctor never modifies a DB
    models = db.models()
    print(f"Database: {path}  schema version {db.schema_version()} (kiko-lite {SCHEMA_VERSION})  "
          f"{len(models)} model(s)")
    if db.schema_version() < SCHEMA_VERSION:
        print(f"  schema not migrated (user_version {db.schema_version()}): older schema (kiko-full or older "
              "kiko-lite), left untouched; "
              "serve, import, add-model or fix-key migrate it")
        warnings += 1
    settings = db.settings()
    if settings.get(PENDING_WIPE):
        print("  WARNING a key moved by fix-key may still be in the DB file; stop kiko and run fix-key again "
              "on that model")
        warnings += 1
    cap = kconfig.overlay_settings(settings).get("monthly_cap_usd")
    print(f"Monthly cap: {kconfig.cap_label(cap)}  spent this month: {db.month_spent():.4f} USD")
    if kconfig.db_cap_zero(settings):
        print(f"  WARNING {kconfig.CAP_ZERO_NOTE}")
        warnings += 1
    custom = custom_provider_names(db)
    for r in models:
        line = f"  {r['alias']}: {'enabled' if r['enabled'] else 'DISABLED'}, class {r['model_class']}"
        try:
            m = map_row(r, custom)
        except MappingError as e:
            print(f"{line}\n      mapping: ERROR {e}")
            warnings += 1
            continue
        print(line)
        print(f"      provider: {r['provider']} -> {m.provider}/{m.model_id} ({m.entry['kind']}, {m.entry['base_url']})")
        if not lite.valid_model_id(m.model_id, str(m.entry["kind"])):
            print("      WARNING: model id has characters the gateway refuses")
            warnings += 1
        name = r["api_key_env"]
        problem = key_name_problem(name)
        if problem is not None:
            print(f"      key: {HIDDEN}")
            if problem == "value":
                print(f"      WARNING row {r['alias']} holds a key value in api_key_env; "
                      f"run `kiko fix-key {r['alias']}`")
            else:
                print(f"      WARNING row {r['alias']} has no valid key NAME in api_key_env (fix-key does not "
                      f"apply); run `kiko add-model {r['alias']} --provider PROVIDER/ID --api-key-env NAME`")
            warnings += 1
        else:
            where, no_answer = _lookup(_key_source, name, env_file)
            if where:
                print(f"      key {name}: found in {where}")
            elif no_answer:
                print(f"      key {name}: {keystore.NO_ANSWER}")
                warnings += 1
            else:
                print(f"      key {name}: NOT FOUND")
                warnings += 1
        has_price = r.get("price_in_per_mtok") is not None and r.get("price_out_per_mtok") is not None
        print(f"      price: {'known' if has_price else 'UNKNOWN (cost recorded as 0)'}")
        warnings += not has_price
    print(f"\n{warnings} warning(s)")


# ---- v13: backends, accounts, launchers, key move (docs/design/2026-11-28-backends-and-routing.md) -------------

def _home_of(args: argparse.Namespace) -> Path:
    """The kiko home for the config_dir rule: the folder of the database (the portable layout keeps both in data/)."""
    return default_path(args.db).resolve().parent


def cmd_backends(args: argparse.Namespace) -> None:
    db = _open(args, readonly=True)
    if db is None:
        return
    _unmigrated_note(db)
    print(f"Backends in {db.path}:")
    print(f"  {'NAME':<18} {'KIND':<14} {'PROFILE':<9} {'MODELS':>6}  {'STATUS':<12} BASE")
    for b in db.list_backends():
        flags = ("" if b.get("enabled") else " (disabled)") + ("" if b.get("confidential_ok", 1) else " !c")
        print(f"  {b['name']:<18} {b['kind']:<14} {b.get('profile') or '-':<9} {b['models']:>6}  "
              f"{b.get('status') or '-':<12} {b.get('base_url') or ''}{flags}")


def cmd_add_backend(args: argparse.Namespace) -> int:
    from . import backends as B
    db = _open(args, create=True)
    assert db is not None
    try:
        fields = B.catalogue_fields(args.name) if args.from_catalogue else {}
        for key in ("kind", "base_url", "key_ref", "profile", "launcher", "port", "config_dir", "vendor", "note"):
            v = getattr(args, key)
            if v is not None:
                fields[key] = v
        for key in ("confidential_ok", "allow_env_keys", "managed", "autostart", "enabled"):
            v = getattr(args, key)
            if v is not None:
                fields[key] = v == "1"
        if db.get_backend(args.name) is None:
            db.create_backend(args.name, fields, home=_home_of(args))
            print(f"kiko: added backend '{args.name}'")
        else:
            db.update_backend(args.name, fields, home=_home_of(args))
            print(f"kiko: updated backend '{args.name}'")
    except ValueError as e:
        return _err(str(e))
    return 0


def _api(args: argparse.Namespace, method: str, path: str, body: Any = None) -> tuple[int, Any]:
    """One call to the running kiko's management API (loopback, management token)."""
    import urllib.error
    import urllib.request
    token = management.token_for(default_path(args.db))
    data = None
    if method == "POST":
        data = json.dumps(body if body is not None else {}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{kconfig.proxy_port()}{path}", data=data, method=method,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=90) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except OSError as e:
        return 0, {"error": {"message": f"kiko is not answering on port {kconfig.proxy_port()} ({type(e).__name__})"}}


def _backend_action(args: argparse.Namespace, action: str) -> int:
    status, body = _api(args, "POST", f"/kiko/v1/backends/{args.name}/{action}")
    if status != 200:
        return _err(str((body.get("error") or {}).get("message") or f"HTTP {status}"))
    print(f"kiko: backend '{args.name}': {'running, pid ' + str(body.get('pid')) if body.get('running') else action}"
          + (" (adopted: started outside kiko)" if body.get("adopted") else ""))
    return 0


def cmd_account(args: argparse.Namespace) -> int:
    """Show the active accounts, or switch one by hand (the running kiko sees it within its catalog TTL)."""
    from . import backends as B
    db = _open(args, create=bool(args.backend))
    if db is None:
        return 1
    if not args.backend:
        for vendor in ([args.vendor] if args.vendor else list(B.VENDORS)):
            if vendor not in B.VENDORS:
                return _err(f"unknown vendor {vendor}")
            active = db.settings().get(B.ACTIVE_KEY.format(vendor=vendor)) or "-"
            others = [b["name"] for b in db.list_backends() if b.get("vendor") == vendor and b["name"] != active]
            print(f"{vendor}: active {active}; others: {', '.join(others) or '-'}")
        return 0
    if args.vendor not in B.VENDORS:
        return _err(f"unknown vendor {args.vendor}")
    b = db.get_backend(args.backend)
    if b is None or b.get("vendor") != args.vendor:
        return _err(f"{args.backend} is not a {args.vendor} account")
    if not b.get("enabled"):
        return _err(f"backend {args.backend} is disabled")
    key = B.ACTIVE_KEY.format(vendor=args.vendor)
    old = db.settings().get(key) or "-"
    db.set_setting(key, args.backend)
    line = f"account switch {args.vendor}: {old} -> {args.backend} (cli)"
    logging.getLogger("kiko_lite.management").info(line)
    print(f"kiko: {line}")
    return 0


def cmd_account_launchers(args: argparse.Namespace) -> int:
    from . import launchers
    home = _home_of(args)
    out = Path(args.dir) if args.dir else launchers.default_dir(home)
    try:
        paths = launchers.write_launchers(home, out)
    except (OSError, ValueError) as e:
        return _err(str(e))
    for p in paths:
        print(f"kiko: wrote {p}")
    print("kiko: first use: claude-personal auth login")
    return 0


def cmd_move_keys(args: argparse.Namespace) -> int:
    """Copy keys of path references from the legacy keystore target to their profile folder (local; the value is
    never shown; the legacy entry is deleted only after a read-back)."""
    from .keys import move_legacy_key, parse_key_ref
    db = _open(args, readonly=True)
    if db is None:
        return 1
    refs = {r.get("key_ref") for r in db.models()} | {b.get("key_ref") for b in db.list_backends()}
    bad = 0
    for ref in sorted(r for r in refs if isinstance(r, str)):
        try:
            _, profile, name = parse_key_ref(ref)
        except ValueError:
            continue
        if profile:
            res = move_legacy_key(profile, name)
            bad += res == "failed"
            print(f"kiko: {ref}: {res}")
    return 1 if bad else 0


# ---- parser -----------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", metavar="PATH", help=f"database file (default: {kconfig.database_path()})")
    p = argparse.ArgumentParser(prog="kiko", description="kiko-lite: Anthropic API in front of other providers")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name: str, fn: Any, help: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, parents=[common], help=help)
        sp.set_defaults(func=fn)
        return sp

    s = add("serve", cmd_serve, "run the server (needs MASTER_KEY in env or keystore, or --no-auth)")
    s.add_argument("--no-auth", action="store_true",
                   help="home mode: accept requests without a client key (also env KIKO_AUTH=none); trusted LAN only")
    s.add_argument("--host", default=None, help=f"bind address (default: [proxy] host of {kconfig.TOML_NAME}, now {kconfig.proxy_host()})")
    s.add_argument("--port", type=int, default=None, help=f"port (default: [proxy] port or base_port of {kconfig.TOML_NAME}, now {kconfig.proxy_port()})")
    s.add_argument("--upstream-timeout", default=None, metavar="SECONDS",
                   help="seconds to wait on a model for the first byte and between chunks (default: [proxy] "
                        f"upstream_timeout of {kconfig.TOML_NAME}, now {kconfig.value('proxy.upstream_timeout'):g}); "
                        "a model's own timeout wins")
    s.add_argument("--rss-limit-mb", type=float, default=None, metavar="MB",
                   help="restart gracefully (exit code 75, for systemd Restart=on-failure) when the process "
                        "memory passes MB; default: no limit")
    s = add("config", cmd_config, "show the resolved paths, hosts, ports and settings (never a secret)")
    s.add_argument("--json", action="store_true", help="machine readable (one key per line; for scripts, units, trays)")
    s.add_argument("--get", metavar="KEY", help="print only the value of one top-level key, e.g. proxy_port")
    s = add("import", cmd_import, "import an old kiko.yaml once (models, aliases, settings; keys -> keystore)")
    s.add_argument("yaml")
    s.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    s = add("add-model", cmd_add_model, "add or update a model")
    s.add_argument("alias")
    s.add_argument("--provider", metavar="PROVIDER/ID", help="e.g. gemini/gemini-3.8-flash (old form; or --backend)")
    s.add_argument("--api-key-env", metavar="NAME", help="NAME of the API key (not the key); with --provider")
    s.add_argument("--backend", metavar="NAME", help="v13: the backend (see backends); with --upstream")
    s.add_argument("--upstream", metavar="ID", help="v13: the model id sent to the backend")
    s.add_argument("--key-ref", dest="key_ref", metavar="REF", help="v13 with --backend: override the backend's key")
    s.add_argument("--api-base", metavar="URL",
                   help=f"own API base (https); refused for {ptable.fixed_base_hint()}, whose base kiko fixes")
    s.add_argument("--class", dest="model_class", type=_class, default=None, metavar="CLASS",
                   help="the PRIMARY class from list-classes (default: the first --role, else SONNET)")
    s.add_argument("--role", metavar="A,B,C",
                   help="all classes (roles) the model serves, comma separated, e.g. OPUS,CODER,EYES; the primary "
                        "(--class, else the first one) is always included; a model keeps at least one role; "
                        "kept when omitted")
    s.add_argument("--display-name", metavar="TEXT",
                   help="human name for the catalog export, e.g. \"Anthropic Opus 5.5\" (kept when omitted; empty clears)")
    s.add_argument("--priority", type=int, default=100)
    s.add_argument("--price-in", type=float, metavar="USD_PER_MTOK")
    s.add_argument("--price-out", type=float, metavar="USD_PER_MTOK")
    s.add_argument("--price-cache", type=float, metavar="USD_PER_MTOK", help="cache-read price")
    s.add_argument("--thinking", choices=THINKING_MODES,
                   help="OpenAI-compatible models: off = send chat_template_kwargs enable_thinking=false, on = true, "
                        "off-prompt = add a /no_think system line, default = send nothing (kept when omitted)")
    s.add_argument("--timeout", metavar="SECONDS",
                   help="upstream timeout of this model in seconds (first byte, then idle between chunks; for slow "
                        "free models); 0 or 'default' = use [proxy] upstream_timeout (kept when omitted)")
    s.add_argument("--context-window", type=int, metavar="TOKENS",
                   help="context window of the model in tokens (kept when omitted; unknown = not set)")
    s.add_argument("--max-output", type=int, metavar="TOKENS",
                   help="largest answer of the model in tokens (kept when omitted; unknown = not set)")
    s.add_argument("--toolshim", choices=TOOLSHIM_MODES,
                   help="on = turn a tool call the model wrote as text into a real tool call; off = leave answers "
                        "alone (kept when omitted)")
    add("backends", cmd_backends, "list backends (name, kind, profile, models, status, base)")
    s = add("add-backend", cmd_add_backend, "add or update a backend (a routing prefix <backend>/<model>)")
    s.add_argument("name")
    s.add_argument("--from-catalogue", action="store_true", help="start from the catalogue defaults (e.g. "
                   "claude-personal, opencode, openrouter)")
    s.add_argument("--kind", choices=("provider", "openai_compat", "local_proxy", "cli_gateway"))
    s.add_argument("--base-url", dest="base_url", metavar="URL")
    s.add_argument("--key-ref", dest="key_ref", metavar="REF", help="NAME, env:NAME, keystore:NAME or /<profile>/NAME")
    s.add_argument("--profile", choices=("WORK", "PERSONAL", "FREE"))
    s.add_argument("--launcher", choices=("cgw",))
    s.add_argument("--port", type=int)
    s.add_argument("--config-dir", dest="config_dir", metavar="sessions",
                   help="'sessions' = <home>/sessions/<name> (the only allowed folder); empty = the CLI default")
    s.add_argument("--vendor", choices=("anthropic",))
    s.add_argument("--note")
    for flag in ("confidential-ok", "allow-env-keys", "managed", "autostart", "enabled"):
        s.add_argument(f"--{flag}", dest=flag.replace("-", "_"), choices=("0", "1"))
    for name, fn in (("start-backend", lambda a: _backend_action(a, "start")),
                     ("stop-backend", lambda a: _backend_action(a, "stop"))):
        s = add(name, fn, f"{name.split('-')[0]} a managed backend in the running kiko")
        s.add_argument("name")
    s = add("account", cmd_account, "show the active accounts, or switch: account anthropic claude-personal")
    s.add_argument("vendor", nargs="?")
    s.add_argument("backend", nargs="?")
    s = add("account-launchers", cmd_account_launchers, "write the claude-personal launchers (.cmd and sh)")
    s.add_argument("--dir", metavar="DIR", help="where to write them (default: next to the kiko tools)")
    add("move-keys", cmd_move_keys, "copy path-referenced keys from the old keystore target to profile folders")
    add("list-providers", cmd_list_providers, "list providers (name, API base, key name, models using it)")
    s = add("add-provider", cmd_add_provider, "add or update a provider offered by the web form")
    s.add_argument("name", help="lower case, e.g. gemini; becomes the PROVIDER/ prefix of a model")
    s.add_argument("--api-base", required=True, metavar="URL", help="default API base (https)")
    s.add_argument("--api-key-env", required=True, metavar="NAME", help="NAME of the API key (not the key)")
    s = add("delete-provider", cmd_delete_provider, "delete a provider no model uses")
    s.add_argument("name")
    add("list-models", cmd_list_models, "list models, aliases and settings")
    s = add("export-models", cmd_export_models, "write the model catalog as XML (key names only, no key values)")
    s.add_argument("--xml", action="store_true", help="XML format (docs/schema/kiko-models.xsd)")
    s.add_argument("--out", metavar="FILE", help="write to FILE instead of stdout")
    s = add("import-models", cmd_import_models,
            "upsert models from a catalog XML file (all or nothing; new models start disabled)")
    s.add_argument("--xml", metavar="FILE", required=True, help="catalog file written by export-models --xml")
    s.add_argument("--dry-run", action="store_true", help="show what would be added / changed, write nothing")
    s.add_argument("--allow-retarget", action="store_true",
                   help="also re-point existing models (name, key or api_base changed); they are left disabled")
    add("list-classes", cmd_list_classes, "list model classes (name, keyword, role, enabled models)")
    s = add("add-class", cmd_add_class, "add a model class (detected by KEYWORD in the requested model name)")
    s.add_argument("name", help="upper-case, e.g. VOICE")
    s.add_argument("--keyword", required=True, help="lower-case text looked for in the requested model name")
    s.add_argument("--role", default="", help="what the class is for")
    for name in ("enable", "disable", "delete"):
        s = add(f"{name}-model", lambda a, n=name: _change(a, n), f"{name} a model")
        s.add_argument("alias")
    s = add("set-thinking", cmd_set_thinking, "set a model's thinking switch (default sends nothing)")
    s.add_argument("alias")
    s.add_argument("mode", choices=THINKING_MODES)
    s = add("set-toolshim", cmd_set_toolshim, "set a model's toolshim (on = parse text tool calls; default off)")
    s.add_argument("alias")
    s.add_argument("mode", choices=TOOLSHIM_MODES)
    s = add("set-timeout", cmd_set_timeout, "set a model's upstream timeout (default = the global timeout)")
    s.add_argument("alias")
    s.add_argument("seconds", metavar="SECONDS|default", help="e.g. 600; 0 or default clears it")
    s = add("add-alias", cmd_add_alias, "route client model names matching GLOB to a model alias")
    s.add_argument("glob")
    s.add_argument("target")
    s = add("delete-alias", cmd_delete_alias, "remove an alias glob")
    s.add_argument("glob")
    s = add("set-setting", cmd_set_setting, f"set one of: {', '.join(SETTING_KEYS)}")
    s.add_argument("key")
    s.add_argument("value")
    s = add("unset-setting", cmd_unset_setting, "remove a setting")
    s.add_argument("key")
    s = add("fix-key", cmd_fix_key, "move a key VALUE found in a legacy row's api_key_env into the keystore")
    s.add_argument("alias")
    s = add("costs", cmd_costs, "cost summary from the billing table")
    s.add_argument("--days", type=int, default=30)
    s = add("doctor", cmd_doctor, "check the installation (no network unless --ping, never prints a secret)")
    s.add_argument("--json", action="store_true",
                   help="the model-list report as JSON (keys present, last ping, config problems; for the trays)")
    s.add_argument("--ping", action="store_true",
                   help="with --json: ping every model whose key is present (4 at a time, minimal requests that may "
                        "cost a little; paid models are skipped once the monthly cap is reached) and store the result")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
