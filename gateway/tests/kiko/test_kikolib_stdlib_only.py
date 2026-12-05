# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Anthropic Opus
# AI models: claude-opus-5-5
"""
Guard: kikolib must depend on the Python standard library only.

Tests:
  S1 — every top-level import in kikolib/*.py is stdlib (or kikolib itself)
  S2 — the one optional exception: kernel_impl.py may import the native kernel wrapper "kikokernel", only
       lazily inside a function, so kikolib still imports without it. Import-time code is checked everywhere it
       can hide: module level and inside try:/except/if/with/for/while/class bodies, decorators and default
       arguments; also __import__("kikokernel") / importlib.import_module("kikokernel").
  S3 — no other kikolib file names "kikokernel" at all (no dynamic import that S1 cannot see).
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


_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_DYNAMIC = {"__import__", "import_module"}


def _import_time_nodes(node):
    """Every node that runs when the module is imported: function and lambda bodies are not entered (they run only
    when called), but their decorators and default values are."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _FUNCS):
            args = child.args
            extra = list(getattr(child, "decorator_list", [])) + list(args.defaults)
            extra += [d for d in args.kw_defaults if d is not None]
            for e in extra:
                yield e
                yield from _import_time_nodes(e)
            continue
        yield child
        yield from _import_time_nodes(child)


def _imported_names(node) -> list:
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom):
        return [node.module or ""]
    if isinstance(node, ast.Call):
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
        if name in _DYNAMIC and node.args and isinstance(node.args[0], ast.Constant):
            return [str(node.args[0].value)]
    return []


def test_optional_kernel_import_is_lazy():
    for module, name in OPTIONAL.items():
        path = KIKOLIB / name
        if not path.is_file():
            continue  # not written yet (rust/lib-kit STEPS S08)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in _import_time_nodes(tree):
            names = _imported_names(node)
            where = f"{name}:{getattr(node, 'lineno', '?')}"
            assert not any(n.split(".")[0] == module for n in names), \
                f"{where}: import of {module} at import time (must be inside a function)"


def test_optional_module_named_only_in_its_file():
    for module, name in OPTIONAL.items():
        for f in sorted(KIKOLIB.rglob("*.py")):
            if "__pycache__" in f.parts or f.name == name:
                continue
            assert module not in f.read_text(encoding="utf-8"), f"{f.name} names {module} (only {name} may)"


def test_lazy_check_catches_hidden_imports():
    """The checker itself: imports hidden in try:/if/class/decorators are caught, imports in functions are not."""
    bad = [
        ["try:", "    import kikokernel", "except ImportError:", "    pass"],
        ["import sys", "if sys.platform != 'win32':", "    from kikokernel import load"],
        ["class K:", "    import kikokernel as k"],
        ["import importlib", "K = importlib.import_module('kikokernel')"],
        ["def f(m=__import__('kikokernel')):", "    return m"],
    ]
    good = ["def load():", "    try:", "        import kikokernel", "    except ImportError:", "        return None",
            "    return kikokernel"]
    bad = ["\n".join(lines) + "\n" for lines in bad]
    good = "\n".join(good) + "\n"
    for src in bad:
        names = [n for node in _import_time_nodes(ast.parse(src)) for n in _imported_names(node)]
        assert "kikokernel" in [n.split(".")[0] for n in names], src
    names = [n for node in _import_time_nodes(ast.parse(good)) for n in _imported_names(node)]
    assert "kikokernel" not in names
