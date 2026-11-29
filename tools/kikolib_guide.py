# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Build the kikolib user guide: Markdown -> one self-contained HTML page -> PDF (dev tool, stdlib only).

Usage:  python -I tools/kikolib_guide.py [all|sync|check|html|pdf]      (default: all = sync + html + pdf)

  sync   copy each demo into the guide: a line ``<!-- demo: demo_x.py -->`` is followed by a ```python block that
         holds gateway/demos/kikolib/demo_x.py without its 3-line header; sync rewrites those blocks
  check  exit 1 when a demo block is out of date or the HTML is not the build of the current Markdown
  html   docs/gateway/kikolib/USER-GUIDE.md -> USER-GUIDE.html (plain CSS, no JavaScript)
  pdf    USER-GUIDE.html -> USER-GUIDE.pdf with Edge or Chrome headless (--print-to-pdf); set KIKO_BROWSER to the
         browser binary when it is not found. Nothing else is needed.

The Markdown subset: # headings, paragraphs, - and 1. lists, | tables |, ``` fences, `code`, **bold**, [links](url),
<!-- comments --> (dropped).
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE_DIR = ROOT / "docs" / "gateway" / "kikolib"
MD = GUIDE_DIR / "USER-GUIDE.md"
HTML_OUT = GUIDE_DIR / "USER-GUIDE.html"
PDF_OUT = GUIDE_DIR / "USER-GUIDE.pdf"
DEMOS = ROOT / "gateway" / "demos" / "kikolib"
HEADER_LINES = 3
DEMO_MARK = re.compile(r"<!-- demo: (demo_\w+\.py) -->")

CSS = """
:root { --fg: #1d1d1f; --muted: #5b5b66; --bg: #ffffff; --code-bg: #f4f4f6; --rule: #dcdce2; --link: #1f5fbf; }
@media (prefers-color-scheme: dark) {
  :root { --fg: #e6e6ea; --muted: #a0a0ab; --bg: #16161a; --code-bg: #24242a; --rule: #3a3a42; --link: #7fb0ff; }
}
html { background: var(--bg); color: var(--fg); }
body { font: 16px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; max-width: 46rem;
       margin: 0 auto; padding: 1.5rem 1rem 4rem; }
h1 { font-size: 2rem; margin: 0 0 .25rem; } h2 { margin-top: 2.2rem; border-bottom: 1px solid var(--rule); }
h3 { margin-top: 1.6rem; } a { color: var(--link); }
code, pre { font: 13.5px/1.45 ui-monospace, "Cascadia Mono", Consolas, Menlo, monospace; }
code { background: var(--code-bg); padding: .1em .3em; border-radius: 4px; }
pre { background: var(--code-bg); padding: .8rem 1rem; border-radius: 6px; overflow-x: auto; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; font-size: 15px; display: block; overflow-x: auto; }
th, td { border: 1px solid var(--rule); padding: .35rem .55rem; text-align: left; vertical-align: top; }
.demo { color: var(--muted); font-size: 14px; margin-bottom: -.6rem; }
@media print {
  :root { --fg: #000; --bg: #fff; --code-bg: #f2f2f2; --rule: #bbb; --link: #000; }
  body { max-width: none; padding: 0; font-size: 11pt; } pre { white-space: pre-wrap; break-inside: avoid; }
  h2, h3 { break-after: avoid; } table { display: table; }
}
"""


# ---- sync: demos -> guide ----------------------------------------------------------------------------

def demo_body(name: str) -> str:
    lines = (DEMOS / name).read_text(encoding="utf-8").splitlines()
    return "\n".join(lines[HEADER_LINES:]).strip("\n")


def synced(text: str) -> str:
    """The guide text with every demo block replaced by the current demo file."""
    lines, out, i = text.splitlines(), [], 0
    while i < len(lines):
        out.append(lines[i])
        m = DEMO_MARK.fullmatch(lines[i].strip())
        i += 1
        if not m:
            continue
        if i < len(lines) and lines[i].startswith("```"):  # drop the old block
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                i += 1
            i += 1
        out += ["```python", demo_body(m.group(1)), "```"]
    return "\n".join(out) + "\n"


# ---- Markdown subset -> HTML -------------------------------------------------------------------------

def inline(text: str) -> str:
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for p in parts:
        if p.startswith("`") and p.endswith("`") and len(p) > 1:
            out.append("<code>" + html.escape(p[1:-1]) + "</code>")
            continue
        s = html.escape(p, quote=False)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', s)
        out.append(s)
    return "".join(out)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _table(rows: list[str]) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], [r for r in cells[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
    out = ["<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
    out += ["<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body]
    return "\n".join(out) + "\n</tbody></table>"


def _list(items: list[str], ordered: bool) -> str:
    tag = "ol" if ordered else "ul"
    return f"<{tag}>" + "".join(f"<li>{inline(t)}</li>" for t in items) + f"</{tag}>"


_LIST_ITEM = re.compile(r"(?:[-*]|\d+\.)\s+(.*)")


def _block(lines: list[str], i: int) -> tuple[str, int]:
    """Render the block that starts at lines[i]; return (html, next index)."""
    line = lines[i]
    if line.startswith("```"):
        j = i + 1
        while j < len(lines) and not lines[j].startswith("```"):
            j += 1
        return "<pre><code>" + html.escape("\n".join(lines[i + 1:j])) + "</code></pre>", j + 1
    if m := DEMO_MARK.fullmatch(line.strip()):
        name = m.group(1)
        return f'<p class="demo">gateway/demos/kikolib/{name} (runs as is: <code>python -I {name}</code>)</p>', i + 1
    if line.startswith("<!--"):
        while i < len(lines) and "-->" not in lines[i]:
            i += 1
        return "", i + 1
    if m := re.match(r"(#{1,4})\s+(.*)", line):
        n, title = len(m.group(1)), m.group(2).strip()
        return f'<h{n} id="{slug(title)}">{inline(title)}</h{n}>', i + 1
    if line.lstrip().startswith("|"):
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        return _table(lines[i:j]), j
    if _LIST_ITEM.fullmatch(line):
        ordered, items, j = line[0].isdigit(), [], i
        while j < len(lines) and lines[j].strip():
            m = _LIST_ITEM.fullmatch(lines[j])
            if m:
                items.append(m.group(1))
            else:
                items[-1] += " " + lines[j].strip()  # continuation line of the item above
            j += 1
        return _list(items, ordered), j
    j = i
    while j < len(lines) and lines[j].strip() and not re.match(r"(#|```|\||<!--)", lines[j]) \
            and not _LIST_ITEM.fullmatch(lines[j]):
        j += 1
    return "<p>" + inline(" ".join(s.strip() for s in lines[i:j])) + "</p>", max(j, i + 1)


def to_html(md: str) -> str:
    lines, parts, i = md.splitlines(), [], 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        chunk, i = _block(lines, i)
        if chunk:
            parts.append(chunk)
    title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "kikolib")
    return ("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{html.escape(title)}</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
            + "\n".join(parts) + "\n</body>\n</html>\n")


# ---- PDF via a headless browser ----------------------------------------------------------------------

def find_browser() -> str | None:
    env = os.environ.get("KIKO_BROWSER")
    if env:
        return env
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        if found := shutil.which(name):
            return found
    return None


def build_pdf(src: Path = HTML_OUT, dst: Path = PDF_OUT) -> None:
    browser = find_browser()
    if browser is None:
        raise SystemExit("no Edge/Chrome/Chromium found; set KIKO_BROWSER to the browser binary")
    with tempfile.TemporaryDirectory() as profile:  # own profile: never talks to a running browser window
        cmd = [browser, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
               "--no-pdf-header-footer", f"--print-to-pdf={dst}", src.resolve().as_uri()]
        subprocess.run(cmd, check=True, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    if not dst.is_file() or dst.read_bytes()[:5] != b"%PDF-":
        raise SystemExit(f"the browser wrote no PDF: {dst}")


# ---- commands ----------------------------------------------------------------------------------------

def read_md() -> str:
    return MD.read_text(encoding="utf-8")


def check() -> list[str]:
    problems = []
    md = read_md()
    if synced(md) != md:
        problems.append("demo blocks in USER-GUIDE.md are out of date: run `python -I tools/kikolib_guide.py sync`")
    if not HTML_OUT.is_file() or HTML_OUT.read_text(encoding="utf-8") != to_html(md):
        problems.append("USER-GUIDE.html is not the build of USER-GUIDE.md: run `python -I tools/kikolib_guide.py`")
    return problems


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "all"
    if cmd not in ("all", "sync", "check", "html", "pdf"):
        print(__doc__)
        return 2
    if cmd == "check":
        problems = check()
        for p in problems:
            print(p)
        return 1 if problems else 0
    if cmd in ("all", "sync"):
        MD.write_text(synced(read_md()), encoding="utf-8", newline="\n")
    if cmd in ("all", "html"):
        HTML_OUT.write_text(to_html(read_md()), encoding="utf-8", newline="\n")
    if cmd in ("all", "pdf"):
        build_pdf()
    print("ok:", cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
