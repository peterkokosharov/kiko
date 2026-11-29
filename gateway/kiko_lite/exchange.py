# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Model lists in and out: kiko XML, kiko YAML and a LiteLLM proxy ``config.yaml`` that runs as it is
(docs/design/2026-11-28-kiko-models-keys-ping-exchange.md, section 4).

* ``export(rows, fmt)``: database rows (``Database.models()``) -> file bytes. Key NAMES only, never a value.
* ``parse(data, fmt, classes)``: file -> ``Parsed(entries, errors, losses)``. Every format becomes the same checked
  ``catalog_xml.Entry`` (the YAML forms are turned into ``<model>`` elements and checked by the XML rules), so the
  validation is written once. Any error = no entries (nothing may be written). YAML errors carry ``line N:``.
* ``run_import(db_path, data, fmt, dry_run=True)``: the diff (added / changed / unchanged / removed), then - only
  with ``dry_run=False`` and no error - one transaction after a timestamped backup. New models start disabled; a
  re-pointed model (model id, key or api_base changed) needs ``allow_retarget`` and is left disabled; models that
  are not in the file are deleted only with ``prune``.

The YAML writer is our own (block style, strings quoted whenever a YAML 1.1 reader such as PyYAML could read them
as something else, floats always with a dot); the reader is ``kiko_lite.yaml_lite``. Standard library only.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import yaml_lite

from . import catalog_xml
from . import providers as ptable
from .db import CLASSES, DEFAULT_CLASSES, Database
from .keys import effective_key_ref, parse_key_ref
from .resolver import MappingError, custom_provider_names, map_row, valid_key_name

FORMATS = ("xml", "yaml", "litellm")
CONTENT_TYPES = {"xml": "application/xml; charset=utf-8", "yaml": "application/yaml; charset=utf-8",
                 "litellm": "application/yaml; charset=utf-8"}
YAML_VERSION = 1
LITELLM_MASTER_KEY = "LITELLM_MASTER_KEY"
DEFAULT_TIMEOUT = 300.0  # kiko [proxy] upstream_timeout default; the caller passes the configured one

# kiko canonical provider -> LiteLLM prefix (docs.litellm.ai, 2026-11-28); "custom" = an OpenAI compatible endpoint
# kiko's gemini/ rows stay LiteLLM gemini/ (LiteLLM's own native Gemini support), without an api_base.
LITELLM_PREFIX = {"gemini": "gemini", "nvidia": "nvidia_nim", "openai": "openai", "groq": "groq",
                  "dashscope": "dashscope", "mistral": "mistral", "custom": "openai", "deepseek": "deepseek",
                  "xai": "xai", "azure": "azure", "ollama": "ollama_chat", "vllm": "hosted_vllm",
                  "llamacpp": "openai", "lmstudio": "lm_studio"}
# LiteLLM always needs the api_base for these (nvidia: explicit is safer than LiteLLM's own default)
LITELLM_NEEDS_BASE = frozenset({"nvidia", "dashscope", "custom", "azure", "ollama", "vllm", "llamacpp", "lmstudio"})
# LiteLLM prefix -> kiko provider prefix
FROM_LITELLM = {"gemini": "gemini", "nvidia_nim": "nvidia", "openai": "openai", "groq": "groq",
                "dashscope": "dashscope", "mistral": "mistral", "deepseek": "deepseek", "xai": "xai",
                "azure": "azure", "ollama_chat": "ollama", "ollama": "ollama", "hosted_vllm": "vllm",
                "lm_studio": "lmstudio"}
LITELLM_PARAMS_KEPT = ("model", "api_base", "api_key", "timeout")
LITELLM_TOP = ("model_list", "litellm_settings", "router_settings", "general_settings", "environment_variables",
               "credential_list")
ENV_REF = "os.environ/"

YAML_TOP = ("kiko_models",)
YAML_CATALOG = ("version", "models")
YAML_MODEL = ("id", "name", "model", "key", "key_ref", "api_base", "enabled", "status", "roles", "context",
              "max_output", "price", "priority", "thinking", "timeout", "toolshim", "last_ping")
YAML_PRICE = ("in", "out", "cache_read")
YAML_PING = ("at", "ok", "ms", "error")


# ---- YAML writer ------------------------------------------------------------------------------------------------

# plain only when it starts with a letter, "_" or "/": a leading digit could be a YAML 1.1 date, time or
# sexagesimal number for PyYAML (LiteLLM) even where kiko_lite.yaml_lite reads a string
_PLAIN = re.compile(r"[A-Za-z_/][A-Za-z0-9_ ./:@+()=,-]*\Z")


def _float(x: float) -> str:
    if not math.isfinite(x):
        raise ValueError("a YAML export holds finite numbers only")
    text = repr(float(x))
    if "e" in text:
        mant, _, exp = text.partition("e")
        if "." not in mant:
            mant += ".0"
        if exp[0] not in "+-":
            exp = "+" + exp
        return f"{mant}e{exp}"
    return text


def _str(s: str) -> str:
    plain = (_PLAIN.match(s) is not None and ": " not in s and " #" not in s and not s.endswith((":", " "))
             and not s.startswith("- ") and yaml_lite.load(f"k: {s}") == {"k": s})
    return s if plain else json.dumps(s, ensure_ascii=False)


def _scalar(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return _float(v)
    if isinstance(v, str):
        return _str(v)
    if isinstance(v, (list, tuple)) and not v:
        return "[]"
    if isinstance(v, dict) and not v:
        return "{}"
    raise TypeError(f"cannot write {type(v).__name__} as YAML")


def _emit(obj: Any, ind: int, out: list[str]) -> None:
    sp = " " * ind
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = _str(str(k))
            if isinstance(v, (dict, list, tuple)) and v:
                out.append(f"{sp}{key}:")
                _emit(v, ind + 2, out)
            else:
                out.append(f"{sp}{key}: {_scalar(v)}")
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            if isinstance(item, dict) and item:
                sub: list[str] = []
                _emit(item, ind + 2, sub)
                sub[0] = sp + "- " + sub[0][ind + 2:]
                out.extend(sub)
            elif isinstance(item, (list, tuple)) and item:
                out.append(f"{sp}-")
                _emit(item, ind + 2, out)
            else:
                out.append(f"{sp}- {_scalar(item)}")
    else:
        out.append(sp + _scalar(obj))


def dump_yaml(obj: Any, comments: Iterable[str] = ()) -> str:
    """``obj`` (dicts, lists, str, int, float, bool, None) as block YAML that ``kiko_lite.yaml_lite`` and YAML 1.1
    readers read back to the same values; ``comments`` become ``# `` lines on top."""
    out = [("# " + c).rstrip() for c in comments]
    _emit(obj, 0, out)
    return "\n".join(out) + "\n"


# ---- kiko YAML --------------------------------------------------------------------------------------------------

def _num(x: Any) -> float | int:
    f = float(x)
    return int(f) if f.is_integer() and abs(f) < 1e15 else f


def yaml_model(row: Mapping[str, Any]) -> dict[str, Any]:
    """One database row in the kiko YAML shape (the same content as ``catalog_xml.model_element``)."""
    alias = str(row["alias"])
    m: dict[str, Any] = {"id": alias}
    if (row.get("display_name") or "").strip() and row["display_name"].strip() != alias:
        m["name"] = row["display_name"].strip()
    m["model"] = str(row.get("provider") or "")
    m["key"] = catalog_xml.show_name(row.get("api_key_env"))
    ref = effective_key_ref(row)
    if ref and ref != row.get("api_key_env"):
        m["key_ref"] = ref
    if row.get("api_base"):
        m["api_base"] = str(row["api_base"])
    m["enabled"] = bool(row.get("enabled"))
    m["status"] = str(row.get("status") or "unknown")
    m["roles"] = list(row.get("roles") or [row.get("model_class") or "SONNET"])
    for tag, col in (("context", "context_window"), ("max_output", "max_output")):
        v = row.get(col)
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            m[tag] = v
    if catalog_xml.is_free(row):
        m["price"] = "free"
    elif row.get("price_in_per_mtok") is not None and row.get("price_out_per_mtok") is not None:
        price = {"in": _num(row["price_in_per_mtok"]), "out": _num(row["price_out_per_mtok"])}
        if row.get("price_cache_read_per_mtok") is not None:
            price["cache_read"] = _num(row["price_cache_read_per_mtok"])
        m["price"] = price
    m["priority"] = int(row.get("priority") if row.get("priority") is not None else 100)
    if row.get("thinking"):
        m["thinking"] = str(row["thinking"])
    if row.get("timeout") is not None:
        m["timeout"] = _num(row["timeout"])
    if row.get("toolshim"):
        m["toolshim"] = str(row["toolshim"])
    if row.get("last_ping_at"):
        ping: dict[str, Any] = {"at": str(row["last_ping_at"]), "ok": bool(row.get("last_ping_ok"))}
        if isinstance(row.get("last_ping_ms"), int):
            ping["ms"] = row["last_ping_ms"]
        if row.get("last_ping_error") and not row.get("last_ping_ok"):
            ping["error"] = str(row["last_ping_error"])
        m["last_ping"] = ping
    return m


def export_yaml(rows: list[dict[str, Any]]) -> bytes:
    models = [yaml_model(r) for r in sorted(rows, key=lambda r: (str(r["alias"]).lower(), str(r["alias"])))]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    head = [f"kiko model catalog, format {YAML_VERSION}, written {stamp}",
            "key: the NAME of the API key (never the key); key_ref: where it lives (env:, keystore:, dotenv:)",
            "status and last_ping are information only and are never imported"]
    return dump_yaml({"kiko_models": {"version": YAML_VERSION, "models": models}}, head).encode("utf-8")


# ---- line numbers for semantic YAML errors ---------------------------------------------------------------------

class _Lines:
    """Finds the line of a key path in a YAML text (the reader returns plain dicts without positions)."""

    def __init__(self, text: str) -> None:
        self.rows: list[tuple[int, int, str]] = []  # (line number, indent, content without comment)
        for no, raw in enumerate(text.lstrip("﻿").splitlines(), 1):
            content = raw.split(" #", 1)[0].rstrip()
            if content.strip() and not content.lstrip().startswith("#"):
                self.rows.append((no, len(content) - len(content.lstrip()), content.strip()))

    def find(self, path: Sequence[str | int]) -> int | None:
        """Line of ``path`` (keys and list indexes), e.g. ``["kiko_models", "models", 2, "price", "euro"]``."""
        start, line = 0, None
        for part in path:
            hit = None
            if isinstance(part, int):
                dashes = [i for i in range(start, len(self.rows)) if self.rows[i][2].startswith("-")]
                if dashes:
                    ind = self.rows[dashes[0]][1]
                    dashes = [i for i in dashes if self.rows[i][1] == ind]
                if part < len(dashes):
                    hit = dashes[part]
            else:
                pat = re.compile(r"(?:-\s+)*[\"']?" + re.escape(part) + r"[\"']?\s*:(?:\s|$)")
                hit = next((i for i in range(start, len(self.rows)) if pat.match(self.rows[i][2])), None)
            if hit is None:
                return line
            line, start = self.rows[hit][0], hit + (0 if isinstance(part, int) else 1)
        return line


def _at(lines: _Lines, path: Sequence[str | int], msg: str) -> str:
    no = lines.find(path)
    return f"line {no}: {msg}" if no else msg


# ---- YAML model dict -> <model> element ----------------------------------------------------------------------

def _scalar_text(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return catalog_xml.num(v)
    return "" if v is None else str(v)


def _model_element(m: Mapping[str, Any], errors: list[str], where: str) -> ET.Element:
    """A checked-shape YAML model dict -> ``<model>`` for ``catalog_xml._parse_model`` (it checks the values)."""
    el = ET.Element("model", {"id": _scalar_text(m.get("id"))})
    enabled = m.get("enabled", False)
    if not isinstance(enabled, bool):
        errors.append(f"{where}: enabled must be true or false")
        enabled = False
    el.set("enabled", "true" if enabled else "false")
    name = m.get("name")
    catalog_xml._text(el, "alias", _scalar_text(name) if name not in (None, "") else _scalar_text(m.get("id")))
    for key, tag in (("model", "name"), ("key", "key"), ("key_ref", "key_ref"), ("api_base", "api_base")):
        v = m.get(key)
        if v is not None:
            if isinstance(v, (dict, list)):
                errors.append(f"{where}: {key} must be a single value")
            else:
                catalog_xml._text(el, tag, _scalar_text(v))
    roles = m.get("roles")
    if isinstance(roles, str):
        roles = [roles]
    rs = ET.SubElement(el, "roles")
    if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
        errors.append(f"{where}: roles must be a list of class names")
    else:
        for i, r in enumerate(roles):
            x = catalog_xml._text(rs, "role", r)
            if i == 0:
                x.set("primary", "true")
    for tag in ("context", "max_output"):
        v = m.get(tag)
        if isinstance(v, (dict, list, bool)):
            errors.append(f"{where}: {tag} must be a whole number")
            v = None
        catalog_xml._text(el, tag, _scalar_text(v) or None)
    price = ET.SubElement(el, "price", {"per": "1M"})
    p = m.get("price")
    if isinstance(p, dict):
        for k in YAML_PRICE:
            if p.get(k) is not None:
                if isinstance(p[k], (bool, dict, list)):
                    errors.append(f"{where}: price {k} must be a number")
                else:
                    catalog_xml._text(price, k, _scalar_text(p[k]))
    elif isinstance(p, str):
        price.text = p
    elif p is not None:
        errors.append(f"{where}: price must be free, a mapping in/out[/cache_read] or empty")
    pr = m.get("priority", 100)
    catalog_xml._text(el, "priority", _scalar_text(pr) if not isinstance(pr, bool) else "x")
    for key in ("thinking", "timeout", "toolshim"):
        if m.get(key) is not None:
            catalog_xml._text(el, key, _scalar_text(m[key]))
    return el


@dataclass
class Parsed:
    entries: list[catalog_xml.Entry] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    losses: list[str] = field(default_factory=list)


def _value_scan(text: str) -> list[str]:
    """A key VALUE anywhere in the file (comments too) refuses it; the line is given, the text never."""
    for no, line in enumerate(text.splitlines(), 1):
        if catalog_xml.VALUE_LIKE.search(line):
            return [f"line {no}: text that looks like an API key value; the file is refused (only key NAMES belong "
                    "in it)"]
    return []


def _check_entries(elements: list[tuple[ET.Element, str]], classes: Collection[str], custom: Collection[str],
                   errors: list[str]) -> list[catalog_xml.Entry]:
    entries: list[catalog_xml.Entry] = []
    seen: set[str] = set()
    for el, where in elements:
        e = catalog_xml._parse_model(el, classes, custom)
        errors.extend(f"{where}: {m}" for m in e.errors)
        if e.alias in seen:
            errors.append(f"{where}: model '{e.alias}': id appears twice")
        seen.add(e.alias)
        entries.append(e)
    return entries


def _load_yaml(data: bytes) -> tuple[Any, str, list[str]]:
    if len(data) > catalog_xml.MAX_FILE_BYTES:
        return None, "", [f"file is larger than {catalog_xml.MAX_FILE_BYTES // 1_000_000} MB"]
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, "", ["the file is not UTF-8"]
    found = _value_scan(text)
    if found:
        return None, text, found
    try:
        return yaml_lite.load(text), text, []
    except yaml_lite.YamlError as e:
        return None, text, [str(e)]


def _unknown(lines: _Lines, path: list[str | int], got: Mapping[Any, Any], allowed: Sequence[str],
             errors: list[str]) -> None:
    for k in got:
        if k not in allowed:
            errors.append(_at(lines, [*path, str(k)], f"unknown key '{str(k)[:40]}' (allowed: {', '.join(allowed)})"))


def parse_yaml(data: bytes, classes: Collection[str], custom: Collection[str] = ()) -> Parsed:
    doc, text, errors = _load_yaml(data)
    if errors:
        return Parsed(errors=errors)
    lines = _Lines(text)
    if not isinstance(doc, dict) or "kiko_models" not in doc:
        return Parsed(errors=["the file must start with the key kiko_models"])
    _unknown(lines, [], doc, YAML_TOP, errors)
    cat = doc["kiko_models"]
    if not isinstance(cat, dict):
        return Parsed(errors=errors + [_at(lines, ["kiko_models"], "kiko_models must be a mapping")])
    _unknown(lines, ["kiko_models"], cat, YAML_CATALOG, errors)
    if cat.get("version") != YAML_VERSION:
        errors.append(_at(lines, ["kiko_models", "version"], f"version must be {YAML_VERSION}"))
    models = cat.get("models") or []
    if not isinstance(models, list):
        return Parsed(errors=errors + [_at(lines, ["kiko_models", "models"], "models must be a list")])
    elements = []
    for i, m in enumerate(models):
        base = ["kiko_models", "models", i]
        no = lines.find(base)
        where = f"line {no}" if no else f"model {i + 1}"
        if not isinstance(m, dict):
            errors.append(f"{where}: a model must be a mapping")
            continue
        _unknown(lines, base, m, YAML_MODEL, errors)
        if isinstance(m.get("price"), dict):
            _unknown(lines, [*base, "price"], m["price"], YAML_PRICE, errors)
        if m.get("last_ping") is not None:
            if isinstance(m["last_ping"], dict):
                _unknown(lines, [*base, "last_ping"], m["last_ping"], YAML_PING, errors)
            else:
                errors.append(f"{where}: last_ping must be a mapping")
        elements.append((_model_element(m, errors, where), where))
    if errors:
        return Parsed(errors=errors)
    entries = _check_entries(elements, classes, custom, errors)
    return Parsed(entries=[] if errors else entries, errors=errors)


def parse_xml(data: bytes, classes: Collection[str], custom: Collection[str] = ()) -> Parsed:
    entries, errors = catalog_xml.parse_catalog(data, classes, custom)
    return Parsed(entries=[] if errors else entries, errors=errors)


# ---- LiteLLM proxy config ----------------------------------------------------------------------------------------

def _rank(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """kiko's order inside a class: status ok, unknown, then error; priority, then id."""
    order = {"ok": 0, "unknown": 1}
    return sorted(rows, key=lambda r: (order.get(r.get("status") or "unknown", 2), r.get("priority") or 100,
                                       r.get("id") or 0))


def litellm_params(row: Mapping[str, Any], custom: Collection[str] = ()) -> dict[str, Any]:
    """LiteLLM ``litellm_params`` for one row; MappingError when kiko cannot serve the row either."""
    if not valid_key_name(row.get("api_key_env")):  # a legacy row holding a key VALUE: never written out
        raise MappingError("api_key_env is not a valid key NAME (run fix-key)")
    m = map_row(row, custom)
    prefix = LITELLM_PREFIX.get(m.provider)
    if prefix is None:
        raise MappingError(f"provider {m.provider} has no LiteLLM mapping")
    out: dict[str, Any] = {"model": f"{prefix}/{m.model_id}"}
    base = str(row.get("api_base") or "").strip() or None
    if m.provider in LITELLM_NEEDS_BASE or (m.provider == "openai" and base):
        out["api_base"] = base or str(m.entry["base_url"])
    out["api_key"] = ENV_REF + str(row["api_key_env"])
    if row.get("timeout") is not None:
        out["timeout"] = _num(row["timeout"])
    return out


def _model_info(row: Mapping[str, Any], params: Mapping[str, Any], custom: Collection[str]) -> dict[str, Any]:
    info: dict[str, Any] = {}
    if isinstance(row.get("context_window"), int) and row["context_window"] > 0:
        info["max_input_tokens"] = row["context_window"]
    if isinstance(row.get("max_output"), int) and row["max_output"] > 0:
        info["max_output_tokens"] = row["max_output"]
    if catalog_xml.is_free(row):
        info["input_cost_per_token"] = 0.0
        info["output_cost_per_token"] = 0.0
    elif row.get("price_in_per_mtok") is not None and row.get("price_out_per_mtok") is not None:
        info["input_cost_per_token"] = float(row["price_in_per_mtok"]) / 1e6
        info["output_cost_per_token"] = float(row["price_out_per_mtok"]) / 1e6
        if row.get("price_cache_read_per_mtok") is not None:
            info["cache_read_input_token_cost"] = float(row["price_cache_read_per_mtok"]) / 1e6
    info["kiko_roles"] = list(row.get("roles") or [row.get("model_class") or "SONNET"])
    info["kiko_priority"] = int(row.get("priority") if row.get("priority") is not None else 100)
    if (row.get("display_name") or "").strip():
        info["kiko_display_name"] = row["display_name"].strip()
    ref = effective_key_ref(row)
    if ref and ref != row.get("api_key_env"):
        info["kiko_key_ref"] = ref
    try:
        back, _base, _note = _from_litellm_model(str(params["model"]), params.get("api_base"))
    except ValueError:
        back = None
    if back != row.get("provider"):
        info["kiko_model"] = str(row.get("provider"))
    return info


def export_litellm(rows: list[dict[str, Any]], classes: Sequence[Mapping[str, Any]] | None = None,
                   custom: Collection[str] = (), upstream_timeout: float = DEFAULT_TIMEOUT) -> bytes:
    """A LiteLLM proxy config that runs as it is (``litellm --config config.yaml``): enabled, mappable models, one
    group per kiko class (its keyword as model_name, the best model, the rest as fallbacks), retry / timeout
    defaults and the master key as an environment reference. The header lists the variables to set."""
    if classes is None:
        classes = [{"name": n, "keyword": k} for n, k, _, _ in DEFAULT_CLASSES]
    ordered = sorted(rows, key=lambda r: (str(r["alias"]).lower(), str(r["alias"])))
    model_list: list[dict[str, Any]] = []
    served: list[dict[str, Any]] = []
    left_out: list[str] = []
    env_names: dict[str, str] = {}
    params_of: dict[str, dict[str, Any]] = {}
    for r in ordered:
        if not r.get("enabled"):
            left_out.append(f"{r['alias']} (disabled)")
            continue
        try:
            params = litellm_params(r, custom)
        except (MappingError, ValueError, KeyError) as e:
            left_out.append(f"{r['alias']} (kiko cannot map it: {str(e)[:80]})")
            continue
        params_of[r["alias"]] = params
        served.append(r)
        ref = effective_key_ref(r) or ""
        where = {"keystore": "kiko keeps it in the OS keystore", "dotenv": "kiko keeps it in its .env file"}.get(
            ref.partition(":")[0] if ":" in ref else "", "")
        env_names.setdefault(str(r["api_key_env"]), where)
        model_list.append({"model_name": r["alias"], "litellm_params": params,
                           "model_info": _model_info(r, params, custom)})
    aliases = {r["alias"] for r in rows}
    fallbacks: list[dict[str, list[str]]] = []
    for c in classes:
        name, keyword = str(c["name"]), str(c["keyword"])
        members = _rank([r for r in served if name in (r.get("roles") or [r.get("model_class")])])
        if not members or keyword in aliases:
            continue
        best = members[0]
        model_list.append({"model_name": keyword, "litellm_params": dict(params_of[best["alias"]]),
                           "model_info": {"kiko_class": name, "kiko_model_group_of": best["alias"]}})
        if len(members) > 1:
            fallbacks.append({keyword: [m["alias"] for m in members[1:]]})
    litellm_settings: dict[str, Any] = {"drop_params": True, "num_retries": 2,
                                        "request_timeout": _num(upstream_timeout)}
    if fallbacks:
        litellm_settings["fallbacks"] = fallbacks
    conf = {
        "model_list": model_list,
        "litellm_settings": litellm_settings,
        "router_settings": {"routing_strategy": "simple-shuffle", "num_retries": 2, "timeout": _num(upstream_timeout),
                            "allowed_fails": 3},
        "general_settings": {"master_key": ENV_REF + LITELLM_MASTER_KEY},
    }
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    head = [f"LiteLLM proxy config exported by kiko, {stamp}. Run: litellm --config config.yaml",
            "No key values are in this file. Set these environment variables before you start it:"]
    for n in sorted(env_names):
        head.append(f"  {n}" + (f"   ({env_names[n]})" if env_names[n] else ""))
    head.append(f"  {LITELLM_MASTER_KEY}   (any secret you choose; clients send it as their API key)")
    head.append("Class groups: model_name = the kiko class keyword (e.g. opus); fallbacks follow kiko's order.")
    if left_out:
        head.append("Left out:")
        head.extend(f"  {x}" for x in left_out)
    return dump_yaml(conf, head).encode("utf-8")


def _host(base: str | None) -> str:
    from urllib.parse import urlsplit
    return (urlsplit(base).hostname or "").lower() if base else ""


def _from_litellm_model(model: str, api_base: Any) -> tuple[str, str | None, str | None]:
    """LiteLLM ``model`` (+ api_base) -> (kiko provider text, kiko api_base, loss note or None). ValueError when
    kiko has no such provider."""
    prefix, sep, rest = model.partition("/")
    if not sep or not rest:
        raise ValueError("model has no provider prefix")
    base = str(api_base).strip() if isinstance(api_base, str) and api_base.strip() else None
    kiko = FROM_LITELLM.get(prefix.lower())
    if kiko is None:
        raise ValueError(f"provider '{prefix}' is not supported by kiko")
    fixed = ptable.fixed_base_names()
    if kiko == "openai" and base:  # an OpenAI compatible endpoint: a fixed-base provider kiko knows by its host?
        for name in fixed:
            if _host(ptable.PROVIDERS[name]["base_url"]) == _host(base):
                kiko = name
                break
    note = None
    if kiko in fixed:
        if base and _host(base) != _host(str(ptable.PROVIDERS[kiko]["base_url"])):
            note = f"api_base {base} dropped (kiko fixes the base of {kiko})"
        base = None
    return f"{kiko}/{rest}", base, note


def _per_mtok(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(f"{float(x) * 1e6:.12g}")


def _safe_alias(name: str) -> str:
    out = re.sub(r"[^A-Za-z0-9._:-]+", "-", name).strip("-")[:128]
    return out or "model"


def parse_litellm(data: bytes, classes: Collection[str], custom: Collection[str] = (),
                  keywords: Sequence[tuple[str, str]] | None = None) -> Parsed:
    doc, text, errors = _load_yaml(data)
    if errors:
        return Parsed(errors=errors)
    lines = _Lines(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("model_list"), list):
        return Parsed(errors=["a LiteLLM config needs a model_list (a list of models)"])
    if keywords is None:
        keywords = [(n, k) for n, k, _, _ in DEFAULT_CLASSES if n in classes]
    losses: list[str] = []
    for k in doc:
        if k == "model_list":
            continue
        if k == "environment_variables":
            losses.append("environment_variables ignored (kiko never reads key values from a file)")
        elif k in LITELLM_TOP:
            losses.append(f"{k} ignored (kiko has its own settings)")
        else:
            losses.append(_at(lines, [str(k)], f"top-level key '{str(k)[:40]}' ignored"))
    elements = []
    taken: dict[str, int] = {}
    for i, item in enumerate(doc["model_list"]):
        base = ["model_list", i]
        no = lines.find(base)
        where = f"line {no}" if no else f"model {i + 1}"
        if not isinstance(item, dict) or not isinstance(item.get("litellm_params"), dict):
            errors.append(f"{where}: each model needs model_name and litellm_params")
            continue
        info = item.get("model_info") if isinstance(item.get("model_info"), dict) else {}
        if info.get("kiko_class"):
            continue  # kiko's own class group: derived from the models, not a model
        raw_name = item.get("model_name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            errors.append(f"{where}: model_name must be text")
            continue
        params = item["litellm_params"]
        name = _safe_alias(raw_name.strip())
        if name != raw_name.strip():
            losses.append(f"{where}: model_name '{raw_name[:60]}' stored as '{name}'")
        key = params.get("api_key")
        if key is None:
            losses.append(f"{where}: {name} skipped (no api_key; kiko needs a key NAME: os.environ/NAME)")
            continue
        if not isinstance(key, str) or not key.startswith(ENV_REF):
            errors.append(f"{where}: {name}: api_key must be os.environ/NAME (a key value is never imported)")
            continue
        try:
            provider, api_base, note = _from_litellm_model(str(params.get("model") or ""), params.get("api_base"))
        except ValueError as e:
            losses.append(f"{where}: {name} skipped ({e})")
            continue
        if note:
            losses.append(f"{where}: {name}: {note}")
        kiko_model = info.get("kiko_model")
        if isinstance(kiko_model, str) and kiko_model.endswith(provider.partition("/")[2]):
            provider = kiko_model
        dropped = [k for k in params if k not in LITELLM_PARAMS_KEPT]
        if dropped:
            losses.append(f"{where}: {name}: litellm_params {', '.join(sorted(map(str, dropped)))} not kept")
        n = taken.get(name.lower(), 0) + 1
        taken[name.lower()] = n
        if n > 1:
            losses.append(f"{where}: second '{name}' (a LiteLLM load-balancing group) stored as '{name}-{n}'")
            name = f"{name}-{n}"
        roles = info.get("kiko_roles")
        if not (isinstance(roles, list) and roles):
            low = raw_name.lower()
            primary = next((c for c, kw in keywords if kw and kw in low), None)
            roles = [primary or ("SONNET" if "SONNET" in classes else next(iter(classes), "SONNET"))]
        m: dict[str, Any] = {"id": name, "model": provider, "key": key[len(ENV_REF):], "enabled": True,
                             "roles": roles, "priority": info.get("kiko_priority", 100)}
        if api_base:
            m["api_base"] = api_base
        if isinstance(info.get("kiko_key_ref"), str):
            m["key_ref"] = info["kiko_key_ref"]
        if isinstance(info.get("kiko_display_name"), str):
            m["name"] = info["kiko_display_name"]
        for src, dst in (("max_input_tokens", "context"), ("max_output_tokens", "max_output")):
            if isinstance(info.get(src), int) and not isinstance(info.get(src), bool):
                m[dst] = info[src]
        pin, pout = _per_mtok(info.get("input_cost_per_token")), _per_mtok(info.get("output_cost_per_token"))
        if pin == 0 and pout == 0:
            m["price"] = "free"
        elif pin is not None and pout is not None:
            m["price"] = {"in": pin, "out": pout}
            pc = _per_mtok(info.get("cache_read_input_token_cost"))
            if pc is not None:
                m["price"]["cache_read"] = pc
        if params.get("timeout") is not None:
            m["timeout"] = params["timeout"]
        elements.append((_model_element(m, errors, where), where))
    if errors:
        return Parsed(errors=errors, losses=losses)
    entries = _check_entries(elements, classes, custom, errors)
    losses.append("thinking and toolshim are not part of a LiteLLM config (kiko defaults apply)")
    return Parsed(entries=[] if errors else entries, errors=errors, losses=losses)


# ---- the front door ---------------------------------------------------------------------------------------------

def export(rows: list[dict[str, Any]], fmt: str, *, classes: Sequence[Mapping[str, Any]] | None = None,
           custom: Collection[str] = (), upstream_timeout: float = DEFAULT_TIMEOUT) -> bytes:
    """The rows as a file of format ``fmt`` (``FORMATS``); ValueError for an unknown format."""
    if fmt == "xml":
        return catalog_xml.export_xml(rows)
    if fmt == "yaml":
        return export_yaml(rows)
    if fmt == "litellm":
        return export_litellm(rows, classes, custom, upstream_timeout)
    raise ValueError(f"format must be one of {', '.join(FORMATS)}")


def parse(data: bytes, fmt: str, classes: Collection[str], custom: Collection[str] = (),
          keywords: Sequence[tuple[str, str]] | None = None) -> Parsed:
    """A file of format ``fmt`` -> checked entries; with any error ``entries`` is empty."""
    if fmt == "xml":
        return parse_xml(data, classes, custom)
    if fmt == "yaml":
        return parse_yaml(data, classes, custom)
    if fmt == "litellm":
        return parse_litellm(data, classes, custom, keywords)
    return Parsed(errors=[f"format must be one of {', '.join(FORMATS)}"])


def run_import(db_path: Path, data: bytes, fmt: str, *, dry_run: bool = True, allow_retarget: bool = False,
               prune: bool = False) -> dict[str, Any]:
    """Diff the file against the database; apply it (one transaction, backup first) only when ``dry_run`` is False
    and there is no error. Returns the JSON-ready report (docs/API-CONTRACT.md, POST /kiko/v1/import)."""
    db_path = Path(db_path)
    exists = db_path.exists()
    db = Database(db_path, readonly=True) if exists else None
    class_rows = db.classes() if db is not None else [{"name": n, "keyword": k} for n, k, _, _ in DEFAULT_CLASSES]
    classes = [c["name"] for c in class_rows] if db is not None else list(CLASSES)
    keywords = [(c["name"], c["keyword"]) for c in class_rows]
    existing = {r["alias"]: r for r in db.models()} if db is not None else {}
    custom = custom_provider_names(db) if db is not None else frozenset()
    parsed = parse(data, fmt, classes, custom, keywords)
    report: dict[str, Any] = {"format": fmt, "dry_run": bool(dry_run), "applied": False, "backup": None,
                              "added": [], "changed": [], "unchanged": [], "removed": [],
                              "losses": parsed.losses, "errors": list(parsed.errors)}
    if parsed.errors:
        return report
    changes = catalog_xml.plan_changes(existing, parsed.entries)
    in_file = {e.alias for e in parsed.entries}
    report["added"] = [{"name": c.entry.alias, "model": c.entry.provider, "roles": c.entry.roles}
                       for c in changes if c.action == "added"]
    report["changed"] = [{"name": c.entry.alias, "fields": c.diffs} for c in changes if c.action == "changed"]
    report["unchanged"] = [c.entry.alias for c in changes if c.action == "unchanged"]
    report["removed"] = sorted(a for a in existing if a not in in_file)
    moved = [c for c in changes if catalog_xml.retargets(c)]
    if moved and not allow_retarget:
        report["errors"] = [f"{c.entry.alias}: would be re-pointed ({', '.join(catalog_xml.retargets(c))} change); "
                            "refused without allow_retarget (then it is changed and left disabled)" for c in moved]
        return report
    todo = [c for c in changes if c.action != "unchanged"]
    drop = report["removed"] if prune else []
    if dry_run or not (todo or drop):
        return report
    if exists:
        report["backup"] = catalog_xml.backup_database(db_path).name
    wdb = Database(db_path)
    try:
        wdb.upsert_models([catalog_xml.upsert_args(c, existing.get(c.entry.alias)) for c in todo], delete=drop)
    except ValueError as e:
        report["errors"] = [f"the database refused the import ({e}); nothing was written"]
        return report
    report["applied"] = True
    return report
