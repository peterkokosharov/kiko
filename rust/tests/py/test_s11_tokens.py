# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
import json, unittest
from pathlib import Path
import kktest

ROOT = Path(__file__).resolve().parents[1]

class Tokens(unittest.TestCase):
    def setUp(self):
        from kikokernel import load
        self.k = load(str(kktest.lib_path()))

    def test_golden(self):
        cases = json.loads((ROOT / 'golden' / 'tokens.json').read_text())
        for c in cases['texts']:
            self.assertEqual(self.k.tokens_estimate_text(c['text']), c['tokens'], c)
        for c in cases['bodies']:
            self.assertEqual(self.k.tokens_estimate_messages(c['body']), c['tokens'], c)

    def test_non_object(self):
        from kikokernel import KernelError
        with self.assertRaises(KernelError):
            self.k.tokens_estimate_messages('[]')

if __name__ == '__main__':
    unittest.main()
