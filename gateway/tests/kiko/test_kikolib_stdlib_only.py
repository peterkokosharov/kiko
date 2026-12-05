# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
"""
Guard: kikolib must depend on the Python standard library only.

Tests:
  S1 — every top-level import in kikolib/*.py is stdlib (or kikolib itself)
  S2 — the one optional exception: kernel_impl.py may import the native kernel wrapper "kikokernel", only
       lazily inside a function (never at module level), so kikolib still imports without it.
       (rust/lib-kit kit file; changed only with Opus review.)
"""
import ast
import sys
from pathlib import Path

KIKOLIB = Path(__file__).resolve().parents[2] / "kikolib"
OPTIONAL = {"kikokernel": "kernel_impl.py"}  # optional module -> the only file allowed to import it (lazily)


def _top_level_modules(path: Path) -> set:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                mods.add(node.module.split(".")[0])
    return mods


def test_kikolib_imports_stdlib_only():
    files = sorted(f for f in KIKOLIB.rglob("*.py") if "__pycache__" not in f.parts)
    assert files, "no kikolib/*.py found"
    allowed = set(sys.stdlib_module_names) | {"kikolib"}
    bad = {
        str(f.relative_to(KIKOLIB)): sorted(
            m for m in _top_level_modules(f) if m not in allowed and OPTIONAL.get(m) != f.name
        )
        for f in files
    }
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, f"non-stdlib imports in kikolib: {bad}"


def test_webui_imports_stdlib_only():
    files = sorted((KIKOLIB.parent.parent / "web").glob("*.py"))
    assert files, "no web/*.py found"
    allowed = set(sys.stdlib_module_names) | {"kikolib", "kiko_lite"}
    bad = {f.name: sorted(m for m in _top_level_modules(f) if m not in allowed) for f in files}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, f"non-stdlib imports in web: {bad}"


def test_optional_kernel_import_is_lazy():
    for module, name in OPTIONAL.items():
        path = KIKOLIB / name
        if not path.is_file():
            continue  # not written yet (rust/lib-kit STEPS S06)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:  # module level only; imports inside functions are fine
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else                 [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.split(".")[0] == module for n in names), f"{name}: module-level import of {module}"
