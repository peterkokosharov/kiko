# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Shape check of an Anthropic request body before any translator (a malformed body is a 400, never a 500).

``app`` re-exports ``validate_request``; nothing here touches the network or the database.
"""
from __future__ import annotations

from kikolib.server import HTTPError

_TRANSLATE_ERRORS = (TypeError, AttributeError, KeyError, ValueError, IndexError, RecursionError)


def _bad(msg: str) -> HTTPError:
    return HTTPError(400, "invalid_request_error", msg)


def _check_blocks(blocks: list, path: str) -> None:
    """Every client value the translators dereference (block dicts, text, ids, source, tool_result content)."""
    for j, b in enumerate(blocks):
        where = f"{path}.{j}"
        if not isinstance(b, dict):
            raise _bad(f"{where}: Input should be a valid dictionary")
        kind = b.get("type")
        if kind == "text" and not isinstance(b.get("text", ""), str):
            raise _bad(f"{where}.text: Input should be a valid string")
        if kind in ("image", "document"):
            src = b.get("source")
            if not isinstance(src, dict) or not isinstance(src.get("type"), str):
                raise _bad(f"{where}.source: Input should be an object with a string type")
        if kind == "tool_use":
            if not (isinstance(b.get("id", ""), str) and isinstance(b.get("name", ""), str)):
                raise _bad(f"{where}: tool_use id and name must be strings")
            if not isinstance(b.get("input"), (dict, type(None))):
                raise _bad(f"{where}.input: Input should be an object")
        if kind == "tool_result":
            if not isinstance(b.get("tool_use_id", ""), str):
                raise _bad(f"{where}.tool_use_id: Input should be a valid string")
            inner = b.get("content")
            if not isinstance(inner, (str, list, type(None))):
                raise _bad(f"{where}.content: Input should be a string or a list")
            if isinstance(inner, list):
                _check_blocks(inner, f"{where}.content")


def validate_request(body: dict) -> None:
    """Check the Anthropic request shape once, before any translator, so a malformed client body is a 400 for
    every provider kind (never a 500). Only what the translators rely on is checked: unknown block types and
    extra fields (thinking, cache_control, images, documents, metadata ...) pass through. A body nested so
    deeply that checking it overflows the stack is a 400 too."""
    try:
        _validate(body)
    except RecursionError:
        raise _bad("request body is nested too deeply") from None


def _validate(body: dict) -> None:
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        raise _bad("messages: Input should be a valid list")
    for i, m in enumerate(msgs):
        if not isinstance(m, dict):
            raise _bad(f"messages.{i}: Input should be a valid dictionary")
        if m.get("role") not in ("user", "assistant"):
            raise _bad(f"messages.{i}.role: Input should be 'user' or 'assistant'")
        content = m.get("content")
        if isinstance(content, str):
            continue
        if not isinstance(content, list):
            raise _bad(f"messages.{i}.content: Input should be a string or a list of blocks")
        _check_blocks(content, f"messages.{i}.content")
    system = body.get("system")
    if system is not None and not isinstance(system, str):
        if not isinstance(system, list):
            raise _bad("system: Input should be a string or a list of text blocks")
        _check_blocks(system, "system")
    stops = body.get("stop_sequences")
    if stops is not None and not (isinstance(stops, list) and all(isinstance(x, str) for x in stops)):
        raise _bad("stop_sequences: Input should be a list of strings")
    tools = body.get("tools")
    if tools is not None:
        if not isinstance(tools, list) or not all(isinstance(t, dict) and isinstance(t.get("name"), str)
                                                  for t in tools):
            raise _bad("tools: Input should be a list of objects with a string name")
    if "max_tokens" in body:
        mt = body["max_tokens"]
        if isinstance(mt, bool) or not isinstance(mt, int) or mt <= 0:
            raise _bad("max_tokens: Input should be a positive integer")
