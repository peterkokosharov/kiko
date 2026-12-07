# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: DeepSeek V4.1 Flash
"""No-thread gate for kiko's production Python code (plan step T0.1).

Rule: production modules must not create threads or thread pools. Concurrency in the gateway comes
from processes (`fork`), so one broken request cannot take down the whole application.

Banned constructs:
  * `threading.Thread` (call or subclass)
  * `threading.Timer`
  * `concurrent.futures` (any import or use; `ThreadPoolExecutor` is the usual offender)
  * `multiprocessing.Queue`
  * `asyncio` (any import)

Existing offenders are listed in ALLOWED with their current occurrence count and the step that
removes them. The list can only shrink: the test fails when
  * a new offender appears (not in ALLOWED), or
  * a listed entry grew past its recorded count, or
  * a listed entry is stale: it no longer appears, or it shrank (lower the number / delete the line).
Keys are `path::symbol` (no line numbers: they rot). Run this file directly to print the current table.

Windows is the documented exception: `kikolib/winhttp.py` keeps its `threading.Timer` and the Windows
server path keeps its threads by design (plan step T7.1). Those entries stay in ALLOWED until the
Windows code is removed.
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCOPE = ("gateway/kikolib", "gateway/kiko_lite", "gateway/kiko_runtime_lib", "web", "spy")
SKIP_PARTS = {"tests", "__pycache__", "vendor", "third_party"}

# import-level bans: the symbol reported is the module name
BANNED_IMPORTS = {
    "asyncio": "asyncio",
    "concurrent.futures": "concurrent.futures",
    "_thread": "_thread",
}

# call/subclass-level bans: the symbol reported is the dotted name
BANNED_CALLS = {
    "threading.Thread": "threading.Thread",
    "threading.Timer": "threading.Timer",
    "multiprocessing.Queue": "multiprocessing.Queue",
    "_thread.start_new_thread": "_thread.start_new_thread",
}

# path::symbol -> (count, reason, removal step)
ALLOWED = {
    "gateway/kikolib/logs.py::threading.Thread": (
        1, "log pruner timer", "T3.3"),
    "gateway/kikolib/server.py::threading.Thread": (
        6, "ThreadingHTTPServer, 503 linger, start, takeover stop, watchdog, RSS", "T1.1-T1.4"),
    "gateway/kikolib/winhttp.py::threading.Timer": (
        1, "per-call deadline timer (Windows legacy)", "T7.1 (permanent)"),
    "gateway/kiko_lite/app.py::threading.Thread": (
        1, "upstream stream worker", "T2.1"),
    "gateway/kiko_lite/doctor.py::concurrent.futures": (
        2, "ThreadPoolExecutor (import + use)", "T3.5"),
    "gateway/kiko_lite/health.py::threading.Thread": (
        1, "health probe", "T3.2"),
    "gateway/kiko_lite/ui.py::threading.Thread": (
        1, "key-name refresh", "T3.4"),
    "gateway/kiko_lite/writers.py::threading.Thread": (
        1, "log writer queue", "T3.1"),
    "gateway/kiko_runtime_lib/server.py::threading.Thread": (
        1, "runtime stop", "T3.7"),
    "gateway/kiko_runtime_lib/supervisor.py::threading.Thread": (
        1, "backend supervisor", "T3.7"),
    "spy/app.py::threading.Thread": (
        2, "log poll and WebSocket sender", "T3.6"),
}

STEP_RE = re.compile(r"^T\d+\.\d+")


def production_files(root: Path = ROOT, scope=SCOPE):
    for top in scope:
        for path in sorted((root / top).rglob("*.py")):
            rel = path.relative_to(root)
            if SKIP_PARTS.intersection(rel.parts):
                continue
            yield rel.as_posix(), path


def _dotted(node):
    """`a.b.c` for an Attribute/Name chain, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _resolve(name: str, aliases: dict) -> str:
    """Expand the first component of `name` through the import alias table."""
    head, _, rest = name.partition(".")
    base = aliases.get(head)
    if base is None:
        return name
    return base + ("." + rest if rest else "")


def _symbol(name: str, aliases: dict):
    full = _resolve(name, aliases)
    if full in BANNED_CALLS:
        return BANNED_CALLS[full]
    if full.startswith("concurrent.futures."):
        return "concurrent.futures"
    return None


def scan_source(source: str, filename: str = "<memory>"):
    """Return sorted unique `(symbol, line)` pairs found in `source`."""
    tree = ast.parse(source, filename=filename)
    aliases = {}
    hits = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                aliases[local] = alias.name if alias.asname else alias.name.split(".")[0]
                for mod, symbol in BANNED_IMPORTS.items():
                    if alias.name == mod or alias.name.startswith(mod + "."):
                        hits.add((symbol, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module:
                continue
            for alias in node.names:
                local = alias.asname or alias.name
                full = node.module + "." + alias.name
                aliases[local] = full
                if full in BANNED_CALLS:
                    hits.add((BANNED_CALLS[full], node.lineno))
                for mod, symbol in BANNED_IMPORTS.items():
                    if node.module == mod or node.module.startswith(mod + "."):
                        hits.add((symbol, node.lineno))
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            symbol = _symbol(name, aliases) if name else None
            if symbol:
                hits.add((symbol, node.lineno))
        elif isinstance(node, ast.ClassDef):
            for base in node.bases:
                name = _dotted(base)
                symbol = _symbol(name, aliases) if name else None
                if symbol:
                    hits.add((symbol, node.lineno))

    return sorted(hits)


def measure(root: Path = ROOT, scope=SCOPE):
    """`path::symbol -> [lines]` for every current offender."""
    found = {}
    for rel, path in production_files(root, scope):
        text = path.read_text(encoding="utf-8")
        for symbol, line in scan_source(text, rel):
            found.setdefault("%s::%s" % (rel, symbol), []).append(line)
    return found


def test_no_new_threads():
    found = measure()
    new = {key: lines for key, lines in found.items() if key not in ALLOWED}
    assert not new, (
        "new thread(s) in production code:\n"
        + "\n".join("  %s at line(s) %s" % (key, sorted(lines)) for key, lines in sorted(new.items()))
        + "\nRemove it, or add it to ALLOWED with a removal step (and update the plan)."
    )


def test_allowlist_is_exact_and_can_only_shrink():
    found = measure()
    problems = []
    for key, (count, reason, step) in sorted(ALLOWED.items()):
        lines = found.get(key)
        if not lines:
            problems.append("%s: stale entry (no longer found) - delete it" % key)
        elif len(lines) != count:
            problems.append(
                "%s: ALLOWED says %d, found %d at line(s) %s - update ALLOWED (%s)"
                % (key, count, len(lines), sorted(lines), step)
            )
        if not reason or not STEP_RE.match(step):
            problems.append("%s: entry needs a reason and a T<phase>.<step> removal step" % key)
    assert not problems, "allowlist drift:\n" + "\n".join("  " + p for p in problems)


DETECTOR_CASES = [
    ("import threading\nthreading.Thread(target=f)\n", "threading.Thread"),
    ("import threading as th\nth.Thread(target=f)\n", "threading.Thread"),
    ("from threading import Thread\nThread(target=f)\n", "threading.Thread"),
    ("from threading import Thread as T\nT(target=f)\n", "threading.Thread"),
    ("import threading\nthreading.Timer(1, f)\n", "threading.Timer"),
    ("from threading import Timer as Tm\nTm(1, f)\n", "threading.Timer"),
    ("from concurrent.futures import ThreadPoolExecutor\n", "concurrent.futures"),
    ("import concurrent.futures\n", "concurrent.futures"),
    ("import asyncio\n", "asyncio"),
    ("from multiprocessing import Queue\nq = Queue()\n", "multiprocessing.Queue"),
    ("import multiprocessing as mp\nmp.Queue()\n", "multiprocessing.Queue"),
    ("class W(threading.Thread):\n    pass\n", "threading.Thread"),
]


def test_detector_catches_each_construct():
    missed = []
    for source, expected in DETECTOR_CASES:
        symbols = {symbol for symbol, _ in scan_source(source)}
        if expected not in symbols:
            missed.append("%s not found in %r (found %s)" % (expected, source, sorted(symbols)))
    assert not missed, "detector misses:\n" + "\n".join("  " + m for m in missed)


def test_detector_allows_locks_events_and_process_pools():
    source = (
        "import threading\n"
        "import queue\n"
        "import multiprocessing\n"
        "lock = threading.Lock()\n"
        "event = threading.Event()\n"
        "me = threading.current_thread()\n"
        "q = queue.Queue()\n"
        "pool = multiprocessing.Pool()\n"
    )
    assert scan_source(source) == []


def test_planted_thread_in_a_tree_is_caught(tmp_path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "mod.py").write_text("import threading\nthreading.Thread(target=f)\n", encoding="utf-8")
    found = measure(tmp_path, ("pkg",))
    assert "pkg/mod.py::threading.Thread" in found
    assert found["pkg/mod.py::threading.Thread"] == [2]


if __name__ == "__main__":
    table = measure()
    width = max((len(k) for k in table), default=0)
    for key, lines in sorted(table.items()):
        print("%-*s  x%d  lines=%s" % (width, key, len(lines), sorted(lines)))
    print("\n%d file/symbol entries, %d occurrences" % (len(table), sum(len(v) for v in table.values())))
    sys.exit(0)
