# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
# AI models: claude-opus-5-5
"""kiko_lite and kiko_runtime_lib (kiko-lite serve is assembled from it) must stay stdlib + kikolib + kiko_lite +
kiko_runtime_lib only (never litellm) and parse on Python 3.11."""
import ast
import sys
from pathlib import Path

GW = Path(__file__).resolve().parents[2]
ROOT = GW / "kiko_lite"
# kiko_runtime_lib is missing in an old unpacked zip; then only kiko_lite is checked
FILES = sorted(ROOT.rglob("*.py")) + sorted((GW / "kiko_runtime_lib").rglob("*.py"))


def test_files_exist():
    assert FILES


def test_parse_py311():
    for f in FILES:
        ast.parse(f.read_text(encoding="utf-8"), filename=str(f), feature_version=(3, 11))


def test_imports_allowed():
    allowed = set(sys.stdlib_module_names) | {"kikolib", "kiko_lite", "kiko_runtime_lib"}
    for f in FILES:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                mods = [node.module or ""]
            for m in mods:
                assert m.split(".")[0] in allowed, f"{f}: forbidden import {m}"
