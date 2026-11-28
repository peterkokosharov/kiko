# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Per-provider quirks of OpenAI chat-completions upstreams, as DATA (no adapters).

kiko talks only the OpenAI chat-completions format upstream (docs/design/2026-11-28-openai-only-upstream.md).
The providers differ in small ways; each difference is one rule in ``QUIRKS`` below and one test. A provider
entry names its rule set (``"quirks": "mistral"``); an endpoint kiko does not know uses ``custom`` (no rules).

Rules (all optional; ``RULES`` is the full list):

* ``drop``                 top-level request fields removed (the per-provider deny-list)
* ``drop_message_fields``  fields removed from every message (e.g. ``name``, ``reasoning_content``)
* ``rename``               top-level field renamed, e.g. ``max_tokens`` -> ``max_completion_tokens``
* ``stream_usage``         False = never send ``stream_options``
* ``tool_choice_map``      value -> value; the key ``"object"`` stands for a named-function choice
* ``schema_strip``         keys removed from tool parameter schemas at any depth
* ``defaults_with_tools``  fields set when tools are sent and the field is absent
* ``min_temperature``      temperature raised to at least this value
* ``model_rules``          ``[(glob, rules), ...]`` merged for upstream model ids matching the glob
* ``extra_body``           "nest" = keep a literal ``extra_body`` object (Gemini); default: merge it flat
* ``tool_signatures``      "google" = send ``extra_content.google.thought_signature`` on tool calls
* ``dummy_signature_from`` Gemini major version from which a missing signature gets Google's documented dummy
* ``forward_thinking``     True = Anthropic ``thinking`` is sent as ``{"type": ...}`` (DeepSeek)
* ``query``                URL query added to the endpoint unless the base is a ``/v1`` API (Azure legacy URLs)
* ``key_optional``         True = no key configured is fine, a placeholder is sent (local servers)
* ``note``                 text for people (doctor, docs); no effect on requests

Facts come from docs/research/2026-11-28-openai-format-only.md (official pages, 2026-11-28); rules marked
[memory] were not on a fetched page.
"""
from __future__ import annotations

import fnmatch
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode, urlsplit

RULES = frozenset({"drop", "drop_message_fields", "rename", "stream_usage", "tool_choice_map", "schema_strip",
                   "defaults_with_tools", "min_temperature", "model_rules", "extra_body", "tool_signatures",
                   "dummy_signature_from", "forward_thinking", "query", "key_optional", "note"})

# Message fields kiko itself adds from carried provider extras; providers that would reject them deny them.
REASONING_FIELDS = ("reasoning_content", "reasoning", "reasoning_details")
_LOCAL_NOTE = "local server: any non-empty key works; kiko sends a placeholder when none is configured"

QUIRKS: dict[str, dict[str, Any]] = {
    "custom": {},
    "nvidia": {},  # per-model thinking switch (chat_template_kwargs / "/no_think") stays a model flag
    "dashscope": {},
    "openrouter": {},  # OpenAI format; reasoning_details round-trips as for the other providers
    # OpenAI: newer models reject max_tokens; unknown message fields are not accepted
    "openai": {"rename": {"max_tokens": "max_completion_tokens"}, "drop_message_fields": list(REASONING_FIELDS)},
    # Groq: 400 on logprobs, logit_bias, top_logprobs, messages[].name; temperature 0 becomes 1e-8
    "groq": {"drop": ["logprobs", "logit_bias", "top_logprobs"],
             "drop_message_fields": ["name", *REASONING_FIELDS], "min_temperature": 1e-8},
    # Mistral (litellm port): 422 on stream_options and extra fields; no "required" / named tool_choice; its
    # grammar validation fails on $id / $schema in tool schemas
    "mistral": {"stream_usage": False, "tool_choice_map": {"required": "any", "object": "any"},
                "schema_strip": ["$id", "$schema"], "drop_message_fields": list(REASONING_FIELDS)},
    # Gemini OpenAI compat (beta): Gemini knobs only inside a literal extra_body.google; thought signatures in
    # tool_calls[].extra_content.google.thought_signature (first call of a parallel group); Gemini 3+ answers 400
    # without one, Google documents a dummy for history it did not produce
    "gemini": {"extra_body": "nest", "tool_signatures": "google", "dummy_signature_from": 3,
               "drop_message_fields": list(REASONING_FIELDS)},
    # DeepSeek: thinking {type: enabled} as a body field; reasoning_content must be sent back when tools are used
    "deepseek": {"forward_thinking": True},
    # xAI: [memory] grok-4 reasoning models reject penalties, stop and reasoning_effort
    "xai": {"model_rules": [("grok-4*", {"drop": ["presence_penalty", "frequency_penalty", "stop",
                                                   "reasoning_effort"]})]},
    # Azure OpenAI: the v1 API needs no api-version; legacy deployment URLs do [memory: 2024-10-21 is GA]
    "azure": {"rename": {"max_tokens": "max_completion_tokens"}, "drop_message_fields": list(REASONING_FIELDS),
              "query": {"api-version": "2024-10-21"}},
    # Ollama: tool_choice, logit_bias, user and n are not supported
    "ollama": {"drop": ["tool_choice", "logit_bias", "user", "n"], "key_optional": True, "note": _LOCAL_NOTE},
    # vLLM: older versions default tool_choice to "none"; tools need server flags
    "vllm": {"defaults_with_tools": {"tool_choice": "auto"}, "key_optional": True,
             "note": "start vLLM with --enable-auto-tool-choice --tool-call-parser <parser> or tool calls fail; "
                     + _LOCAL_NOTE},
    "llamacpp": {"key_optional": True,
                 "note": "start llama-server with --jinja (tool calling needs the chat template); " + _LOCAL_NOTE},
    "lmstudio": {"key_optional": True, "note": _LOCAL_NOTE},
}


def _legacy(flags: Mapping[str, Any]) -> dict[str, Any]:
    """The old provider ``flags`` (still accepted in hand-written tables) as rules."""
    out: dict[str, Any] = {}
    field = flags.get("max_tokens_field")
    if field and field != "max_tokens":
        out["rename"] = {"max_tokens": str(field)}
    if flags.get("stream_usage") is False:
        out["stream_usage"] = False
    if flags.get("mistral"):
        out.update({k: v for k, v in QUIRKS["mistral"].items() if k in ("tool_choice_map", "schema_strip")})
    return out


def _merge(base: dict[str, Any], extra: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in extra.items():
        if k in ("drop", "drop_message_fields", "schema_strip") and k in out:
            out[k] = [*out[k], *[x for x in v if x not in out[k]]]
        elif k in ("rename", "tool_choice_map", "defaults_with_tools", "query") and k in out:
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def rules_for(entry: Mapping[str, Any], model: str = "") -> dict[str, Any]:
    """The effective rules for a provider entry and an upstream model id (quirk set + legacy flags + model rules)."""
    rules = dict(QUIRKS.get(str(entry.get("quirks") or "custom"), {}))
    rules = _merge(rules, _legacy(entry.get("flags") or {}))
    for pattern, extra in rules.pop("model_rules", None) or ():
        if fnmatch.fnmatchcase((model or "").lower(), pattern.lower()):
            rules = _merge(rules, extra)
    return rules


def note(name: str) -> str:
    """The note of a quirk set ("" when none)."""
    return str(QUIRKS.get(name, {}).get("note") or "")


def endpoint_url(base_url: str, rules: Mapping[str, Any]) -> str:
    """Chat completions URL for a base, with the rule's query unless the base is a v1 API."""
    url = base_url.rstrip("/") + "/chat/completions"
    query = rules.get("query")
    if query and not urlsplit(base_url).path.rstrip("/").endswith("/v1"):
        url += "?" + urlencode(query)
    return url


def _strip(schema: Any, keys: frozenset[str], depth: int = 32) -> Any:
    if depth <= 0:
        return schema
    if isinstance(schema, dict):
        return {k: _strip(v, keys, depth - 1) for k, v in schema.items() if k not in keys}
    if isinstance(schema, list):
        return [_strip(v, keys, depth - 1) for v in schema]
    return schema


def apply(payload: dict[str, Any], rules: Mapping[str, Any]) -> dict[str, Any]:
    """Apply the rules to a finished chat-completions body (in place; also returned)."""
    for old, new in (rules.get("rename") or {}).items():
        if old in payload:
            payload.setdefault(new, payload[old])
            del payload[old]
    tc = payload.get("tool_choice")
    cmap = rules.get("tool_choice_map") or {}
    if tc is not None and cmap:
        key = "object" if isinstance(tc, dict) else tc
        if key in cmap:
            payload["tool_choice"] = cmap[key]
    if payload.get("tools"):
        for k, v in (rules.get("defaults_with_tools") or {}).items():
            payload.setdefault(k, v)
    if rules.get("schema_strip") and payload.get("tools"):
        keys = frozenset(rules["schema_strip"])
        for t in payload["tools"]:
            fn = t.get("function") if isinstance(t, dict) else None
            if isinstance(fn, dict) and isinstance(fn.get("parameters"), dict):
                fn["parameters"] = _strip(fn["parameters"], keys)
    if rules.get("stream_usage") is False:
        payload.pop("stream_options", None)
    low = rules.get("min_temperature")
    temp = payload.get("temperature")
    if low is not None and isinstance(temp, (int, float)) and not isinstance(temp, bool) and temp < low:
        payload["temperature"] = low
    for k in rules.get("drop") or ():
        payload.pop(k, None)
    fields = rules.get("drop_message_fields") or ()
    if fields:
        for m in payload.get("messages") or ():
            if isinstance(m, dict):
                for k in fields:
                    m.pop(k, None)
    return payload
