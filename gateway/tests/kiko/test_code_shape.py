# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""Code-shape guard for kiko's production Python code (not tests, not vendored code).

Rules (the owner's code-shape rules):
  * every file has at most MAX_FILE_LINES lines;
  * every function/method body spans at most MAX_FUNC_LINES lines (def line to last line, decorators excluded);
  * every function takes at most MAX_PARAMS parameters (self/cls not counted; *args and **kwargs count 1 each).

Existing violations are listed in ALLOWED with their current value.  The test fails when
  * a new violation appears (not in ALLOWED), or
  * a listed entry grew past its recorded value, or
  * a listed entry is stale: it no longer violates, or it shrank (lower the number / delete the line),
so the list can only shrink.  Keys: "path" (file length), "path::Qual.name" (function length),
"path::Qual.name()" (parameter count).  Run this file directly to print the current table.
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MAX_FILE_LINES = 500
MAX_FUNC_LINES = 60
MAX_PARAMS = 7

# production code roots (relative to the repository root)
SCOPE = ("gateway/kiko_lite", "gateway/kiko_runtime_lib", "gateway/kikolib", "spy", "tools", "tray/tk")
SKIP_PARTS = {"tests", "__pycache__", "vendor", "third_party"}

ALLOWED = {
    "gateway/kiko_lite/app.py": 1289,
    "gateway/kiko_lite/app.py::_Gateway.__init__()": 13,
    "gateway/kiko_lite/app.py::_Gateway._stream": 187,
    "gateway/kiko_lite/app.py::build_app()": 13,
    "gateway/kiko_lite/backends.py::normalise": 136,
    "gateway/kiko_lite/catalog_xml.py": 630,
    "gateway/kiko_lite/catalog_xml.py::_parse_model": 144,
    "gateway/kiko_lite/catalog_xml.py::run_import": 79,
    "gateway/kiko_lite/chat_front.py::convert_request": 75,
    "gateway/kiko_lite/cli.py": 1149,
    "gateway/kiko_lite/cli.py::build_parser": 145,
    "gateway/kiko_lite/cli.py::build_plan": 75,
    "gateway/kiko_lite/cli.py::cmd_doctor": 87,
    "gateway/kiko_lite/cli.py::cmd_import": 75,
    "gateway/kiko_lite/db.py": 1449,
    "gateway/kiko_lite/db.py::Database._assign_backend": 78,
    "gateway/kiko_lite/db.py::Database._migrate": 77,
    "gateway/kiko_lite/db.py::Database._upsert_in": 93,
    "gateway/kiko_lite/db.py::Database._upsert_in()": 23,
    "gateway/kiko_lite/db.py::Database.add_billing()": 11,
    "gateway/kiko_lite/db.py::Database.create_model()": 9,
    "gateway/kiko_lite/db.py::Database.update_model": 70,
    "gateway/kiko_lite/doctor.py::report": 136,
    "gateway/kiko_lite/exchange.py": 744,
    "gateway/kiko_lite/exchange.py::export_litellm": 64,
    "gateway/kiko_lite/exchange.py::parse_litellm": 97,
    "gateway/kiko_lite/management.py": 760,
    "gateway/kiko_lite/management.py::install()": 8,
    "gateway/kiko_lite/providers/openai_compat.py": 670,
    "gateway/kiko_lite/providers/openai_compat.py::to_openai": 64,
    "gateway/kiko_lite/resolver.py": 845,
    "gateway/kiko_lite/resolver.py::map_row": 66,
    "gateway/kiko_lite/responses_front.py::convert_request": 82,
    "gateway/kiko_lite/toolshim.py::extract": 62,
    "gateway/kiko_runtime_lib/backend.py::BackendProcess.__init__()": 11,
    "gateway/kiko_runtime_lib/gateway.py::Gateway.from_config()": 8,
    "gateway/kiko_runtime_lib/server.py": 522,
    "gateway/kiko_runtime_lib/supervisor.py::BackendSupervisor.__init__()": 8,
    "gateway/kikolib/config.py": 536,
    "gateway/kikolib/server.py": 775,
    "gateway/kikolib/server.py::serve": 63,
    "gateway/kikolib/server.py::serve()": 8,
    "gateway/kikolib/websocket.py": 540,
    "gateway/kikolib/websocket.py::upgrade()": 10,
    "gateway/kikolib/winhttp.py": 537,
    "gateway/kikolib/winhttp.py::WinHttpBackend._exchange()": 13,
    "tools/run_tests.py::main": 65,
    "tools/win/uninstall.py::uninstall": 101,
    "tray/tk/app.py": 557,
    "tray/tk/app.py::App.__init__": 71,
    "tray/tk/checkdrop.py::CheckDrop.__init__()": 8,
}


def production_files():
    for top in SCOPE:
        for p in sorted((ROOT / top).rglob("*.py")):
            rel = p.relative_to(ROOT)
            if SKIP_PARTS.intersection(rel.parts):
                continue
            yield rel.as_posix(), p


def _param_count(fn, in_class):
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args]
    n = len(names) + len(a.kwonlyargs) + (1 if a.vararg else 0) + (1 if a.kwarg else 0)
    is_static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in fn.decorator_list)
    if in_class and not is_static and names and names[0] in ("self", "cls"):
        n -= 1
    return n


def _walk(node, prefix, in_class, out):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qual = prefix + child.name
            out.append((qual, child.end_lineno - child.lineno + 1, _param_count(child, in_class)))
            _walk(child, qual + ".", False, out)
        elif isinstance(child, ast.ClassDef):
            _walk(child, prefix + child.name + ".", True, out)
        else:
            _walk(child, prefix, in_class, out)


def measure():
    """{key: value} of every current violation."""
    found = {}
    for rel, path in production_files():
        text = path.read_text(encoding="utf-8")
        lines = len(text.splitlines())
        if lines > MAX_FILE_LINES:
            found[rel] = lines
        funcs = []
        _walk(ast.parse(text, filename=rel), "", False, funcs)
        seen = {}
        for qual, length, params in funcs:
            seen[qual] = seen.get(qual, 0) + 1
            if seen[qual] > 1:           # same name defined twice (e.g. platform branches): number it
                qual = "%s#%d" % (qual, seen[qual])
            if length > MAX_FUNC_LINES:
                found["%s::%s" % (rel, qual)] = length
            if params > MAX_PARAMS:
                found["%s::%s()" % (rel, qual)] = params
    return found


def problems(found, allowed):
    out = []
    for key, value in sorted(found.items()):
        if key not in allowed:
            out.append("new violation: %s = %d" % (key, value))
        elif value > allowed[key]:
            out.append("grew: %s = %d (allowed %d)" % (key, value, allowed[key]))
        elif value < allowed[key]:
            out.append("shrank, lower ALLOWED: %s = %d (allowed %d)" % (key, value, allowed[key]))
    for key in sorted(set(allowed) - set(found)):
        out.append("stale ALLOWED entry (no longer a violation, delete it): %s" % key)
    return out


def test_scope_exists():
    assert all((ROOT / top).is_dir() for top in SCOPE)
    assert sum(1 for _ in production_files()) > 50


def test_code_shape():
    bad = problems(measure(), ALLOWED)
    assert not bad, "code-shape rules (file <= %d lines, function <= %d lines, <= %d params):\n  %s" % (
        MAX_FILE_LINES, MAX_FUNC_LINES, MAX_PARAMS, "\n  ".join(bad))


def test_problems_logic():
    assert problems({"a": 5}, {"a": 5}) == []
    assert problems({"a": 6}, {"a": 5})[0].startswith("grew")
    assert problems({"a": 4}, {"a": 5})[0].startswith("shrank")
    assert problems({}, {"a": 5})[0].startswith("stale")
    assert problems({"b": 1}, {})[0].startswith("new")


if __name__ == "__main__":
    for k, v in sorted(measure().items()):
        print('    "%s": %d,' % (k, v))
    sys.exit(0)
