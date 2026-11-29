# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus, claude-opus-5-5
# AI models: claude-opus-5-5
"""OpenAI chat completions (every upstream kiko talks to) <-> Anthropic Messages translation.

Pure functions, no network. kiko talks only this format upstream (docs/design/2026-11-28-openai-only-upstream.md).
Choices worth knowing:

* Request: the Anthropic fields are translated; Anthropic-only fields (metadata, cache_control, top_k, betas ...)
  are not sent. Fields a client sent in OpenAI terms travel in the pivot key ``kiko_openai`` (the chat front puts
  every field it does not translate there) and pass through unchanged, minus ``GLOBAL_DENY`` (fields that would
  steer where kiko sends a request, which key it uses, or the body shape) and the provider's deny-list
  (``providers/quirks.py``), which runs over the whole body last. ``extra_body`` is merged flat, or kept literal
  for Gemini.
* Tool call ids: the Anthropic id is ``toolu_`` + the upstream id; on the way back the prefix is removed,
  so the mapping is reversible without state. A Gemini thought signature
  (``tool_calls[].extra_content.google.thought_signature``) rides in the id as ``__thought__<urlsafe b64>``
  (Claude Code echoes ids verbatim) and is sent back only to providers with ``tool_signatures: google``.
  Invalid JSON arguments become ``{"_raw": "<text>"}`` and an input of exactly that shape is sent back as the
  raw argument string.
* Provider extras on the assistant message survive the round trip: ``reasoning_content`` / ``reasoning`` become a
  ``thinking`` block with the signature ``kiko.<field>`` (sent back as that field; DeepSeek needs it with tools);
  ``reasoning_details`` (OpenRouter) travel in a ``redacted_thinking`` block whose data is ``kiko1.<b64 JSON>``.
* tool_result blocks become ``role: tool`` messages placed before the rest of that user turn; images
  inside a tool_result are replaced by a text note (chat completions tool messages are text only).
* Reasoning: ``reasoning_content`` / ``reasoning`` fields, or ``<think>...</think>`` at the very start of
  the content, become a ``thinking`` block. Thinking blocks from history without a ``kiko.`` signature (real
  Anthropic ones, ``<think>`` text) are dropped.
* The upstream never says which stop sequence matched (and strips it); ``stop_sequence`` is reported only
  when the returned text still ends with one of the requested sequences.
* Streaming: tool call arguments are streamed as they arrive for the call being built. A delta for a call
  whose block was already closed (parallel calls interleaved out of order) is dropped.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from collections.abc import Mapping
from typing import Any

from . import quirks as qk

logger = logging.getLogger("kiko_lite.openai_compat")

ID_PREFIX = "toolu_"
SIG_SEP = "__thought__"  # Gemini thought signature carried in a tool_use id (the proven id-suffix method)
DUMMY_SIGNATURE = base64.b64encode(b"skip_thought_signature_validator").decode()  # Google's documented dummy
REASONING_SIG = "kiko."  # thinking block signature "kiko.<field>": the upstream field the text came from
EXTRAS_PREFIX = "kiko1."  # redacted_thinking data: carried assistant-message extras (JSON, urlsafe base64)
CARRIED_FIELDS = ("reasoning_content", "reasoning")
EXTRA_MESSAGE_FIELDS = ("reasoning_details",)
# Never taken from a client: they would steer where kiko sends a request, which key it uses, or the body shape.
GLOBAL_DENY = frozenset({"model", "messages", "stream", "stream_options", "tools", "tool_choice", "functions",
                         "function_call", "api_key", "api_base", "base_url", "api_version", "extra_headers",
                         "custom_llm_provider", "kiko_openai"})
_THINK_OPEN, _THINK_CLOSE = "<think>", "</think>"
_FINISH = {"stop": "end_turn", "length": "max_tokens", "tool_calls": "tool_use", "function_call": "tool_use",
           "content_filter": "refusal"}


class OpenAIStreamError(Exception):
    """An ``error`` object arrived in a response that was otherwise HTTP 200 (or inside a stream)."""

    def __init__(self, message: str, code: Any = None, kind: str = "") -> None:
        super().__init__(message)
        self.message, self.code, self.kind = message, code, kind


def endpoint(base_url: str, rules: Mapping[str, Any] | None = None) -> str:
    """Chat completions URL (plus the quirk set's query where it applies); the API key never goes in the URL."""
    return qk.endpoint_url(base_url, rules or {})


def headers(api_key: str, style: str = "bearer") -> dict[str, str]:
    """Auth style "bearer" or "header:<Name>"."""
    h = {"content-type": "application/json"}
    if style.startswith("header:"):
        h[style[7:]] = api_key
    else:
        h["authorization"] = "Bearer " + api_key
    return h


# ---- ids ----------------------------------------------------------------------------------------

def anthropic_id(upstream_id: str | None, signature: str | None = None) -> str:
    """``toolu_<upstream id>`` (a fresh one when the upstream gave none), plus ``__thought__<urlsafe b64>`` when a
    Gemini thought signature has to travel with the call."""
    tid = ID_PREFIX + upstream_id if upstream_id else ID_PREFIX + uuid.uuid4().hex[:24]
    if signature:
        tid += SIG_SEP + signature.replace("+", "-").replace("/", "_").rstrip("=")
    return tid


def tool_signature(tid: str) -> str | None:
    """The thought signature carried in a tool_use id (standard base64 again), else None."""
    _, sep, enc = (tid or "").partition(SIG_SEP)
    if not sep or not enc:
        return None
    sig = enc.replace("-", "+").replace("_", "/")
    return sig + "=" * (-len(sig) % 4)


def upstream_id(tid: str) -> str:
    """The upstream tool call id: prefix and signature suffix removed."""
    tid = (tid or "").partition(SIG_SEP)[0] or tid
    if tid.startswith(ID_PREFIX) and len(tid) > len(ID_PREFIX):
        return tid[len(ID_PREFIX):]
    return tid


def encode_extras(extras: Mapping[str, Any]) -> str:
    """Assistant-message extras -> ``redacted_thinking`` data (``kiko1.`` + urlsafe base64 of the JSON)."""
    raw = json.dumps(extras, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return EXTRAS_PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_extras(data: Any) -> dict | None:
    """``redacted_thinking`` data written by ``encode_extras`` -> the extras dict; anything else -> None."""
    if not isinstance(data, str) or not data.startswith(EXTRAS_PREFIX):
        return None
    enc = data[len(EXTRAS_PREFIX):]
    try:
        value = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)).decode("utf-8"))
    except ValueError:  # includes binascii.Error and UnicodeDecodeError
        return None
    return value if isinstance(value, dict) else None


def reasoning_field(signature: Any) -> str | None:
    """The upstream field a thinking block came from (signature ``kiko.<field>``), else None."""
    if isinstance(signature, str) and signature.startswith(REASONING_SIG):
        name = signature[len(REASONING_SIG):]
        return name if name in CARRIED_FIELDS else None
    return None


# ---- request ------------------------------------------------------------------------------------

def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _image_part(b: dict) -> dict | None:
    src = b.get("source") or {}
    if src.get("type") == "base64" and src.get("data"):
        return {"type": "image_url",
                "image_url": {"url": f"data:{src.get('media_type', 'image/png')};base64,{src['data']}"}}
    if src.get("type") == "url" and src.get("url"):
        return {"type": "image_url", "image_url": {"url": src["url"]}}
    return None


def _tool_result_text(b: dict) -> str:
    content = b.get("content")
    text = _text_of(content)
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "image" for c in content):
        text = (text + "\n" if text else "") + "[image omitted: images in tool results are not supported]"
    return text or "(no output)"


def _user_messages(content: Any) -> list[dict]:
    if isinstance(content, str):
        return [{"role": "user", "content": content}] if content else []
    tool_msgs: list[dict] = []
    parts: list[dict] = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            if b.get("text"):
                parts.append({"type": "text", "text": b["text"]})
        elif t == "image":
            p = _image_part(b)
            if p:
                parts.append(p)
        elif t == "tool_result":
            tool_msgs.append({"role": "tool", "tool_call_id": upstream_id(str(b.get("tool_use_id", ""))),
                              "content": _tool_result_text(b)})
    msgs = tool_msgs  # tool messages must directly follow the assistant tool_calls message
    if parts:
        if all(p["type"] == "text" for p in parts):
            msgs.append({"role": "user", "content": "\n".join(p["text"] for p in parts)})
        else:
            msgs.append({"role": "user", "content": parts})
    return msgs


def _arguments(inp: Any) -> str:
    if isinstance(inp, dict) and set(inp) == {"_raw"} and isinstance(inp["_raw"], str):
        return inp["_raw"]
    return json.dumps(inp if isinstance(inp, dict) else {}, ensure_ascii=False)


def _gemini_major(model: str) -> int:
    m = re.search(r"gemini-(\d+)", model or "")
    return int(m.group(1)) if m else 0


def _assistant_message(content: Any, rules: Mapping[str, Any], model: str) -> dict | None:
    if isinstance(content, str):
        return {"role": "assistant", "content": content} if content else None
    texts: list[str] = []
    calls: list[dict] = []
    reasoning: dict[str, list[str]] = {}
    extras: dict[str, Any] = {}
    google = rules.get("tool_signatures") == "google"
    for b in content or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text" and b.get("text"):
            texts.append(b["text"])
        elif t == "tool_use":
            tid = str(b.get("id", ""))
            call: dict[str, Any] = {"id": upstream_id(tid) or anthropic_id(None), "type": "function",
                                    "function": {"name": b.get("name", ""), "arguments": _arguments(b.get("input"))}}
            sig = tool_signature(tid)
            if google and sig:
                call["extra_content"] = {"google": {"thought_signature": sig}}
            calls.append(call)
        elif t == "thinking":
            field = reasoning_field(b.get("signature"))
            if field and isinstance(b.get("thinking"), str):
                reasoning.setdefault(field, []).append(b["thinking"])
        elif t == "redacted_thinking":
            extras.update(decode_extras(b.get("data")) or {})
        # real Anthropic thinking, unknown blocks: dropped
    if not texts and not calls:
        return None
    msg: dict[str, Any] = {"role": "assistant", "content": "\n".join(texts) or None}
    if calls:
        msg["tool_calls"] = calls
        start = rules.get("dummy_signature_from")
        if (google and start and _gemini_major(model) >= int(start)
                and not any("extra_content" in c for c in calls)):
            calls[0]["extra_content"] = {"google": {"thought_signature": DUMMY_SIGNATURE}}
            logger.info("Gemini turn without a thought signature (history not from Gemini): dummy signature sent")
    for field, parts in reasoning.items():
        msg[field] = "".join(parts)
    for k, v in extras.items():
        if k in EXTRA_MESSAGE_FIELDS:
            msg[k] = v
    return msg


def _tool_choice(tc: Any) -> Any:
    kind = tc.get("type") if isinstance(tc, dict) else None
    if kind == "auto":
        return "auto"
    if kind == "any":
        return "required"
    if kind == "none":
        return "none"
    if kind == "tool" and tc.get("name"):
        return {"type": "function", "function": {"name": tc["name"]}}
    return None


def _pass_through(out: dict[str, Any], extras: Any, rules: Mapping[str, Any]) -> None:
    """Merge the client's OpenAI fields (``kiko_openai``) into the body: never over a field kiko built, never a
    ``GLOBAL_DENY`` field; ``extra_body`` flat, or literal for Gemini (``extra_body.google``)."""
    if not isinstance(extras, dict):
        return
    for k, v in extras.items():
        if isinstance(k, str) and k not in GLOBAL_DENY and k not in ("extra_body", "google"):
            out.setdefault(k, v)
    eb = dict(extras["extra_body"]) if isinstance(extras.get("extra_body"), dict) else {}
    if isinstance(extras.get("google"), dict):
        inner = eb.get("google") if isinstance(eb.get("google"), dict) else {}
        eb["google"] = {**extras["google"], **inner}
    if not eb:
        return
    if rules.get("extra_body") == "nest":
        out["extra_body"] = eb
    else:
        for k, v in eb.items():
            if isinstance(k, str) and k not in GLOBAL_DENY:
                out.setdefault(k, v)


def to_openai(body: dict, upstream_model: str, *, quirks: Mapping[str, Any] | None = None,
              max_tokens_field: str = "max_tokens", stream_usage: bool = True, mistral: bool = False,
              thinking: str | None = None) -> dict:
    """Anthropic Messages request -> chat completions request body.

    ``quirks``: the provider's rules (``providers.quirks.rules_for``); the keyword flags ``max_tokens_field``,
    ``stream_usage`` and ``mistral`` are the older spelling of the same rules and are merged in.
    ``thinking`` (per-model, from the models table): None = send nothing; "on" / "off" = NVIDIA's documented
    ``chat_template_kwargs: {"enable_thinking": true|false}`` body field; "off-prompt" = a "/no_think" line at the
    end of the system message instead. Note: a model that keeps thinking on may spend the whole max_tokens on
    reasoning and answer with an empty text; the client still gets the thinking block, nothing is added.
    """
    rules = qk._merge(dict(quirks or {}), qk._legacy({"max_tokens_field": max_tokens_field,
                                                      "stream_usage": stream_usage, "mistral": mistral}))
    messages: list[dict] = []
    system = _text_of(body.get("system"))
    if system:
        messages.append({"role": "system", "content": system})
    for m in body.get("messages") or []:
        if not isinstance(m, dict):
            continue
        if m.get("role") == "assistant":
            a = _assistant_message(m.get("content"), rules, upstream_model)
            if a:
                messages.append(a)
        else:
            messages += _user_messages(m.get("content"))
    if thinking == "off-prompt":
        if messages and messages[0]["role"] == "system":
            messages[0]["content"] += "\n/no_think"
        else:
            messages.insert(0, {"role": "system", "content": "/no_think"})
    out: dict[str, Any] = {"model": upstream_model, "messages": messages}
    if thinking in ("on", "off"):
        out["chat_template_kwargs"] = {"enable_thinking": thinking == "on"}
    tools = []
    for tool in body.get("tools") or []:
        if not isinstance(tool, dict) or not isinstance(tool.get("input_schema"), dict):
            continue  # Anthropic server tools (web_search ...) have no chat completions equivalent
        params = {k: v for k, v in tool["input_schema"].items() if k != "$schema"}
        params.setdefault("type", "object")
        tools.append({"type": "function", "function": {
            "name": tool.get("name", ""), "description": tool.get("description") or "", "parameters": params}})
    if tools:
        out["tools"] = tools
        choice = _tool_choice(body.get("tool_choice"))
        if choice is not None:
            out["tool_choice"] = choice
    if body.get("max_tokens") is not None:
        out["max_tokens"] = body["max_tokens"]  # renamed by the quirks where needed
    for key in ("temperature", "top_p"):
        if body.get(key) is not None:
            out[key] = body[key]
    stops = body.get("stop_sequences")
    if isinstance(stops, list) and stops:
        out["stop"] = [s for s in stops if isinstance(s, str)][:4]  # OpenAI allows at most 4
    if body.get("stream"):
        out["stream"] = True
        out["stream_options"] = {"include_usage": True}  # removed by the quirks where the provider rejects it
    th = body.get("thinking")
    if rules.get("forward_thinking") and isinstance(th, dict) and isinstance(th.get("type"), str):
        out["thinking"] = {"type": th["type"]}
    _pass_through(out, body.get("kiko_openai"), rules)
    return qk.apply(out, rules)


# ---- response -----------------------------------------------------------------------------------

def parse_arguments(raw: Any) -> dict:
    """Tool call arguments -> dict; anything unparseable is kept as {"_raw": text}."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        v = json.loads(raw)
    except ValueError:
        return {"_raw": raw}
    return v if isinstance(v, dict) else {"_raw": raw}


def _usage(u: Any) -> dict[str, int]:
    u = u if isinstance(u, dict) else {}
    prompt = int(u.get("prompt_tokens") or 0)
    det = u.get("prompt_tokens_details")
    cached = int((det.get("cached_tokens") if isinstance(det, dict) else 0) or u.get("prompt_cache_hit_tokens") or 0)
    out = {"input_tokens": max(prompt - cached, 0), "output_tokens": int(u.get("completion_tokens") or 0)}
    if cached:
        out["cache_read_input_tokens"] = cached
    return out


def _stop(finish: str | None, has_tool: bool, text: str, stops: tuple[str, ...]) -> tuple[str, str | None]:
    if has_tool and finish in (None, "stop"):
        return "tool_use", None
    reason = _FINISH.get(finish or "", "end_turn")
    if reason == "end_turn":
        for s in stops:
            if s and text.endswith(s):
                return "stop_sequence", s
    return reason, None


def _split_think(text: str) -> tuple[str, str]:
    s = text.lstrip()
    if not s.startswith(_THINK_OPEN):
        return "", text
    end = s.find(_THINK_CLOSE)
    if end < 0:
        return s[len(_THINK_OPEN):].strip("\n"), ""
    return s[len(_THINK_OPEN):end].strip("\n"), s[end + len(_THINK_CLOSE):].lstrip("\n")


def _call_signature(call: Any) -> str | None:
    """``extra_content.google.thought_signature`` of an upstream tool call (Gemini), else None."""
    ec = call.get("extra_content") if isinstance(call, dict) else None
    g = ec.get("google") if isinstance(ec, dict) else None
    sig = g.get("thought_signature") if isinstance(g, dict) else None
    return sig if isinstance(sig, str) and sig else None


def raise_if_error(obj: Any) -> None:
    if isinstance(obj, dict) and obj.get("error"):
        err = obj["error"]
        if isinstance(err, dict):
            raise OpenAIStreamError(str(err.get("message") or "upstream error"), err.get("code"),
                                    str(err.get("type") or ""))
        raise OpenAIStreamError(str(err))


def from_openai(resp: dict, model: str, stop_sequences: list[str] | tuple[str, ...] | None = None) -> dict:
    """Non-stream chat completion -> Anthropic message. Raises OpenAIStreamError on an ``error`` object."""
    raise_if_error(resp)
    choice = (resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content: list[dict] = []
    text = msg.get("content") if isinstance(msg.get("content"), str) else ""
    signature = ""
    for field in CARRIED_FIELDS:
        if isinstance(msg.get(field), str) and msg[field]:
            thinking, signature = msg[field], REASONING_SIG + field
            break
    else:
        thinking, text = _split_think(text)
    if thinking:
        content.append({"type": "thinking", "thinking": thinking, "signature": signature})
    extras = {k: msg[k] for k in EXTRA_MESSAGE_FIELDS if msg.get(k)}
    if extras:
        content.append({"type": "redacted_thinking", "data": encode_extras(extras)})
    if text:
        content.append({"type": "text", "text": text})
    calls = msg.get("tool_calls") or []
    for c in calls:
        fn = (c.get("function") or {}) if isinstance(c, dict) else {}
        content.append({"type": "tool_use", "id": anthropic_id(c.get("id"), _call_signature(c)),
                        "name": fn.get("name", ""), "input": parse_arguments(fn.get("arguments"))})
    if not content:
        content.append({"type": "text", "text": ""})  # Claude Code indexes content[0]
    stop, seq = _stop(choice.get("finish_reason"), bool(calls), text, tuple(stop_sequences or ()))
    return {"id": "msg_" + uuid.uuid4().hex[:24], "type": "message", "role": "assistant", "model": model,
            "content": content, "stop_reason": stop, "stop_sequence": seq, "usage": _usage(resp.get("usage"))}


# ---- streaming ----------------------------------------------------------------------------------

def _hold_len(buf: str, tag: str) -> int:
    """Length of the longest proper suffix of ``buf`` that is a prefix of ``tag``."""
    for k in range(min(len(tag) - 1, len(buf)), 0, -1):
        if buf.endswith(tag[:k]):
            return k
    return 0


class StreamTranslator:
    """Chat completion chunks (as dicts) -> Anthropic SSE events [(event_name, data), ...].

    ``feed(chunk)`` per chunk (raises OpenAIStreamError on an ``error`` object), ``finish()`` once at
    ``[DONE]`` / end of stream (idempotent). Usage normally arrives in the last chunk, after finish_reason.
    """

    def __init__(self, model: str, stop_sequences: list[str] | tuple[str, ...] | None = None) -> None:
        self.model = model
        self.stop_sequences = tuple(stop_sequences or ())
        self._started = False
        self._done = False
        self._open: str | None = None  # "text" | "thinking" | "tool" | None
        self._open_call: int | None = None
        self._index = -1
        self._calls: dict[int, dict[str, Any]] = {}
        self._last_call_id = ""
        self._finish: str | None = None
        self._usage: dict[str, int] = {"input_tokens": 0, "output_tokens": 0}
        self._cmode = "head"  # content parser: head (undecided) | think | plain
        self._hold = ""
        self._strip_lead = False
        self._tail = ""
        self._emitted = False
        self._think_field = ""  # the delta field the reasoning came from (reasoning_content | reasoning)
        self._extras: dict[str, list] = {}  # reasoning_details collected over the stream

    @property
    def complete(self) -> bool:
        """True once a finish_reason was seen (a stream that ends without one was cut off)."""
        return self._finish is not None

    # -- block helpers --
    def _start(self) -> list[tuple[str, dict]]:
        if self._started:
            return []
        self._started = True
        msg = {"id": "msg_" + uuid.uuid4().hex[:24], "type": "message", "role": "assistant", "model": self.model,
               "content": [], "stop_reason": None, "stop_sequence": None,
               "usage": {"input_tokens": 0, "output_tokens": 1}}
        return [("message_start", {"type": "message_start", "message": msg})]

    def _close(self) -> list[tuple[str, dict]]:
        if self._open is None:
            return []
        ev: list[tuple[str, dict]] = []
        if self._open == "tool" and self._open_call is not None:
            self._calls[self._open_call]["closed"] = True
        if self._open == "thinking" and self._think_field:
            ev.append(self._delta({"type": "signature_delta", "signature": REASONING_SIG + self._think_field}))
            self._think_field = ""
        self._open, self._open_call = None, None
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": self._index}))
        return ev

    def _begin(self, kind: str, block: dict) -> list[tuple[str, dict]]:
        ev = self._close()
        self._index += 1
        self._open = kind
        self._emitted = True
        ev.append(("content_block_start", {"type": "content_block_start", "index": self._index,
                                           "content_block": block}))
        return ev

    def _delta(self, delta: dict) -> tuple[str, dict]:
        return ("content_block_delta", {"type": "content_block_delta", "index": self._index, "delta": delta})

    def _emit(self, kind: str, text: str) -> list[tuple[str, dict]]:
        if not text:
            return []
        ev: list[tuple[str, dict]] = []
        if self._open != kind:
            ev += self._begin(kind, {"type": "text", "text": ""} if kind == "text"
                              else {"type": "thinking", "thinking": "", "signature": ""})
        if kind == "text":
            self._tail = (self._tail + text)[-max([len(s) for s in self.stop_sequences] + [1]):]
            ev.append(self._delta({"type": "text_delta", "text": text}))
        else:
            ev.append(self._delta({"type": "thinking_delta", "thinking": text}))
        return ev

    # -- content (text with optional leading <think> block) --
    def _content(self, text: str) -> list[tuple[str, dict]]:
        ev: list[tuple[str, dict]] = []
        buf, self._hold = self._hold + text, ""
        while buf:
            if self._cmode == "head":
                s = buf.lstrip()
                if not s:
                    self._hold = buf
                    break
                if s.startswith(_THINK_OPEN):
                    buf, self._cmode = s[len(_THINK_OPEN):], "think"
                    continue
                if _THINK_OPEN.startswith(s):
                    self._hold = buf
                    break
                self._cmode = "plain"
                continue
            if self._cmode == "think":
                i = buf.find(_THINK_CLOSE)
                if i >= 0:
                    ev += self._emit("thinking", buf[:i])
                    buf, self._cmode, self._strip_lead = buf[i + len(_THINK_CLOSE):], "plain", True
                    continue
                k = _hold_len(buf, _THINK_CLOSE)
                ev += self._emit("thinking", buf[:len(buf) - k])
                self._hold = buf[len(buf) - k:]
                break
            if self._strip_lead:
                buf = buf.lstrip("\n")
                if not buf:
                    break
                self._strip_lead = False
            ev += self._emit("text", buf)
            break
        return ev

    def _tool_delta(self, tc: dict) -> list[tuple[str, dict]]:
        idx = tc.get("index")
        if not isinstance(idx, int):  # some providers omit the index: a new id means a new call
            tid = tc.get("id") or ""
            if self._calls and not (tid and tid != self._last_call_id):
                idx = max(self._calls)
            else:
                idx = len(self._calls)
        call = self._calls.setdefault(idx, {"id": "", "name": "", "pending": "", "block": None, "closed": False,
                                            "sig": None})
        fn = tc.get("function") or {}
        sig = _call_signature(tc)
        if sig and not call["sig"]:
            if call["block"] is not None:
                logger.warning("thought signature arrived after its tool call started; it cannot be carried")
            call["sig"] = sig
        if tc.get("id") and not call["id"]:
            call["id"] = str(tc["id"])
            self._last_call_id = call["id"]
        if fn.get("name") and not call["name"]:
            call["name"] = str(fn["name"])
        args = fn.get("arguments")
        if isinstance(args, dict):
            args = json.dumps(args)
        if isinstance(args, str) and args:
            call["pending"] += args
        ev: list[tuple[str, dict]] = []
        if call["block"] is None and call["name"] and not call["closed"]:
            ev += self._begin("tool", {"type": "tool_use", "id": anthropic_id(call["id"], call["sig"]),
                                       "name": call["name"], "input": {}})
            call["block"], self._open_call = self._index, idx
        if call["block"] is not None and not call["closed"] and call["pending"]:
            ev.append(self._delta({"type": "input_json_delta", "partial_json": call["pending"]}))
            call["pending"] = ""
        return ev

    def feed(self, chunk: dict) -> list[tuple[str, dict]]:
        raise_if_error(chunk)
        ev = self._start()
        u = chunk.get("usage")
        if isinstance(u, dict) and (u.get("prompt_tokens") or u.get("completion_tokens")):
            self._usage = _usage(u)
        choices = chunk.get("choices") or []
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        delta = choice.get("delta") or {}
        for field in CARRIED_FIELDS:
            reasoning = delta.get(field)
            if isinstance(reasoning, str) and reasoning:
                if self._open != "thinking":
                    self._think_field = field
                ev += self._emit("thinking", reasoning)
                break
        for field in EXTRA_MESSAGE_FIELDS:
            items = delta.get(field)
            if isinstance(items, list) and items:
                self._extras.setdefault(field, []).extend(items)
        content = delta.get("content")
        if isinstance(content, str) and content:
            ev += self._content(content)
        for tc in delta.get("tool_calls") or []:
            if isinstance(tc, dict):
                ev += self._tool_delta(tc)
        if choice.get("finish_reason"):
            self._finish = choice["finish_reason"]
        return ev

    def finish(self) -> list[tuple[str, dict]]:
        """Flush held text, close the open block, emit message_delta + message_stop (idempotent)."""
        if self._done:
            return []
        self._done = True
        ev = self._start()
        if self._hold:
            held, self._hold = self._hold, ""
            if self._cmode == "think":
                ev += self._emit("thinking", held)
            elif held.strip():
                ev += self._emit("text", held)
        if self._extras:
            ev += self._begin("redacted", {"type": "redacted_thinking", "data": encode_extras(self._extras)})
        if not self._emitted:
            ev += self._begin("text", {"type": "text", "text": ""})
        ev += self._close()
        has_tool = any(c["block"] is not None for c in self._calls.values())
        stop, seq = _stop(self._finish, has_tool, self._tail, self.stop_sequences)
        ev.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": seq},
                                     "usage": dict(self._usage)}))
        ev.append(("message_stop", {"type": "message_stop"}))
        return ev
