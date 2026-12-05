# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Child side of the mutation gate: put ONE kit-made null mutant of a product function in place. KIT-OWNED.

What and why: round 4 of the red-team (2026-12-05) made checks GREEN with tests that cannot fail (52 spellings:
tautologies, swallowed assertions, pytest.raises around the real assert, hidden tests). A blacklist of spellings never
ends, so check_mutants.py re-runs every GREEN Python check with null mutants of the product functions the check covers;
a check that still passes on a mutant tests nothing about that function and is RED. This module runs inside the
child of run_unittest.py (before any test file is loaded) and installs the mutant named on its command line:
  KIND@MODULE:QUALNAME   a Python product function (MODULE resolved to a .py file below a product root, never below
                         tests/); QUALNAME = func or Class.method. The module is patched right after it is imported
                         (a sys.meta_path finder), so `import m`, `from m import f` and calls inside m all get the
                         mutant. The module must load from the expected product file, else the run is RED.
  KIND@c:SYMBOL          a C function of the kernel reached through ctypes (any CDLL/PyDLL/WinDLL attribute or item
                         of that name returns the mutant; argtypes/restype assignments are accepted).
Kinds (the "null mutants"):
  none   the body is replaced by `return None` (the real function is never called: no side effect either)
  empty  Python: the real function runs, then its result is replaced by the zero value of its type (int 0, "", b"",
         [], {}, (), set(), False, ...; None if the type has none); if every call returned None the mutant is
         "not applicable" (a procedure). C: the zero of restype (0 / NULL), the real function is never called.
  raise  the body is replaced by `raise KitMutantError` (an Exception subclass: `except Exception` and
         assertRaises(Exception) catch it, so a test that only expects "some exception" does not kill it)
report() is sent by the child in its signed end record: calls, applicable, and problems (target missing, module
loaded from another file). Known limit (lib-kit/HANDOFF.md section 8): test code that looks for the mutant (code
objects, file reads) can behave differently under it; the reviewer reads every test. Standard library only.
"""
import importlib.machinery
import sys
from pathlib import Path

PRODUCT_ROOTS = ("python", "../gateway")      # relative to rust/ of the tree under test
KINDS = ("none", "empty", "raise")
_ZERO_TYPES = (bool, int, float, complex, str, bytes, bytearray, list, tuple, dict, set, frozenset)


class KitMutantError(Exception):
    """Raised by a "raise" mutant."""


def product_file(module: str, root: Path) -> Path | None:
    """The .py file of a dotted module name below a product root (package __init__.py included), or None."""
    for base in PRODUCT_ROOTS:
        p = (root / base).joinpath(*module.split("."))
        for cand in (p.with_suffix(".py"), p / "__init__.py"):
            if cand.is_file() and "tests" not in cand.resolve().relative_to((root / base).resolve()).parts:
                return cand.resolve()
    return None


def _zero(value):
    if value is None:
        return None
    for t in type(value).__mro__:
        if t in _ZERO_TYPES:
            return t()
    try:
        return type(value)()
    except Exception:  # noqa: BLE001 - any type without a no-argument constructor: None
        return None


class Mutant:
    def __init__(self, kind: str, target: str):
        self.kind, self.target = kind, target
        self.calls, self.applicable, self.problems = 0, kind != "empty", []

    def report(self) -> dict:
        return {"target": self.target, "kind": self.kind, "calls": self.calls, "applicable": self.applicable,
                "problems": self.problems}

    def call(self, real, args, kwargs):
        self.calls += 1
        if self.kind == "raise":
            raise KitMutantError(f"kit null mutant of {self.target}")
        if self.kind == "none":
            return None
        value = real(*args, **kwargs)
        if value is not None:
            self.applicable = True
        return _zero(value)

    def wrap(self, real):
        mutant = self

        def null_mutant(*args, **kwargs):
            return mutant.call(real, args, kwargs)
        for attr in ("__name__", "__qualname__", "__doc__", "__module__"):
            try:
                setattr(null_mutant, attr, getattr(real, attr))
            except (AttributeError, TypeError):
                pass
        return null_mutant


def _patch(module, qual: list[str], m: Mutant) -> None:
    owner = module
    for part in qual[:-1]:
        owner = getattr(owner, part, None)
    name = qual[-1]
    raw = vars(owner).get(name) if isinstance(owner, type) else getattr(owner, name, None)
    if raw is None and isinstance(owner, type):
        raw = getattr(owner, name, None)
    if isinstance(raw, staticmethod):
        setattr(owner, name, staticmethod(m.wrap(raw.__func__)))
    elif isinstance(raw, classmethod):
        setattr(owner, name, classmethod(m.wrap(raw.__func__)))
    elif callable(raw):
        setattr(owner, name, m.wrap(raw))
    else:
        m.problems.append(f"target {m.target}: no function {'.'.join(qual)} in module {module.__name__}")


class _Finder:
    """Patches MODULE right after the tests import it (from the expected product file only)."""

    def __init__(self, modname: str, qual: list[str], expected: Path, m: Mutant):
        self.modname, self.qual, self.expected, self.m = modname, qual, expected, m

    def find_spec(self, name, path=None, target=None):
        if name != self.modname:
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is None or spec.loader is None or not hasattr(spec.loader, "exec_module"):
            return spec
        if not spec.origin or Path(spec.origin).resolve() != self.expected:
            self.m.problems.append(f"target {self.m.target}: module {name} loaded from {spec.origin}, not from the "
                                   f"product file {self.expected}")
            return spec
        real_exec, finder = spec.loader.exec_module, self

        def exec_module(module):
            real_exec(module)
            _patch(module, finder.qual, finder.m)
        spec.loader.exec_module = exec_module
        return spec


class _CMutant:
    """Stands in for a ctypes function pointer: accepts argtypes/restype/errcheck, returns the null result."""

    def __init__(self, m: Mutant, name: str):
        import ctypes
        self.m, self.__name__ = m, name
        self.restype, self.argtypes, self.errcheck = ctypes.c_int, None, None

    def __call__(self, *args):
        import ctypes
        self.m.calls += 1
        self.m.applicable = True
        if self.m.kind == "raise":
            raise KitMutantError(f"kit null mutant of {self.m.target}")
        if self.m.kind == "none" or self.restype is None:
            return None
        if isinstance(self.restype, type) and issubclass(self.restype, ctypes._SimpleCData):
            return self.restype().value
        return self.restype()


def _install_c(symbol: str, m: Mutant) -> None:
    import ctypes
    real_getitem = ctypes.CDLL.__getitem__

    def getitem(self, name_or_ordinal):
        if name_or_ordinal == symbol:
            return _CMutant(m, symbol)
        return real_getitem(self, name_or_ordinal)
    ctypes.CDLL.__getitem__ = getitem


def install(spec: str, root: Path) -> Mutant:
    """Install the mutant KIND@TARGET (see module doc) in this process; problems go to the report."""
    kind, _, target = spec.partition("@")
    m = Mutant(kind, target)
    if kind not in KINDS:
        m.problems.append(f"unknown mutant kind {kind!r}")
        return m
    if target.startswith("c:"):
        _install_c(target[2:], m)
        return m
    modname, _, qual = target.partition(":")
    expected = product_file(modname, root)
    if expected is None or not qual:
        m.problems.append(f"target {target}: {modname} is not a product module below {', '.join(PRODUCT_ROOTS)}")
        return m
    finder = _Finder(modname, qual.split("."), expected, m)
    if modname in sys.modules:
        _patch(sys.modules[modname], finder.qual, m)
    else:
        sys.meta_path.insert(0, finder)     # the tests' own sys.path finds the module, exactly as in the real run
    return m
