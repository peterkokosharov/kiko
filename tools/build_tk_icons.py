# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Generates tray/tk/icons.py from tray/win/kiko-tray.ico (the icon of the native trays).

Parses the ICO directory, decodes the PNG frames (8-bit RGBA/RGB, any filter), draws an anti-aliased state
badge (supersampled circle with a white ring) in the bottom-right corner for every state of
tray/tk/model.py COLORS, and embeds the results as base64 PNG. Pixels are deterministic; the PNG bytes
depend on the zlib build, so --check compares decoded pixels.
Stdlib only.  Usage: python tools/build_tk_icons.py [--check]   (--check: exit 1 if icons.py is out of date)
"""
from __future__ import annotations

import base64
import math
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "tray" / "win" / "kiko-tray.ico"
OUT = ROOT / "tray" / "tk" / "icons.py"
SIZES = (16, 24, 32)
PLAIN = "plain"  # no badge: window icon
SS = 8  # supersampling per axis for the badge
RING = (255, 255, 255)


def read_ico(data: bytes) -> dict[int, bytes]:
    """size -> PNG bytes of every PNG frame (BMP/DIB frames are not used by kiko-tray.ico)."""
    _, kind, n = struct.unpack("<HHH", data[:6])
    if kind != 1:
        raise ValueError("not an ICO")
    frames = {}
    for i in range(n):
        w, _h, _c, _r, _p, _b, size, off = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        blob = data[off:off + size]
        if blob[:8] == b"\x89PNG\r\n\x1a\n" and w:
            frames[w] = blob
    return frames


def decode_png(blob: bytes) -> tuple[int, int, list[list[int]]]:
    """-> (w, h, rows of RGBA ints flat [r,g,b,a,...]); 8-bit RGB or RGBA, non-interlaced."""
    pos, idat, hdr = 8, b"", None
    while pos < len(blob):
        ln, typ = struct.unpack(">I4s", blob[pos:pos + 8])
        body = blob[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"IDAT":
            idat += body
    w, h, depth, ctype, _, _, interlace = hdr
    if depth != 8 or ctype not in (2, 6) or interlace:
        raise ValueError("unsupported PNG")
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows, prev = [], bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        cur = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = cur[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                cur[i] = (cur[i] + a) & 255
            elif f == 2:
                cur[i] = (cur[i] + b) & 255
            elif f == 3:
                cur[i] = (cur[i] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 255
        prev = cur
        if bpp == 3:
            px = bytearray()
            for x in range(w):
                px += cur[x * 3:x * 3 + 3] + b"\xff"
            rows.append(list(px))
        else:
            rows.append(list(cur))
    return w, h, rows


def encode_png(w: int, h: int, rows: list[list[int]]) -> bytes:
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def hex_rgb(s: str) -> tuple[int, int, int]:
    return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)


def over(dst: tuple[float, float, float, float], src: tuple[int, int, int], a: float) -> tuple[float, float, float, float]:
    """Straight-alpha 'src with coverage a over dst' (all channels 0..255, alpha 0..1)."""
    da = dst[3]
    oa = a + da * (1 - a)
    if oa <= 0:
        return (0.0, 0.0, 0.0, 0.0)
    return tuple((src[i] * a + dst[i] * da * (1 - a)) / oa for i in range(3)) + (oa,)  # type: ignore[return-value]


def with_badge(w: int, rows: list[list[int]], color: tuple[int, int, int]) -> list[list[int]]:
    ring_w = max(1.0, w / 16)
    r_in = w * 0.21
    r_out = r_in + ring_w
    cx = cy = w - r_out + 0.3  # tucked into the bottom-right corner
    out = []
    for y in range(w):
        row = []
        for x in range(w):
            ci = co = 0
            for sy in range(SS):
                for sx in range(SS):
                    d = math.hypot(x + (sx + 0.5) / SS - cx, y + (sy + 0.5) / SS - cy)
                    ci += d <= r_in
                    co += d <= r_out
            n = SS * SS
            px = rows[y][x * 4:x * 4 + 4]
            cur = (float(px[0]), float(px[1]), float(px[2]), px[3] / 255)
            if co:
                cur = over(cur, RING, co / n)
            if ci:
                cur = over(cur, color, ci / n)
            row += [round(cur[0]), round(cur[1]), round(cur[2]), round(cur[3] * 255)]
        out.append(row)
    return out


def build() -> str:
    sys.path.insert(0, str(ROOT / "tray"))
    from tk import model  # noqa: E402  (the package is tray/tk; imported as "tk" from tray/)

    frames = read_ico(ICO.read_bytes())
    lines = []
    for size in SIZES:
        w, h, rows = decode_png(frames[size])
        assert (w, h) == (size, size)
        if size == 32:
            lines.append((PLAIN, size, encode_png(w, h, rows)))
        for state, col in model.COLORS.items():
            lines.append((state, size, encode_png(w, h, with_badge(w, rows, hex_rgb(col)))))
    head = ('# SPDX-License-Identifier: MIT\n# Author: Peter Kokosharov <peter.kokosharov@gmail.com>\n'
            '# AI models: claude-sonnet-5-5\n'
            '"""GENERATED by tools/build_tk_icons.py from tray/win/kiko-tray.ico - do not edit.\n\n'
            'ICONS[(state, size)] = base64 PNG: the kiko icon with a state badge in the bottom-right corner;\n'
            '(PLAIN, 32) = the icon without badge (window icon)."""\n\nPLAIN = "plain"\nSIZES = %r\nICONS = {\n' % (SIZES,))
    body = "".join('    (%r, %d): (\n%s    ),\n' % (s, z, "".join(
        "        %r\n" % b64[i:i + 100] for i in range(0, len(b64), 100)))
        for s, z, b64 in ((s, z, base64.b64encode(p).decode()) for s, z, p in lines))
    return head + body + "}\n"


def same_pixels(have: str, want: str) -> bool:
    """True when both icons.py texts hold the same icons, compared by decoded pixels. The PNG bytes are NOT
    comparable across machines: zlib.compress(level 9) differs between zlib builds (zlib vs zlib-ng on CI Linux)."""
    def load(src):
        ns: dict = {}
        exec(compile(src, "icons.py", "exec"), ns)
        return {k: decode_png(base64.b64decode("".join(v))) for k, v in ns["ICONS"].items()}
    return load(have) == load(want)


def main() -> int:
    text = build()
    if "--check" in sys.argv:
        return 0 if OUT.read_text(encoding="utf-8") == text else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
