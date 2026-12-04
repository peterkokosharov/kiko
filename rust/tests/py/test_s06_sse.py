# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
"""Acceptance test for step S06 (SSE codec)."""

import ctypes
import json
import unittest
from pathlib import Path

import kktest
from kikokernel import SseParser, sse_encode

ROOT = Path(__file__).resolve().parents[1]


class Sse(unittest.TestCase):
    def setUp(self) -> None:
        self.lib = ctypes.CDLL(str(kktest.lib_path()))

    def test_encode_golden(self) -> None:
        cases = json.loads((ROOT / "golden" / "sse_encode.json").read_text())
        for c in cases:
            got = sse_encode(c["event"], c["data"], lib=self.lib)
            self.assertEqual(got, c["bytes"].encode("utf-8"))

    def test_parse_golden(self) -> None:
        cases = json.loads((ROOT / "golden" / "sse_parse.json").read_text())
        for c in cases:
            p = SseParser(self.lib)
            got = []
            for line in c["lines"]:
                ev = p.feed(line)
                got.append(None if ev is None else {"event": ev.event, "data": ev.data, "id": ev.id})
            ev = p.finish()
            got.append(None if ev is None else {"event": ev.event, "data": ev.data, "id": ev.id})
            p.close()
            self.assertEqual(got, c["results"])


if __name__ == "__main__":
    unittest.main()
