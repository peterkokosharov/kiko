# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Upstream = OpenAI chat completions only (docs/design/2026-11-28-openai-only-upstream.md).

Pass-through of client extras minus a per-provider deny-list, the quirks table, lossless round trips of provider
extras (Gemini thought signatures, DeepSeek reasoning_content, OpenRouter reasoning_details) through the
Anthropic pivot, the removal of the native Gemini adapter and the schema v12 data migration. Offline only."""
import base64
import importlib
import json
import sqlite3

import pytest

from kiko_lite import chat_front, exchange, gemini_front
from kiko_lite import db as kdb
from kiko_lite import providers as ptable
from kiko_lite.providers import openai_compat as oc
from kiko_lite.providers import quirks as qk
from kiko_lite.resolver import MappingError, map_row

from .test_kiko_lite_app import MASTER, UPSTREAM_KEY, chunk, env, oai, req  # noqa: F401  (env is a fixture)

# A real-looking (recorded shape) Gemini OpenAI-compat answer: two parallel calls, the signature only on the first.
GEMINI_SIG = base64.b64encode(b"\x12\x34gemini-thought-signature/+=").decode()
GEMINI_PARALLEL = {
    "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
        "role": "assistant", "content": None,
        "tool_calls": [
            {"id": "function-call-1", "type": "function",
             "function": {"name": "get_weather", "arguments": "{\"city\":\"Sofia\"}"},
             "extra_content": {"google": {"thought_signature": GEMINI_SIG}}},
            {"id": "function-call-2", "type": "function",
             "function": {"name": "get_weather", "arguments": "{\"city\":\"Varna\"}"}}]}}],
    "usage": {"prompt_tokens": 20, "completion_tokens": 9, "total_tokens": 29}}

DEEPSEEK_TOOL = {
    "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
        "role": "assistant", "content": "", "reasoning_content": "I should look the date up.",
        "tool_calls": [{"id": "call_00_abc", "type": "function",
                        "function": {"name": "get_date", "arguments": "{}"}}]}}],
    "usage": {"prompt_tokens": 30, "completion_tokens": 12}}

OPENROUTER_DETAILS = [{"type": "reasoning.encrypted", "data": "gAAAAB-opaque", "id": "rs_1", "format": "openai"}]


def _q(name):
    return qk.rules_for({"quirks": name}, "m")


def _messages_body(*assistant_blocks, tool_ids=()):
    msgs = [{"role": "user", "content": "go"}, {"role": "assistant", "content": list(assistant_blocks)}]
    if tool_ids:
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": t, "content": "ok"}
                                                 for t in tool_ids]})
    return {"model": "x", "max_tokens": 50, "messages": msgs}


# ---- removal of the native Gemini adapter ------------------------------------------------------------------

def test_native_gemini_module_is_gone():
    with pytest.raises(ImportError):
        importlib.import_module("kiko_lite.providers.gemini")


def test_every_provider_is_openai_kind_and_gemini_uses_the_compat_endpoint():
    assert {e["kind"] for e in ptable.PROVIDERS.values()} == {"openai"}
    g = ptable.PROVIDERS["gemini"]
    assert g["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert g["auth"] == "bearer" and g["quirks"] == "gemini"
    assert oc.endpoint(g["base_url"]) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert oc.headers("GK", g["auth"])["authorization"] == "Bearer GK"


def test_legacy_gemini_kind_entry_is_normalised():
    old = {"base_url": "https://generativelanguage.googleapis.com", "kind": "gemini", "key_names": ["K"],
           "auth": "header:x-goog-api-key", "flags": {}}
    new = ptable.normalize_entry(old)
    assert new["kind"] == "openai" and new["auth"] == "bearer" and new["quirks"] == "gemini"
    assert new["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert old["kind"] == "gemini"  # a copy, the caller's table is untouched
    assert ptable.normalize_entry({"base_url": "http://127.0.0.1:9/x/v1beta/openai", "kind": "gemini"})[
        "base_url"] == "http://127.0.0.1:9/x/v1beta/openai"
    plain = {"base_url": "https://a.test/v1", "kind": "openai"}
    assert ptable.normalize_entry(plain) is plain


def test_new_providers_and_base_rules():
    assert ptable.PROVIDERS["openrouter"]["base_url"] == "https://openrouter.ai/api/v1"  # v13: available again
    for name in ("deepseek", "xai", "azure", "ollama", "vllm", "llamacpp", "lmstudio"):
        assert name in ptable.PROVIDERS and ptable.PROVIDERS[name]["quirks"] == name
    assert {"azure", "ollama", "vllm", "llamacpp", "lmstudio", "openai"} <= ptable.BASE_OVERRIDABLE
    assert "deepseek" in ptable.fixed_base_names() and "ollama" not in ptable.fixed_base_names()
    assert map_row({"provider": "deepseek/deepseek-v4-pro", "api_key_env": "K"}).entry["base_url"] == \
        "https://api.deepseek.com"
    local = map_row({"provider": "ollama/qwen3:32b", "api_key_env": "K"})
    assert local.provider == "ollama" and local.entry["base_url"] == "http://localhost:11434/v1"
    own = map_row({"provider": "vllm/q", "api_base": "http://127.0.0.1:8001/v1", "api_key_env": "K"})
    assert own.provider == "vllm" and own.entry["base_url"] == "http://127.0.0.1:8001/v1"
    with pytest.raises(MappingError):
        map_row({"provider": "azure/my-deployment", "api_key_env": "K"})  # azure has no default base
    az = map_row({"provider": "azure/dep", "api_base": "https://res.openai.azure.com/openai/v1", "api_key_env": "K"})
    assert az.entry["auth"] == "header:api-key" and az.entry["quirks"] == "azure"
    gem = map_row({"provider": "custom/gemini-3.8-flash", "api_base": "https://generativelanguage.googleapis.com/v1beta/openai",
                   "api_key_env": "K"}, {"custom"})
    assert gem.provider == "gemini" and gem.entry["quirks"] == "gemini"


# ---- pass-through instead of whitelist ---------------------------------------------------------------------

def test_openai_extras_pass_through_and_structure_is_protected():
    body = {"model": "x", "max_tokens": 10, "messages": [{"role": "user", "content": "hi"}],
            "metadata": {"user_id": "u"}, "top_k": 3, "context_management": {"x": 1},  # Anthropic-only: not sent
            "kiko_openai": {"reasoning_effort": "high", "seed": 7, "response_format": {"type": "json_object"},
                            "chat_template_kwargs": {"enable_thinking": True}, "provider": {"order": ["a"]},
                            "model": "evil", "messages": [], "stream": True, "tools": [], "tool_choice": "none",
                            "api_base": "https://evil.test", "api_key": "sk-x", "extra_headers": {"a": "b"},
                            "base_url": "https://evil.test", "custom_llm_provider": "x"}}
    out = oc.to_openai(body, "up")
    assert out["model"] == "up" and out["messages"] == [{"role": "user", "content": "hi"}]
    assert out["reasoning_effort"] == "high" and out["seed"] == 7
    assert out["response_format"] == {"type": "json_object"} and out["provider"] == {"order": ["a"]}
    assert out["chat_template_kwargs"] == {"enable_thinking": True}
    for k in ("metadata", "top_k", "context_management", "stream", "tools", "tool_choice", "api_base", "api_key",
              "extra_headers", "base_url", "custom_llm_provider", "kiko_openai"):
        assert k not in out, k


def test_extra_body_flat_for_most_and_nested_for_gemini():
    extras = {"extra_body": {"google": {"thinking_config": {"thinking_level": "low"}}, "top_k": 4},
              "google": {"cached_content": "cachedContents/abc"}}
    body = {**_messages_body({"type": "text", "text": "a"}), "kiko_openai": extras}
    flat = oc.to_openai(body, "m")
    assert "extra_body" not in flat and flat["top_k"] == 4 and flat["google"]["thinking_config"]
    gem = oc.to_openai(body, "gemini-3.8-flash", quirks=_q("gemini"))
    assert "google" not in gem
    assert gem["extra_body"]["google"] == {"thinking_config": {"thinking_level": "low"},
                                           "cached_content": "cachedContents/abc"}
    assert gem["extra_body"]["top_k"] == 4


def test_chat_front_copies_untranslated_fields_into_the_pivot():
    a, _ = chat_front.convert_request({
        "model": "m", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 9,
        "temperature": 0.2, "reasoning_effort": "low", "parallel_tool_calls": False, "thinking": {"type": "enabled"},
        "extra_body": {"google": {"x": 1}}, "stream_options": {"include_usage": True}, "n": 1, "user": "u1"})
    assert a["kiko_openai"] == {"reasoning_effort": "low", "parallel_tool_calls": False,
                                "thinking": {"type": "enabled"}, "extra_body": {"google": {"x": 1}}, "user": "u1"}
    assert a["max_tokens"] == 9 and a["temperature"] == 0.2
    b, _ = chat_front.convert_request({"model": "m", "messages": [{"role": "user", "content": "hi"}]})
    assert "kiko_openai" not in b


def test_kiko_openai_must_be_an_object():
    out = oc.to_openai({**_messages_body({"type": "text", "text": "a"}), "kiko_openai": "seed=1"}, "m")
    assert "seed" not in out


# ---- deny-lists and quirks (one test per rule) -------------------------------------------------------------

def test_groq_drops_rejected_fields_and_message_names():
    body = {**_messages_body({"type": "text", "text": "a"}),
            "kiko_openai": {"logprobs": True, "top_logprobs": 2, "logit_bias": {"1": 2}, "seed": 1}}
    out = oc.to_openai(body, "m", quirks=_q("groq"))
    assert not {"logprobs", "top_logprobs", "logit_bias"} & set(out) and out["seed"] == 1
    payload = qk.apply({"model": "m", "messages": [{"role": "user", "content": "a", "name": "bob"}]}, _q("groq"))
    assert "name" not in payload["messages"][0]


def test_groq_temperature_zero_is_raised():
    assert oc.to_openai({**_messages_body({"type": "text", "text": "a"}), "temperature": 0}, "m",
                        quirks=_q("groq"))["temperature"] == 1e-8
    assert oc.to_openai({**_messages_body({"type": "text", "text": "a"}), "temperature": 0.5}, "m",
                        quirks=_q("groq"))["temperature"] == 0.5


def test_mistral_no_stream_options_any_and_schema_strip():
    body = {**_messages_body({"type": "text", "text": "a"}), "stream": True, "tool_choice": {"type": "any"},
            "tools": [{"name": "f", "input_schema": {"$schema": "x", "type": "object", "properties": {
                "a": {"$id": "#a", "type": "string"}}}}],
            "kiko_openai": {"stream_options": {"include_usage": True}}}
    out = oc.to_openai(body, "m", quirks=_q("mistral"))
    assert "stream_options" not in out and out["tool_choice"] == "any"
    assert out["tools"][0]["function"]["parameters"] == {"type": "object", "properties": {"a": {"type": "string"}}}


def test_openai_and_azure_rename_max_tokens():
    for name in ("openai", "azure"):
        out = oc.to_openai(_messages_body({"type": "text", "text": "a"}), "m", quirks=_q(name))
        assert out["max_completion_tokens"] == 50 and "max_tokens" not in out


def test_ollama_drops_tool_choice():
    body = {**_messages_body({"type": "text", "text": "a"}), "tool_choice": {"type": "any"},
            "tools": [{"name": "f", "input_schema": {"type": "object"}}]}
    out = oc.to_openai(body, "m", quirks=_q("ollama"))
    assert "tool_choice" not in out and out["tools"]


def test_vllm_gets_explicit_auto_tool_choice_and_a_note():
    tools = [{"name": "f", "input_schema": {"type": "object"}}]
    out = oc.to_openai({**_messages_body({"type": "text", "text": "a"}), "tools": tools}, "m", quirks=_q("vllm"))
    assert out["tool_choice"] == "auto"
    assert "tool_choice" not in oc.to_openai(_messages_body({"type": "text", "text": "a"}), "m", quirks=_q("vllm"))
    assert "--enable-auto-tool-choice" in qk.note("vllm") and "--jinja" in qk.note("llamacpp")
    assert qk.note("groq") == ""


def test_xai_model_rule_only_for_matching_models():
    body = {**_messages_body({"type": "text", "text": "a"}), "stop_sequences": ["X"],
            "kiko_openai": {"presence_penalty": 0.5, "reasoning_effort": "high"}}
    r4 = oc.to_openai(body, "grok-4-fast", quirks=qk.rules_for({"quirks": "xai"}, "grok-4-fast"))
    assert not {"presence_penalty", "stop", "reasoning_effort"} & set(r4)
    r3 = oc.to_openai(body, "grok-3-mini", quirks=qk.rules_for({"quirks": "xai"}, "grok-3-mini"))
    assert r3["presence_penalty"] == 0.5 and r3["stop"] == ["X"]


def test_azure_api_version_only_for_legacy_deployment_urls():
    rules = _q("azure")
    assert qk.endpoint_url("https://r.openai.azure.com/openai/v1", rules) == \
        "https://r.openai.azure.com/openai/v1/chat/completions"
    legacy = qk.endpoint_url("https://r.openai.azure.com/openai/deployments/d1", rules)
    assert legacy.startswith("https://r.openai.azure.com/openai/deployments/d1/chat/completions?api-version=")
    assert qk.endpoint_url("https://a.test/v1", _q("groq")) == "https://a.test/v1/chat/completions"


def test_deepseek_forwards_anthropic_thinking_others_do_not():
    body = {**_messages_body({"type": "text", "text": "a"}), "thinking": {"type": "enabled", "budget_tokens": 2000}}
    assert oc.to_openai(body, "m", quirks=_q("deepseek"))["thinking"] == {"type": "enabled"}
    assert "thinking" not in oc.to_openai(body, "m", quirks=_q("groq"))
    assert "thinking" not in oc.to_openai(body, "m")


def test_key_optional_for_local_servers_only():
    assert _q("ollama").get("key_optional") is True and _q("lmstudio").get("key_optional") is True
    assert not _q("openai").get("key_optional")


def test_legacy_flags_still_work():
    out = oc.to_openai({**_messages_body({"type": "text", "text": "a"}), "stream": True}, "m",
                       max_tokens_field="max_completion_tokens", stream_usage=False)
    assert out["max_completion_tokens"] == 50 and "stream_options" not in out
    rules = qk.rules_for({"flags": {"mistral": True, "stream_usage": False}}, "m")
    assert rules["tool_choice_map"]["required"] == "any" and rules["stream_usage"] is False


def test_every_quirk_set_has_only_known_rules():
    for name, rules in qk.QUIRKS.items():
        assert set(rules) <= qk.RULES, name
    for name, entry in ptable.PROVIDERS.items():
        assert entry["quirks"] in qk.QUIRKS, name


# ---- Gemini thought signatures (recorded shape) ------------------------------------------------------------

def test_gemini_signature_round_trip_parallel_calls():
    msg = oc.from_openai(GEMINI_PARALLEL, "flash")
    calls = [b for b in msg["content"] if b["type"] == "tool_use"]
    assert len(calls) == 2 and msg["stop_reason"] == "tool_use"
    assert oc.tool_signature(calls[0]["id"]) == GEMINI_SIG and oc.tool_signature(calls[1]["id"]) is None
    assert oc.upstream_id(calls[0]["id"]) == "function-call-1" and oc.upstream_id(calls[1]["id"]) == "function-call-2"
    body = _messages_body(*msg["content"], tool_ids=[c["id"] for c in calls])
    out = oc.to_openai(body, "gemini-3.8-flash", quirks=_q("gemini"))
    sent = out["messages"][1]["tool_calls"]
    assert sent[0]["id"] == "function-call-1"
    assert sent[0]["extra_content"] == {"google": {"thought_signature": GEMINI_SIG}}  # unchanged, first call only
    assert "extra_content" not in sent[1]
    assert [m["tool_call_id"] for m in out["messages"][2:4]] == ["function-call-1", "function-call-2"]
    # another provider (failover) never sees Gemini's extra_content
    other = oc.to_openai(body, "m", quirks=_q("groq"))
    assert all("extra_content" not in c for c in other["messages"][1]["tool_calls"])


def test_realistic_large_signature_round_trip():
    sig = base64.b64encode(bytes(range(256)) * 8).decode()  # ~2.7 KB with + / =
    resp = {"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"},
         "extra_content": {"google": {"thought_signature": sig}}}]}}]}
    tid = oc.from_openai(resp, "gemini-3.8-flash")["content"][0]["id"]
    assert len(tid) > 2000 and all(c.isalnum() or c in "_-" for c in tid)
    out = oc.to_openai(_messages_body({"type": "tool_use", "id": tid, "name": "f", "input": {}}), "gemini-3.8-flash",
                       quirks=_q("gemini"))
    assert out["messages"][1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == sig


def test_gemini_signature_in_stream():
    t = oc.StreamTranslator("flash")
    ev = t.feed(chunk({"role": "assistant", "tool_calls": [
        {"index": 0, "id": "function-call-1", "type": "function",
         "function": {"name": "f", "arguments": "{}"}, "extra_content": {"google": {"thought_signature": GEMINI_SIG}}}]}))
    ev += t.feed(chunk({}, finish="tool_calls")) + t.finish()
    start = [d for n, d in ev if n == "content_block_start"][0]["content_block"]
    assert oc.tool_signature(start["id"]) == GEMINI_SIG and oc.upstream_id(start["id"]) == "function-call-1"


def test_gemini3_history_without_signature_gets_the_documented_dummy():
    body = _messages_body({"type": "tool_use", "id": "toolu_a1", "name": "f", "input": {}},
                          {"type": "tool_use", "id": "toolu_a2", "name": "f", "input": {}}, tool_ids=["toolu_a1", "toolu_a2"])
    calls = oc.to_openai(body, "gemini-3.8-flash", quirks=_q("gemini"))["messages"][1]["tool_calls"]
    assert calls[0]["extra_content"]["google"]["thought_signature"] == oc.DUMMY_SIGNATURE
    assert "extra_content" not in calls[1]
    old = oc.to_openai(body, "gemini-2.5-flash", quirks=_q("gemini"))["messages"][1]["tool_calls"]
    assert all("extra_content" not in c for c in old)


def test_gemini_front_keeps_signature_in_streamed_function_call():
    s = gemini_front.GeminiStream("flash")
    tid = oc.anthropic_id("fc1", GEMINI_SIG)
    s.event("content_block_start", {"index": 0, "content_block": {"type": "tool_use", "id": tid, "name": "f", "input": {}}})
    s.event("content_block_delta", {"index": 0, "delta": {"type": "input_json_delta", "partial_json": "{}"}})
    frame = s.event("content_block_stop", {"index": 0})[0]
    part = json.loads(frame[6:])["candidates"][0]["content"]["parts"][0]
    assert part["thoughtSignature"] == GEMINI_SIG and part["functionCall"]["name"] == "f"


def test_gemini_front_request_signature_reaches_the_upstream_unchanged():
    body, _ = gemini_front.convert_request({"contents": [
        {"role": "user", "parts": [{"text": "go"}]},
        {"role": "model", "parts": [{"functionCall": {"name": "f", "args": {}}, "thoughtSignature": GEMINI_SIG}]},
        {"role": "user", "parts": [{"functionResponse": {"name": "f", "response": {"ok": 1}}}]}]}, "flash", False)
    out = oc.to_openai(body, "gemini-3.8-flash", quirks=_q("gemini"))
    call = out["messages"][1]["tool_calls"][0]
    assert call["extra_content"]["google"]["thought_signature"] == GEMINI_SIG
    assert out["messages"][2]["tool_call_id"] == call["id"]


# ---- DeepSeek reasoning_content and OpenRouter reasoning_details -------------------------------------------

def test_deepseek_reasoning_content_round_trip_with_tools():
    msg = oc.from_openai(DEEPSEEK_TOOL, "ds")
    think = [b for b in msg["content"] if b["type"] == "thinking"][0]
    assert think == {"type": "thinking", "thinking": "I should look the date up.", "signature": "kiko.reasoning_content"}
    tool = [b for b in msg["content"] if b["type"] == "tool_use"][0]
    out = oc.to_openai(_messages_body(*msg["content"], tool_ids=[tool["id"]]), "deepseek-v4-pro",
                       quirks=_q("deepseek"))
    a = out["messages"][1]
    assert a["reasoning_content"] == "I should look the date up." and a["tool_calls"][0]["id"] == "call_00_abc"
    # denied where the provider would reject it, and a real Anthropic signature is never turned into a field
    assert "reasoning_content" not in oc.to_openai(_messages_body(*msg["content"], tool_ids=[tool["id"]]), "m",
                                                   quirks=_q("mistral"))["messages"][1]
    foreign = _messages_body({"type": "thinking", "thinking": "t", "signature": "EqQBCkYIARgC"},
                             {"type": "text", "text": "x"})
    assert "reasoning_content" not in oc.to_openai(foreign, "m", quirks=_q("deepseek"))["messages"][1]


def test_deepseek_reasoning_content_in_stream_gets_the_marker():
    t = oc.StreamTranslator("ds")
    ev = t.feed(chunk({"role": "assistant", "reasoning_content": "hm"}))
    ev += t.feed(chunk({"content": "ok"})) + t.feed(chunk({}, finish="stop")) + t.finish()
    sig = [d["delta"] for n, d in ev if n == "content_block_delta" and d["delta"]["type"] == "signature_delta"]
    assert sig == [{"type": "signature_delta", "signature": "kiko.reasoning_content"}]
    t2 = oc.StreamTranslator("or")
    ev2 = t2.feed(chunk({"reasoning": "r"})) + t2.feed(chunk({}, finish="stop")) + t2.finish()
    assert any(n == "content_block_delta" and d["delta"].get("signature") == "kiko.reasoning" for n, d in ev2)


def test_openrouter_reasoning_details_round_trip():
    resp = {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "done",
                                                              "reasoning": "short", "reasoning_details": OPENROUTER_DETAILS}}]}
    msg = oc.from_openai(resp, "or")
    red = [b for b in msg["content"] if b["type"] == "redacted_thinking"][0]
    assert red["data"].startswith("kiko1.") and oc.decode_extras(red["data"]) == {"reasoning_details": OPENROUTER_DETAILS}
    out = oc.to_openai(_messages_body(*msg["content"]), "m", quirks=_q("custom"))
    a = out["messages"][1]
    assert a["reasoning_details"] == OPENROUTER_DETAILS and a["reasoning"] == "short" and a["content"] == "done"
    assert "reasoning_details" not in oc.to_openai(_messages_body(*msg["content"]), "m", quirks=_q("groq"))["messages"][1]
    # stream: the details are collected and arrive as one redacted block before message_delta
    t = oc.StreamTranslator("or")
    ev = t.feed(chunk({"reasoning_details": OPENROUTER_DETAILS[:1]})) + t.feed(chunk({"content": "x"}))
    ev += t.feed(chunk({}, finish="stop")) + t.finish()
    blocks = [d["content_block"] for n, d in ev if n == "content_block_start"]
    assert oc.decode_extras(blocks[-1]["data"]) == {"reasoning_details": OPENROUTER_DETAILS}
    assert [n for n, _ in ev][-2:] == ["message_delta", "message_stop"]


def test_decode_extras_is_defensive():
    assert oc.decode_extras("kiko1.!!!") is None and oc.decode_extras("other") is None
    assert oc.decode_extras(oc.encode_extras({"reasoning_details": []})) == {"reasoning_details": []}


# ---- chat front speaks the OpenAI fields directly ----------------------------------------------------------

def test_chat_front_response_exposes_extras():
    msg = oc.from_openai(GEMINI_PARALLEL, "flash")
    out = chat_front.convert_response(msg, "flash")["choices"][0]["message"]
    assert out["tool_calls"][0]["id"] == "function-call-1"
    assert out["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": GEMINI_SIG}}
    assert "extra_content" not in out["tool_calls"][1]
    ds = chat_front.convert_response(oc.from_openai(DEEPSEEK_TOOL, "ds"), "ds")["choices"][0]["message"]
    assert ds["reasoning_content"] == "I should look the date up."
    resp = {"choices": [{"finish_reason": "stop", "message": {"content": "x", "reasoning_details": OPENROUTER_DETAILS}}]}
    assert chat_front.convert_response(oc.from_openai(resp, "o"), "o")["choices"][0]["message"][
        "reasoning_details"] == OPENROUTER_DETAILS


def test_chat_front_request_turns_extras_into_carriers_and_back():
    client_history = {"model": "m", "messages": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "reasoning_content": "think first",
         "reasoning_details": OPENROUTER_DETAILS,
         "tool_calls": [{"id": "function-call-1", "type": "function", "function": {"name": "f", "arguments": "{}"},
                         "extra_content": {"google": {"thought_signature": GEMINI_SIG}}}]},
        {"role": "tool", "tool_call_id": "function-call-1", "content": "ok"}]}
    pivot, _ = chat_front.convert_request(client_history)
    gem = oc.to_openai(pivot, "gemini-3.8-flash", quirks=_q("gemini"))
    assert gem["messages"][1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == GEMINI_SIG
    assert gem["messages"][2]["tool_call_id"] == "function-call-1"
    ds = oc.to_openai(pivot, "deepseek-v4-pro", quirks=_q("deepseek"))["messages"][1]
    assert ds["reasoning_content"] == "think first" and ds["reasoning_details"] == OPENROUTER_DETAILS


def test_chat_stream_emits_reasoning_signature_and_details():
    s = chat_front.ChatStream("m")
    frames = []
    for name, ev in [("message_start", {"message": {}}),
                     ("content_block_start", {"index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}}),
                     ("content_block_delta", {"index": 0, "delta": {"type": "thinking_delta", "thinking": "hm"}}),
                     ("content_block_stop", {"index": 0}),
                     ("content_block_start", {"index": 1, "content_block": {"type": "tool_use", "id": oc.anthropic_id("fc1", GEMINI_SIG), "name": "f", "input": {}}}),
                     ("content_block_stop", {"index": 1}),
                     ("content_block_start", {"index": 2, "content_block": {"type": "redacted_thinking", "data": oc.encode_extras({"reasoning_details": OPENROUTER_DETAILS})}}),
                     ("content_block_stop", {"index": 2})]:
        frames += s.event(name, ev)
    deltas = [json.loads(f[6:])["choices"][0]["delta"] for f in frames]
    assert {"reasoning_content": "hm"} in deltas
    call = [d for d in deltas if "tool_calls" in d][0]["tool_calls"][0]
    assert call["id"] == "fc1" and call["extra_content"] == {"google": {"thought_signature": GEMINI_SIG}}
    assert {"reasoning_details": OPENROUTER_DETAILS} in deltas


# ---- end to end through the gateway (fake upstream) --------------------------------------------------------

def test_gateway_gemini_compat_round_trip(env):
    env.fake.add("openai", json=GEMINI_PARALLEL)
    r = env.post("/v1/messages", req(model="fakeg/gemini-3.8-flash", tools=[{"name": "get_weather", "input_schema": {"type": "object"}}]))
    assert r.status == 200
    msg = r.json()
    up = env.fake.requests[-1]
    assert up["path"] == "/v1/chat/completions" and up["headers"]["authorization"] == "Bearer " + UPSTREAM_KEY
    ids = [b["id"] for b in msg["content"] if b["type"] == "tool_use"]
    env.fake.add("openai", **oai("sunny"))
    body = req(model="fakeg/gemini-3.8-flash", messages=[
        {"role": "user", "content": "weather?"}, {"role": "assistant", "content": msg["content"]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": "20C"} for i in ids]}])
    assert env.post("/v1/messages", body).status == 200
    sent = env.fake.requests[-1]["body"]["messages"][1]["tool_calls"]
    assert sent[0]["extra_content"] == {"google": {"thought_signature": GEMINI_SIG}} and "extra_content" not in sent[1]


def test_gateway_chat_front_passes_extras_through(env):
    env.fake.add("openai", **oai("ok"))
    r = env.post("/v1/chat/completions", {"model": "fake/model-x", "messages": [{"role": "user", "content": "hi"}],
                                          "reasoning_effort": "low", "seed": 3, "api_base": "https://evil.test",
                                          "api_key": "sk-evil", "extra_headers": {"x": "y"}, "base_url": "https://e.test"},
                 headers={"authorization": "Bearer " + MASTER})
    assert r.status == 200
    sent = env.fake.requests[-1]["body"]
    assert sent["reasoning_effort"] == "low" and sent["seed"] == 3
    assert not {"api_base", "api_key", "extra_headers", "base_url"} & set(sent)
    assert env.fake.requests[-1]["headers"].get("x") is None


# ---- schema v12: native Gemini rows migrate to the compat endpoint -----------------------------------------

def _v11_db(path):
    d = kdb.Database(path)
    d.upsert_model("gem", "gemini/gemini-3.8-flash", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com")
    d.upsert_model("own", "acme/gemini-3.8-flash", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/")
    d.upsert_model("ok", "acme/x", "K", "https://a.example.org/v1")
    con = sqlite3.connect(path)
    con.execute("UPDATE providers SET api_base='https://generativelanguage.googleapis.com' WHERE name='gemini'")
    con.execute("INSERT INTO providers(name, api_base, api_key_env, sort) VALUES"
                "('acme','https://generativelanguage.googleapis.com','GEMINI_API_KEY',99)")
    con.execute("PRAGMA user_version=11")
    con.commit()
    con.close()


def test_migration_v12_moves_native_gemini_bases(tmp_path):
    p = tmp_path / "kiko.db"
    _v11_db(p)
    d = kdb.Database(p)
    assert d.schema_version() == kdb.SCHEMA_VERSION == 13
    new = "https://generativelanguage.googleapis.com/v1beta/openai"
    assert d.get_provider("gemini")["api_base"] == new and d.get_provider("acme")["api_base"] == new
    rows = {m["alias"]: m for m in d.models()}
    assert rows["own"]["api_base"] == new  # a custom row: kiko-lite sends it to /chat/completions
    assert rows["gem"]["api_base"] == "https://generativelanguage.googleapis.com"  # gemini/: untouched (LiteLLM)
    assert rows["ok"]["api_base"] == "https://a.example.org/v1"
    record = json.loads(d.settings()["migration.v12.gemini"])
    assert {"table": "models", "key": "own", "old": "https://generativelanguage.googleapis.com/", "new": new} in record
    assert {"table": "providers", "key": "gemini", "old": "https://generativelanguage.googleapis.com", "new": new} in record
    kdb.Database(p)  # opening again changes nothing
    assert json.loads(kdb.Database(p).settings()["migration.v12.gemini"]) == record


def test_fresh_db_seeds_the_compat_gemini_base(tmp_path):
    d = kdb.Database(tmp_path / "k.db")
    assert d.get_provider("gemini")["api_base"] == "https://generativelanguage.googleapis.com/v1beta/openai"


# ---- exchange stays consistent -----------------------------------------------------------------------------

def test_litellm_export_and_import_of_gemini_stay_valid():
    p = exchange.litellm_params({"provider": "gemini/gemini-3.8-flash", "api_base": None, "api_key_env": "GEMINI_API_KEY"})
    assert p["model"] == "gemini/gemini-3.8-flash" and "api_base" not in p
    assert exchange._from_litellm_model("gemini/g", "https://generativelanguage.googleapis.com") == ("gemini/g", None, None)
    assert exchange._from_litellm_model("openai/g", "https://generativelanguage.googleapis.com/v1beta/openai/")[0] == "gemini/g"
    assert exchange._from_litellm_model("deepseek/deepseek-v4-pro", None) == ("deepseek/deepseek-v4-pro", None, None)
    assert exchange._from_litellm_model("ollama_chat/qwen3", "http://localhost:11434") == \
        ("ollama/qwen3", "http://localhost:11434", None)
    # a local custom endpoint is not taken for a local server provider just because the host matches
    assert exchange._from_litellm_model("openai/m", "http://localhost:9999/v1")[0] == "openai/m"
    for name in ("deepseek", "xai", "azure", "ollama", "vllm", "llamacpp", "lmstudio"):
        assert name in exchange.LITELLM_PREFIX



def test_direct_reference_to_baseless_or_local_provider_is_refused():
    from kiko_lite import app as lite
    table = dict(ptable.PROVIDERS)
    gw = lite.build_app(lite.SimpleResolver(env={}, providers=table), "mk", providers=table,
                        secret=lambda n: "sk").gateway
    for model in ("azure/my-deployment", "ollama/qwen3", "vllm/q"):
        with pytest.raises(lite.HTTPError) as ei:
            gw._plan({"model": model, "max_tokens": 5, "messages": [{"role": "user", "content": "hi"}]})
        assert ei.value.status == 404, model


def test_late_signature_in_stream_is_logged_not_carried(caplog):
    t = oc.StreamTranslator("flash")
    ev = t.feed(chunk({"tool_calls": [{"index": 0, "id": "fc1", "type": "function",
                                       "function": {"name": "f", "arguments": ""}}]}))
    caplog.set_level("WARNING", logger="kiko_lite.openai_compat")
    ev += t.feed(chunk({"tool_calls": [{"index": 0, "function": {"arguments": "{}"},
                                        "extra_content": {"google": {"thought_signature": GEMINI_SIG}}}]}))
    ev += t.feed(chunk({}, finish="tool_calls")) + t.finish()
    start = [d for n, d in ev if n == "content_block_start"][0]["content_block"]
    assert oc.tool_signature(start["id"]) is None
    assert any("after its tool call started" in r.getMessage() for r in caplog.records)
