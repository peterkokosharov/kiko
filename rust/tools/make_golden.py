#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Write tests/golden/*.json from the REAL kikolib, so the Rust kernel is tested against the Python behaviour it
replaces. PART OF THE KIT (coders do not run or change it; the golden files are protected).

kikolib is found in $KIKOLIB_DIR (the folder that contains ``kikolib/``), else ``../gateway`` next to this repo's
folder (the layout after the move to kiko-src/rust/). Run: ``python3 tools/make_golden.py``.
"""

from __future__ import annotations

import email.utils
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, os.environ.get("KIKOLIB_DIR") or str(HERE.parent / "gateway"))

from kikolib import retry, sse, tokens  # noqa: E402  (path set above)

OUT = HERE / "tests" / "golden"

SSE_ENCODE = [  # (event, data text)
    ("message_start", '{"type":"message_start"}'), ("", "plain"), ("ping", '{"type":"ping"}'),
    ("two\nlines", "a\nb"), ("", "crlf\r\nand\rcr"), ("", ""), ("x", "unicode: жé \U0001f600"),
    ("", "trailing newline\n"),
]

SSE_STREAMS = [  # each: list of lines fed to a fresh Parser, then finish()
    ["data: hello", ""], ["event: delta", "data: a", "data: b", ""], [": comment", "data: x", ""],
    ["data:no-space", ""], ["data:  two-spaces", ""], ["id: 7", "data: with id", ""], ["id: bad\0id", "data: z", ""],
    ["event: e", ""], ["data: [DONE]", ""], ["data: no blank at end"], ["data: a\r", "\r"],
    ["field-without-colon", "data: q", ""], ["event:", "data: empty event name", ""], ["data", ""],
    ["data: 1", "", "data: 2", ""], ["retry: 100", "data: r", ""],
]

TOKEN_TEXTS = ["", "a", "abcd", "abcde", "жж", "\U0001f600", "hello world, this is a test"]

TOKEN_BODIES = [
    {}, {"system": "You are terse."}, {"messages": [{"role": "user", "content": "hi"}]},
    {"system": [{"type": "text", "text": "sys"}], "messages": [
        {"role": "user", "content": [{"type": "text", "text": "What is 2+2?"}]},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "add"},
                                          {"type": "tool_use", "name": "calc", "input": {"a": 2, "b": [2, "x"]}}]},
        {"role": "user", "content": [{"type": "tool_result", "content": [{"type": "text", "text": "4"}]}]}]},
    {"messages": [{"role": "user", "content": ["bare string block", {"type": "image"}, 7]}, "not a dict"]},
    {"tools": [{"name": "get_weather", "description": "Weather for a city",
                "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}}}]},
    {"messages": None, "tools": None}, {"messages": [{"role": "user", "content": "привет"}]},
]

NOW = 1_800_000_000.0
RETRY_AFTER = ["0", "2", "1.5", "  3 ", "-1", "nan", "abc", "",
               email.utils.formatdate(NOW + 30, usegmt=True), email.utils.formatdate(NOW - 30, usegmt=True)]


def _ev(e: sse.Event | None) -> dict | None:
    return None if e is None else {"event": e.event, "data": e.data, "id": e.id}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    enc = [{"event": ev, "data": d, "bytes": sse.encode(ev or None, d).decode()} for ev, d in SSE_ENCODE]
    parse = []
    for lines in SSE_STREAMS:
        p, events = sse.Parser(), []
        events += [_ev(p.feed(line)) for line in lines]
        events.append(_ev(p.finish()))
        parse.append({"lines": lines, "results": events})
    tok = {"texts": [{"text": t, "tokens": tokens.estimate_text(t)} for t in TOKEN_TEXTS],
           "bodies": [{"body": b, "tokens": tokens.estimate_messages(b)} for b in TOKEN_BODIES]}
    ra = {"now": NOW, "cases": [{"value": v, "seconds": retry.parse_retry_after(v, NOW)} for v in RETRY_AFTER]}
    for name, data in (("sse_encode", enc), ("sse_parse", parse), ("tokens", tok), ("retry_after", ra)):
        (OUT / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                          newline="\n")
        print(f"wrote tests/golden/{name}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
