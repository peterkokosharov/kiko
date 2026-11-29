# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: claude-opus-5-5
"""Safe reader and writer for the YAML subset that config files use (no pyyaml needed).

``load(text)`` returns dicts, lists, str, int, float, bool and None; it never evaluates anything or builds
objects. Supported: block mappings and sequences, plain / quoted scalars, ``#`` comments, one-line flow
``[...]`` / ``{...}``, ``|`` / ``>`` block scalars (``-`` / ``+`` chomping), a leading ``---``. Typing follows
PyYAML ``safe_load`` (YAML 1.1: yes/no/on/off are booleans) EXCEPT dates/times and base-60 numbers (1:30), which
stay str; the last of duplicate keys wins. Anchors, aliases, tags, several documents, complex keys, multi-line
quoted or flow scalars, text glued to a closing quote and int keys >= 2**61-1 raise ``YAMLError`` with the line
number, as does input over ``max_chars`` (128 Ki) or nested deeper than ``max_depth`` (64). ``dump(obj)`` writes
block YAML that ``load`` and PyYAML read back to the same values (order kept)."""

from __future__ import annotations

import json
import math
import re
import sys
from collections.abc import Iterable
from typing import Any, NamedTuple

__all__ = ["YAMLError", "load", "dump", "MAX_CHARS", "MAX_DEPTH"]

MAX_CHARS = 128 * 1024
MAX_DEPTH = 64


class YAMLError(ValueError):
    """Unsupported, malformed or too large YAML; ``line`` is the 1-based line number (or None)."""
    def __init__(self, msg: str, line: int | None = None) -> None:
        super().__init__(f"line {line}: {msg}" if line else msg)
        self.line = line


class _Line(NamedTuple):
    indent: int
    content: str
    no: int
    block: str | None = None  # value of the block scalar whose header ends this line


_BOM, _LS, _PS, _NEL = chr(0xFEFF), chr(0x2028), chr(0x2029), chr(0x85)
_KEY_COLON = re.compile(r":(?:\s|$)")
_SPACES = re.compile(" *")
_RUNS = {"'": re.compile("[^']+"), '"': re.compile('[^"\\\\]+')}  # quoted text up to the next quote / backslash
_FLOW_PLAIN = (re.compile("[^,\\]}]*"), re.compile("[^,\\]}:]*"))  # a flow item / a flow key
_ORDINARY = re.compile("[^ \t#'\"\\[\\]{},:?-]+")  # characters that never change the comment scan
_INTS = ((re.compile(r"[-+]?(?:0|[1-9][0-9_]*)\Z"), 10), (re.compile(r"[-+]?0x[0-9a-fA-F_]+\Z"), 16),
         (re.compile(r"[-+]?0b[01_]+\Z"), 2), (re.compile(r"[-+]?0[0-7_]+\Z"), 8))
_FLOAT = re.compile(r"(?:[-+]?[0-9][0-9_]*\.[0-9_]*|\.[0-9_]+)(?:[eE][-+][0-9]+)?\Z")  # NOSONAR ASCII on purpose
_BLOCK_HEAD = re.compile(r"[|>][-+]?\Z")
_is_dash = re.compile(r"-(?: |\Z)").match  # a "- " / "-" sequence entry
_BLOCK_INDICATOR = re.compile(r"(?:^|\s)[|>](?:[-+]?[1-9]|[1-9][-+])\Z")
# characters PyYAML refuses in a stream, plus NEL / LS / PS (line breaks for PyYAML, not for this reader)
_UNSAFE = re.compile("[^\t\n\r\x20-\x7e\xa0-%s%s-%s%s-%s]|[%s%s]" % tuple(
    map(chr, (0xD7FF, 0xE000, 0xFFFD, 0x10000, 0x10FFFF, 0x2028, 0x2029))))
_TOO_DEEP = "document nested too deeply (see max_depth)"
_UNTERMINATED = "unterminated flow collection (multi-line flow is not supported)"
_CONSTANTS: dict[str, Any] = {
    **dict.fromkeys(("~", "null", "Null", "NULL", "")),
    **dict.fromkeys(("yes", "Yes", "YES", "true", "True", "TRUE", "on", "On", "ON"), True),
    **dict.fromkeys(("no", "No", "NO", "false", "False", "FALSE", "off", "Off", "OFF"), False),
    **{sign + inf: float(sign + "inf") for sign in ("", "+", "-") for inf in (".inf", ".Inf", ".INF")},
    **dict.fromkeys((".nan", ".NaN", ".NAN"), float("nan"))}
_ESC = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r",
        "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\", "N": _NEL, "_": "\xa0", "L": _LS, "P": _PS}
_HEX_WIDTH = {"x": 2, "u": 4, "U": 8}
_BAD_START = {"&": "anchors", "*": "aliases", "!": "tags", "|": "block scalar here", ">": "block scalar here",
              "%": "directives", "@": "reserved indicator", "`": "reserved indicator", ",": "flow indicator here",
              "]": "flow indicator here", "}": "flow indicator here"}
_PLAIN_MAX = 1024  # dump quotes longer strings (no plain-safety probe on huge text)


def _strip_comment(s: str) -> str:
    """``s`` without its ``#`` comment. As in PyYAML, a quote opens a quoted scalar only where a scalar starts
    (line start, after ``- ``, ``? ``, ``: `` or, inside ``[...]`` / ``{...}``, after ``[``, ``{``, ``,``)."""
    if "#" not in s:
        return s
    q, start, flow, i, n = None, True, 0, 0, len(s)
    while i < n:
        c = s[i]
        m = (_RUNS[q] if q else _ORDINARY).match(s, i)
        if m:
            i, start = m.end(), bool(q) and start
            continue
        if q:
            if c == "\\" or (c == "'" and s[i + 1:i + 2] == "'"):
                i += 1
            elif c == q:
                q, start = None, False
        elif c == "#" and (i == 0 or s[i - 1] in " \t"):
            return s[:i]
        elif c in " \t":
            pass
        elif c in "'\"" and start:
            q = c
        elif c in "[{" and (start or flow):
            flow, start = flow + 1, True
        elif c in ",]}" and flow:
            flow, start = flow - (c != ","), c == ","
        else:  # "-", "?" or ":" followed by a space starts a scalar; anything else is inside one
            start = c in "-?:" and s[i + 1:i + 2] in ("", " ", "\t") and (c == ":" or start)
        i += 1
    return s


def _escape(s: str, i: int, no: int) -> tuple[str, int]:
    e = s[i + 1:i + 2]
    if e in _HEX_WIDTH:
        w = _HEX_WIDTH[e]
        hexs = s[i + 2:i + 2 + w]
        if len(hexs) == w and all(c in "0123456789abcdefABCDEF" for c in hexs) and int(hexs, 16) <= 0x10FFFF:
            return chr(int(hexs, 16)), i + 2 + w
    elif e in _ESC:
        return _ESC[e], i + 2
    raise YAMLError("bad escape in double-quoted string", no)


def _quoted(s: str, i: int, no: int) -> tuple[str, int]:
    q, out, i = s[i], [], i + 1
    while i < len(s):
        m = _RUNS[q].match(s, i)  # left over: the quote, or a backslash in double quotes
        if m:
            out.append(m.group())
            i = m.end()
        elif s[i] == "\\":
            ch, i = _escape(s, i, no)
            out.append(ch)
        elif q == "'" and s.startswith("''", i):
            out.append("'")
            i += 2
        else:
            return "".join(out), i + 1
    raise YAMLError("unterminated quoted string (multi-line quoted scalars are not supported)", no)


def _plain(t: str) -> Any:
    if t in _CONSTANTS or t[:1] not in "0123456789+-.":  # cheap exit for words
        return _CONSTANTS.get(t, t)
    try:
        for rx, base in _INTS:
            if rx.match(t):
                return int(t.replace("_", ""), base)
        if _FLOAT.match(t):
            return float(t.replace("_", ""))
    except ValueError:  # e.g. more digits than int() accepts: keep the text
        return t
    return t


def _check_key(k: Any, no: int) -> Any:
    if isinstance(k, int) and abs(k) >= sys.hash_info.modulus:  # such keys can share one hash: quadratic dict
        raise YAMLError("integer key too large", no)
    return k


def _check_start(t: str, no: int) -> None:
    if t and t[0] in _BAD_START:
        raise YAMLError(f"unsupported YAML feature: {_BAD_START[t[0]]}", no)


def _skip(s: str, i: int) -> int:
    return _SPACES.match(s, i).end()  # type: ignore[union-attr]  # " *" always matches


def _flow_entry(s: str, i: int, no: int, depth: int, acc: list[Any] | dict[Any, Any]) -> int:
    if isinstance(acc, list):
        item, i = _flow(s, i, no, depth - 1)
        acc.append(item)
        return i
    key, i = _flow(s, i, no, depth - 1, True)
    if isinstance(key, (list, dict)):
        raise YAMLError("unsupported YAML feature: flow keys", no)
    _check_key(key, no)
    i = _skip(s, i)
    if i >= len(s) or s[i] != ":":
        raise YAMLError("flow mapping entry needs 'key: value'", no)
    i = _skip(s, i + 1)
    acc[key], i = (None, i) if i < len(s) and s[i] in ",}" else _flow(s, i, no, depth - 1)
    return i


def _flow(s: str, i: int, no: int, depth: int, in_key: bool = False) -> tuple[Any, int]:
    if depth < 0:
        raise YAMLError(_TOO_DEEP, no)
    i = _skip(s, i)
    if i >= len(s):
        raise YAMLError(_UNTERMINATED, no)
    if s[i] in "[{":
        close = "]" if s[i] == "[" else "}"
        acc: list[Any] | dict[Any, Any] = [] if s[i] == "[" else {}
        i = _skip(s, i + 1)
        while i < len(s) and s[i] != close:
            i = _skip(s, _flow_entry(s, i, no, depth, acc))
            if i < len(s) and s[i] == ",":
                i = _skip(s, i + 1)
            elif i < len(s) and s[i] != close:
                raise YAMLError("expected ',' or closing bracket in flow collection", no)
        if i >= len(s):
            raise YAMLError(_UNTERMINATED, no)
        return acc, i + 1
    if s[i] in "\"'":
        return _quoted(s, i, no)
    _check_start(s[i], no)
    j = _FLOW_PLAIN[in_key].match(s, i).end()  # type: ignore[union-attr]  # "*" always matches
    text = s[i:j].strip()
    if not text:
        raise YAMLError("empty flow item", no)
    if not in_key and _KEY_COLON.search(text):
        raise YAMLError("unsupported flow syntax", no)
    return _plain(text), j


def _value(rest: str, ln: _Line, depth: int) -> Any:
    if ln.block is not None and _BLOCK_HEAD.match(rest):
        return ln.block
    _check_start(rest, ln.no)
    if rest in ("-", "?") or rest.startswith(("- ", "? ")):
        raise YAMLError("a sequence entry or complex key is not allowed here", ln.no)
    if rest[0] in "\"'[{":
        v, end = _quoted(rest, 0, ln.no) if rest[0] in "\"'" else _flow(rest, 0, ln.no, depth)
        if rest[end:].strip():
            raise YAMLError("unexpected text after " + ("quoted string" if rest[0] in "\"'" else "flow collection"),
                            ln.no)
        return v
    if _KEY_COLON.search(rest):
        raise YAMLError("mapping values are not allowed here", ln.no)
    return _plain(rest)


def _split_key(content: str, no: int) -> tuple[Any, str]:
    if content[0] in "\"'":
        k, end = _quoted(content, 0, no)
        rest = content[end:].lstrip()
        if not rest.startswith(":") or (len(rest) > 1 and rest[1] != " "):
            raise YAMLError("expected 'key: value'", no)
        return k, rest[1:].strip()
    m = _KEY_COLON.search(content)
    if not m:
        raise YAMLError("expected 'key: value'", no)
    ktxt = content[: m.start()].rstrip()
    if ktxt.startswith("? ") or ktxt == "?":
        raise YAMLError("unsupported YAML feature: complex keys", no)
    _check_start(ktxt, no)
    if ktxt[:1] in "[{":
        raise YAMLError("unsupported YAML feature: flow keys", no)
    return _plain(ktxt), content[m.end():].strip()


def _key_rest(content: str) -> str | None:
    """The text after ``key:`` when ``content`` is a ``key: ...`` line, else None."""
    try:
        return None if content[0] in "[{" else _split_key(content, 0)[1]
    except YAMLError:
        return None


class _Parser:
    def __init__(self, lines: list[_Line]) -> None:
        self.lines = lines
        self.pos = 0

    def block(self, indent: int, depth: int) -> Any:
        ln = self.lines[self.pos]
        if depth < 0:
            raise YAMLError(_TOO_DEEP, ln.no)
        if _is_dash(ln.content):
            return self.seq(indent, depth)
        if ln.content.startswith("? "):
            raise YAMLError("unsupported YAML feature: complex keys", ln.no)
        if _key_rest(ln.content) is not None:
            return self.mapping(indent, depth)
        self.pos += 1
        return _value(ln.content, ln, depth)

    def seq(self, indent: int, depth: int) -> list[Any]:
        items: list[Any] = []
        while self.lines[self.pos].indent == indent and _is_dash(self.lines[self.pos].content):
            ln = self.lines[self.pos]
            rest = ln.content[1:]
            body = rest.lstrip(" ")
            if not body:
                self.pos += 1
                if self.lines[self.pos].indent > indent:
                    items.append(self.block(self.lines[self.pos].indent, depth - 1))
                else:
                    items.append(None)
            elif _is_dash(body) or _key_rest(body) is not None or body.startswith("? "):
                off = indent + 1 + len(rest) - len(body)
                self.lines[self.pos] = _Line(off, body, ln.no, ln.block)
                items.append(self.block(off, depth - 1))
            else:
                items.append(_value(body, ln, depth - 1))
                self.pos += 1
        self.no_deeper(indent)
        return items

    def mapping(self, indent: int, depth: int) -> dict[Any, Any]:
        out: dict[Any, Any] = {}
        while self.lines[self.pos].indent == indent:
            ln = self.lines[self.pos]
            if _is_dash(ln.content):
                raise YAMLError("unexpected sequence item in mapping", ln.no)
            key, rest = _split_key(ln.content, ln.no)
            self.pos, key = self.pos + 1, _check_key(key, ln.no)
            if rest:
                out[key] = _value(rest, ln, depth - 1)
            elif self.lines[self.pos].indent > indent:
                out[key] = self.block(self.lines[self.pos].indent, depth - 1)
            elif self.lines[self.pos].indent == indent and _is_dash(self.lines[self.pos].content):
                out[key] = self.seq(indent, depth - 1)
            else:
                out[key] = None
        self.no_deeper(indent)
        return out

    def no_deeper(self, indent: int) -> None:
        if self.lines[self.pos].indent > indent:
            raise YAMLError("unexpected indentation", self.lines[self.pos].no)


def _block_owner(indent: int, content: str, max_depth: int) -> int | None:
    """Column of the node that owns a block scalar whose header ends ``content``; None when there is none."""
    j = 0
    for _ in range(max_depth + 1):  # more leading dashes than that: the parser refuses the line anyway
        if not content.startswith("- ", j):
            break
        k = _SPACES.match(content, j + 1).end()  # type: ignore[union-attr]
        if _BLOCK_HEAD.match(content, k):
            return indent + j  # "- |": the sequence at the dash owns it
        j = k
    else:
        return None
    if _BLOCK_HEAD.match(content, j):
        return indent + j - 1  # a bare "|" line
    rest = _key_rest(content[j:])
    return indent + j if rest is not None and _BLOCK_HEAD.match(rest) else None


def _fold(lines: list[str], folded: bool) -> tuple[str, str]:
    """Join block-scalar lines (indentation removed, "" = empty line) as PyYAML does: (body, trailing breaks)."""
    out: list[str] = []
    prev = -1  # index of the previous content line
    for i, line in enumerate(lines):
        if not line:
            continue
        breaks = i - prev - 1
        if prev >= 0 and folded and lines[prev][0] not in " \t" and line[0] not in " \t":
            out.append("\n" * breaks if breaks else " ")  # one break between two normal lines folds to a space
        else:
            out.append("\n" * (breaks + (prev >= 0)))
        out.append(line)
        prev = i
    return "".join(out), "\n" * (len(lines) - prev - 1)


def _block_scalar(raw: list[str], start: int, owner: int, header: str, last_break: bool) -> tuple[str, int]:
    """The block scalar after its header line raw[start - 1]: (value, next index); last_break: text ends in \\n."""
    min_indent = max(owner + 1, 1)  # right of the owning node, never column 0 (as in PyYAML)
    i, lines, indent = start, [], None
    while i < len(raw):
        stripped = raw[i].lstrip(" ")
        lead = len(raw[i]) - len(stripped)
        if not stripped:
            lines.append(raw[i][indent:] if indent is not None and lead > indent else "")
        elif lead < (min_indent if indent is None else indent):
            break
        else:
            indent = lead if indent is None else indent
            lines.append(raw[i][indent:])
        i += 1
    body, trail = _fold(lines, header[0] == ">")
    chomp = header[1:2]
    if chomp == "-" or (not body and chomp != "+"):
        return body, i
    value = body + ("\n" if body else "") + (trail if chomp == "+" else "")
    if i == len(raw) and not last_break and value.endswith("\n") and (chomp == "+" or not trail):
        value = value[:-1]
    return value, i


def _tokenize(text: str, max_depth: int) -> list[_Line]:
    raw = text.lstrip(_BOM).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    last_break = raw[-1] == ""
    raw = raw[:-1] if last_break else raw
    lines: list[_Line] = []
    started = False
    no = 0
    while no < len(raw):
        line_no = no + 1
        stripped = _strip_comment(raw[no]).rstrip()
        content = stripped.strip()
        no += 1
        if not content:
            continue
        lead = stripped[: len(stripped) - len(stripped.lstrip(" \t"))]
        if "\t" in lead:
            raise YAMLError("tab character in indentation", line_no)
        first, started = not started, True
        if content == "---" and first:
            continue
        if content in ("---", "...") or content.startswith(("--- ", "... ")):
            raise YAMLError("multiple documents / document markers are not supported", line_no)
        if content[-1] in "123456789-+" and _BLOCK_INDICATOR.search(content):
            raise YAMLError("unsupported YAML feature: block scalar indentation indicator", line_no)
        owner = _block_owner(len(lead), content, max_depth) if content[-1] in "|>-+" else None
        block, no = (None, no) if owner is None else _block_scalar(raw, no, owner, content.split()[-1], last_break)
        lines.append(_Line(len(lead), content, line_no, block))
    return lines


def load(text: str, *, max_chars: int = MAX_CHARS, max_depth: int = MAX_DEPTH) -> Any:
    """Parse a YAML-subset document into dicts, lists and scalars (None for an empty document). ``YAMLError``
    (with ``.line``) for unsupported, malformed, too large or too deep input; ``TypeError`` for a non-str."""
    if not isinstance(text, str):
        raise TypeError("load() takes str; decode bytes first (UTF-8)")
    if len(text) > max_chars:
        raise YAMLError(f"document larger than {max_chars} characters")
    bad = _UNSAFE.search(text)
    if bad:
        raise YAMLError(f"character U+{ord(bad.group()):04X} is not allowed (write it as an escape)",
                        text.count("\n", 0, bad.start()) + 1)
    lines = _tokenize(text, max_depth)
    if not lines:
        return None
    p = _Parser([*lines, _Line(-1, "", 0)])  # the sentinel matches no indentation
    try:
        result = p.block(lines[0].indent, max_depth)
    except RecursionError:
        raise YAMLError(_TOO_DEEP) from None
    if p.pos < len(lines):
        raise YAMLError("unexpected content", p.lines[p.pos].no)
    return result


# plain only when it starts with a letter, "_" or "/": a leading digit could be a YAML 1.1 date, time or
# sexagesimal number for PyYAML even where this reader sees a string
_PLAIN = re.compile(r"[A-Za-z_/][A-Za-z0-9_ ./:@+()=,-]*\Z")


def _float(x: float) -> str:
    if not math.isfinite(x):
        return ".nan" if math.isnan(x) else (".inf" if x > 0 else "-.inf")
    mant, e, exp = repr(float(x)).partition("e")  # YAML 1.1 (PyYAML) wants a dot and an exponent sign: 1.0e+20
    return f"{mant if '.' in mant else mant + '.0'}e{exp if exp[0] in '+-' else '+' + exp}" if e else mant


def _str(s: str) -> str:
    if (len(s) <= _PLAIN_MAX and _PLAIN.match(s) and ": " not in s and " #" not in s and not s.endswith((":", " "))
            and not s.startswith("- ") and load(f"k: {s}") == {"k": s}):
        return s
    return _UNSAFE.sub(lambda m: "\\u%04x" % ord(m.group()) if ord(m.group()) < 0x10000
                       else "\\U%08x" % ord(m.group()), json.dumps(s, ensure_ascii=False))


def _scalar(v: Any) -> str:
    if v is None or isinstance(v, bool):
        return {None: "null", True: "true", False: "false"}[v]
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return _float(v)
    if isinstance(v, str):
        return _str(v)
    if isinstance(v, (list, tuple, dict)) and not v:
        return "{}" if isinstance(v, dict) else "[]"
    raise TypeError(f"cannot write {type(v).__name__} as YAML")


def _emit(obj: Any, ind: int, out: list[str], depth: int) -> None:
    if depth < 0:
        raise YAMLError("object nested too deeply (or circular)")
    sp = " " * ind
    if isinstance(obj, dict) and obj:
        for k, v in obj.items():
            if isinstance(v, (dict, list, tuple)) and v:
                out.append(f"{sp}{_scalar(k)}:")
                _emit(v, ind + 2, out, depth - 1)
            else:
                out.append(f"{sp}{_scalar(k)}: {_scalar(v)}")
    elif isinstance(obj, (list, tuple)) and obj:
        for item in obj:
            if isinstance(item, (dict, list, tuple)) and item:
                first = len(out)
                _emit(item, ind + 2, out, depth - 1)
                out[first] = sp + "- " + out[first][ind + 2:]
            else:
                out.append(f"{sp}- {_scalar(item)}")
    else:
        out.append(sp + _scalar(obj))


def dump(obj: Any, *, comments: Iterable[str] = (), max_depth: int = MAX_DEPTH) -> str:
    """``obj`` (dicts, lists / tuples, str, int, float, bool, None) as block YAML, ``comments`` as ``#`` lines on
    top. ``TypeError`` for other types; ``YAMLError`` when deeper than ``max_depth`` (or circular)."""
    out = [("# " + _UNSAFE.sub("?", part)).rstrip() for c in comments for part in (str(c).splitlines() or [""])]
    _emit(obj, 0, out, max_depth)
    return "\n".join(out) + "\n"
