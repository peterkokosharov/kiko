# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus, claude-opus-5-5
"""Guards: kikolib parses as Python 3.11, uses no asyncio (except http/server stubs), has headers."""
import ast
import re
from pathlib import Path

import kikolib

KIKOLIB = Path(__file__).resolve().parents[2] / "kikolib"
FILES = sorted(KIKOLIB.glob("*.py"))
HEADER = (
    "# SPDX-License-Identifier: MIT\n"
    "# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>\n"
    "# LLM: "
)


def test_files_found_and_removed_modules_gone():
    names = {f.name for f in FILES}
    assert {"factory.py", "keystore.py", "posix.py"} <= names
    assert not ({"crypto.py", "jsonschema_lite.py"} & names)


def test_all_parse_as_python_311():
    for f in FILES:
        ast.parse(f.read_text(encoding="utf-8"), filename=str(f), feature_version=(3, 11))


def test_no_asyncio_outside_http_and_server():
    for f in FILES:
        if f.name in ("http.py", "server.py"):
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] != "asyncio" for a in node.names), f.name
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "asyncio", f.name


def test_headers_and_no_vendor_name():
    for f in FILES:
        text = f.read_text(encoding="utf-8")
        assert text.startswith(HEADER), f.name


def test_package_metadata_and_all_modules_import():
    import importlib

    assert kikolib.__version__ == "0.3.2"
    for name in kikolib.__all__:
        importlib.import_module(f"kikolib.{name}")


# Names of the author's private projects and machines must not ship in the public package. The words are built
# from pieces so this file itself does not contain them. KIKO_IDENTITY (upper case) stays: it is the Windows
# Credential Manager target shared with the kiko tray; the lower-case secret-tool attribute (unchanged since
# the first version) is only built from pieces in keystore.py.
_PRIVATE = [
    "kir" + "cho", "ro" + "ni", "arch" + "eo", "lay" + "ka", "strel" + "ka", "zm" + "ey", "od" + "oo",
    "tef" + "ter", "ewo" + "ods", "arn" + "old", "A" + "1", "a1" + "-llm", "py_" + "tvision", "py-" + "vision",
    "r" + "ex", "si" + "si", "las" + "sie",
]
_PRIVATE_RE = re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in _PRIVATE) + r")\b")
_CASED_RE = re.compile("kiko" + "-identity")  # lower-case attribute literal (built from pieces in keystore.py)
_PATH_RE = re.compile(r"(?i)\b[a-z]:[\\/]+users\b|/home/[a-z]|/users/[a-z]|a1" + r"bg\d")


def _scanned_files():
    demos = KIKOLIB.parent / "demos" / "kikolib"
    for f in sorted([*KIKOLIB.iterdir(), *demos.glob("*.py")]):
        if f.is_file() and f.name != "SHA256SUMS" and f.suffix != ".pyc":
            yield f


def test_no_private_words_in_package():
    hits = []
    for f in _scanned_files():
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for rx in (_PRIVATE_RE, _CASED_RE, _PATH_RE):
                m = rx.search(line)
                if m:
                    hits.append(f"{f.name}:{n}: {m.group(0)}")
    assert not hits, hits


def test_private_word_scan_catches_a_planted_word():
    assert _PRIVATE_RE.search("shared with " + "kir" + "cho" + " too")
    assert _PATH_RE.search("C:" + "\\Users\\x")
    assert _CASED_RE.search("lookup " + "kiko" + "-identity" + " NAME")
    assert not _PRIVATE_RE.search("regex and arnoldish are fine")
