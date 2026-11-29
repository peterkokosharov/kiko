# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The kikolib user guide stays true: its code blocks are the demos (which gateway/tests/kiko/test_kikolib_demos.py
runs), every demo is in it, the committed HTML is the build of the Markdown, and the PDF exists."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kikolib_guide as g  # noqa: E402


class GuideTest(unittest.TestCase):
    def test_guide_is_in_sync_and_built(self):
        self.assertEqual(g.check(), [])

    def test_every_demo_is_in_the_guide(self):
        named = set(g.DEMO_MARK.findall(g.read_md()))
        self.assertEqual(named, {p.name for p in g.DEMOS.glob("demo_*.py")})

    def test_demo_blocks_hold_the_demo_code(self):
        md = g.read_md()
        for p in g.DEMOS.glob("demo_*.py"):
            self.assertIn(g.demo_body(p.name), md, p.name)

    def test_pdf_exists(self):
        self.assertEqual(g.PDF_OUT.read_bytes()[:5], b"%PDF-")

    def test_markdown_subset(self):
        out = g.to_html("# T\n\nA `x<y` and **b** [l](https://e.test).\n\n- one\n- two\n\n| a | b |\n|---|---|\n"
                        "| 1 | 2 |\n\n```\n<tag>\n```\n<!-- gone -->\n")
        for want in ('<h1 id="t">T</h1>', "<code>x&lt;y</code>", "<strong>b</strong>", '<a href="https://e.test">l</a>',
                     "<ul><li>one</li><li>two</li></ul>", "<td>1</td>", "<pre><code>&lt;tag&gt;</code></pre>"):
            self.assertIn(want, out)
        self.assertNotIn("gone", out)
        self.assertNotIn("<script", out)

    def test_sync_replaces_a_stale_block(self):
        name = sorted(p.name for p in g.DEMOS.glob("demo_*.py"))[0]
        stale = f"<!-- demo: {name} -->\n```python\nold\n```\ntext\n"
        new = g.synced(stale)
        self.assertNotIn("old", new)
        self.assertIn(g.demo_body(name), new)
        self.assertTrue(new.endswith("```\ntext\n"))


if __name__ == "__main__":
    unittest.main()
