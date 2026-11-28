# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The tk tray icons: icons.py is reproducible from the .ico, sizes and badge colours match the states.

Run from the repo root: python -I -m unittest discover -s tray/tk/tests -t tray
"""
import base64
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tray"))
sys.path.insert(0, str(REPO / "tools"))
from tk import icons, model  # noqa: E402
import build_tk_icons as build  # noqa: E402


def decode(state, size):
    return build.decode_png(base64.b64decode("".join(icons.ICONS[(state, size)])))


class Icons(unittest.TestCase):
    def test_generated_file_is_current(self):
        r = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "build_tk_icons.py"), "--check"])
        self.assertEqual(r.returncode, 0, "icons.py is stale: run python -I tools/build_tk_icons.py")

    def test_every_state_and_size(self):
        for state in model.COLORS:
            for size in icons.SIZES:
                w, h, rows = decode(state, size)
                self.assertEqual((w, h), (size, size))
        self.assertEqual(decode(icons.PLAIN, 32)[:2], (32, 32))

    def test_badge_colour_matches_state(self):
        for state, col in model.COLORS.items():
            for size in icons.SIZES:
                w, _, rows = decode(state, size)
                c = int(w - w * 0.21 - max(1.0, w / 16) + 0.3)  # badge centre (see with_badge)
                px = tuple(rows[c][c * 4:c * 4 + 4])
                self.assertEqual(px, build.hex_rgb(col) + (255,), (state, size))

    def test_plain_has_no_badge(self):
        _, _, plain = decode(icons.PLAIN, 32)
        _, _, ok = decode("ok", 32)
        self.assertEqual(plain[2], ok[2])  # a row far from the badge
        self.assertNotEqual(plain[28], ok[28])


if __name__ == "__main__":
    unittest.main()
