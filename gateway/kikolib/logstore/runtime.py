# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``configure(app)``: find ``logs.ini``, build the backends and bind them to stdlib loggers; reload on change.

Programs keep writing plain ``logging.getLogger(name).info(...)``; this module only decides where the records go.
Reload (design sec. 3): the mtime of ``logs.ini`` is checked at most every ``poll_seconds`` seconds, driven by the
log traffic itself (no thread; ``maintain`` also checks, for idle programs). A changed, valid file rebuilds the
routing: backends whose settings did not change are kept (their open files and locks stay), the others are replaced
and the old ones closed after the new routing is in place. An invalid file keeps the running routing and warns once.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import config as cfgmod
from .base import BoundedHandler
from .files import FileBackend
from .model import (ROOT, BackendSpec, LogConfig, LogConfigError, RecordOptions, RouteSpec, limits_from,
                    record_options_from)
from .routing import effective_routes, where
from .sqlite import SqliteBackend
from .streams import MemoryBackend, NullBackend, StreamBackend

POLL_SECONDS = 10.0
log = logging.getLogger(__name__)
AUTO: Any = object()     # "use the folder of the running program" (None = look nowhere there)


def make_backend(spec: BackendSpec, fallback: logging.Handler | None = None,
                 clock: Callable[[], float] | None = None, tick: Callable[[], None] | None = None) -> logging.Handler:
    """The handler for one configured backend (nothing is opened until the first record or ``enforce``)."""
    opts = dict(spec.options)
    record_opts = record_options_from(opts)
    common: dict[str, Any] = {"clock": clock, "fallback": fallback, "tick": tick}
    handler: logging.Handler
    if spec.type == "sqlite" and spec.path is not None:
        handler = SqliteBackend(spec.name, spec.path, limits_from(opts), record_opts, **common)
    elif spec.type == "file" and spec.path is not None:
        handler = FileBackend(spec.name, spec.path, limits_from(opts), record_opts, **common)
    elif spec.type in ("stderr", "stdout"):
        handler = StreamBackend(spec.type, record_opts, tick)
    elif spec.type == "memory":
        handler = MemoryBackend(record_opts, int(opts.get("capacity", "1000")), tick)
    else:
        handler = NullBackend(tick)
    if spec.level is not None:
        handler.setLevel(spec.level)
    handler.set_name(spec.name)
    handler.logstore_owned = True  # type: ignore[attr-defined]
    return handler


class LogStore:
    """The running configuration of one program: its backends, its routing and the reload state."""

    def __init__(self, app: str, path: str | os.PathLike[str] | None = None, env: Mapping[str, str] | None = None,
                 clock: Callable[[], float] | None = None, exe_dir: Any = AUTO,
                 poll_seconds: float = POLL_SECONDS) -> None:
        self.app, self.path, self.env, self.clock = app, path, env, clock
        self.exe_dir = cfgmod.program_dir() if exe_dir is AUTO else exe_dir
        self.poll_seconds = poll_seconds
        self.config: LogConfig = cfgmod.default_config()
        self.handlers: dict[str, tuple[BackendSpec, logging.Handler]] = {}
        self.signature: tuple[str, int, int] | None = None
        self._routed: set[str] = set()
        self._saved: dict[str, tuple[int, bool]] = {}     # level and propagate each logger had before we touched it
        self._polling = False
        self._closed = False
        self._last_poll = time.monotonic()
        self._warned_signature: object = None
        self._lock = threading.RLock()
        self._stderr = StreamBackend("stderr", RecordOptions())

    # ---- loading ----
    def _env(self) -> Mapping[str, str]:
        return os.environ if self.env is None else self.env

    def _found(self) -> tuple[Path | None, list[str]]:
        return cfgmod.find_ini(self.app, self.path, self._env(), self.exe_dir)

    def _stat(self, found: Path | None) -> tuple[str, int, int] | None:
        if found is None:
            return None
        try:
            st = found.stat()
        except OSError:
            return None
        return (str(found), st.st_mtime_ns, st.st_size)

    def load(self) -> tuple[LogConfig, tuple[str, int, int] | None]:
        """Read the current configuration (file or built-in default, then env overrides). May raise LogConfigError."""
        found, notes = self._found()
        signature = self._stat(found)
        cfg = cfgmod.load_file(found, self.app) if found is not None else cfgmod.default_config()
        cfg = cfgmod.apply_env(cfg, self.app, self._env())
        cfg.warnings = notes + cfg.warnings
        return cfg, signature

    def start(self) -> LogStore:
        with self._lock:
            problems: list[str] = []
            try:
                cfg, self.signature = self.load()
            except LogConfigError as exc:
                problems = [f"logs.ini is unusable, using the built-in default: {p}" for p in exc.problems]
                cfg = cfgmod.apply_env(cfgmod.default_config(), self.app, self._env())
                self.signature = self._stat(self._found()[0])
            try:
                self._apply(cfg)
            except Exception as exc:    # configure never fails the program
                problems.append(f"cannot build the log routing ({type(exc).__name__}: {exc}), using the default")
                cfg = cfgmod.default_config()
                self._apply(cfg)
        for text in problems + cfg.warnings:
            log.warning("%s", text)
        return self

    def poll(self, force: bool = False) -> bool:
        """Reload when logs.ini changed (at most every ``poll_seconds`` unless ``force``). True when rebuilt."""
        now = time.monotonic()
        if self._closed or (not force and now - self._last_poll < self.poll_seconds):
            return False
        if not self._lock.acquire(blocking=False):
            return False
        if self._polling or self._closed:   # a record logged by the reload itself must not start another reload
            self._lock.release()
            return False
        self._polling = True
        try:
            self._last_poll = now
            found, _ = self._found()
            signature = self._stat(found)
            if signature == self.signature or signature is None:
                return False
            return self._reload(signature)
        finally:
            self._polling = False
            self._lock.release()

    def _reload(self, signature: tuple[str, int, int]) -> bool:
        try:
            cfg, _ = self.load()
        except LogConfigError as exc:
            if self._warned_signature != signature:
                self._warned_signature = signature
                log.warning("logs.ini changed but is invalid, keeping the running routing: %s", "; ".join(exc.problems))
            self.signature = signature
            return False
        try:
            self._apply(cfg)
        except Exception as exc:
            if self._warned_signature != signature:
                self._warned_signature = signature
                log.warning("logs.ini changed but cannot be applied (%s: %s), keeping the previous routing",
                            type(exc).__name__, exc)
            self.signature = signature      # remembered as seen: no rebuild churn until the file changes again
            return False
        self.signature = signature
        for text in cfg.warnings:
            log.warning("%s", text)
        log.info("logs.ini reloaded from %s", signature[0])
        return True

    # ---- building ----
    def _build(self, spec: BackendSpec, fallback: logging.Handler | None) -> logging.Handler:
        return make_backend(spec, fallback, self.clock, self.poll)

    def _fallback_for(self, cfg: LogConfig, spec: BackendSpec) -> logging.Handler:
        name = spec.opt("fallback")
        if name and name in cfg.backends and cfg.backends[name].type not in ("sqlite", "file"):
            return self._build(cfg.backends[name], None)
        return self._stderr

    def _apply(self, cfg: LogConfig) -> None:
        """Make ``cfg`` the running routing. When building fails, the previous configuration is rebuilt from scratch
        (loggers never stay on closed handlers) and the error is re-raised."""
        try:
            self._apply_now(cfg)
        except Exception:
            for _, handler in self.handlers.values():
                handler.close()
            self.handlers = {}
            try:
                self._apply_now(self.config)
            except Exception:
                pass
            raise

    def _apply_now(self, cfg: LogConfig) -> None:
        used = sorted({t for r in cfg.routes.values() for t in r.to})
        old = self.handlers
        new: dict[str, tuple[BackendSpec, logging.Handler]] = {}
        for name in used:       # a changed file backend must release its lock before its replacement opens
            spec = cfg.backends[name]
            if name in old and old[name][0] != spec and spec.type == "file":
                old[name][1].close()
        try:
            for name in used:
                spec = cfg.backends[name]
                if name in old and old[name][0] == spec:
                    new[name] = old[name]
                    continue
                handler = self._build(spec, self._fallback_for(cfg, spec))
                new[name] = (spec, handler)
                enforce = getattr(handler, "enforce", None)
                if spec.type in ("sqlite", "file") and enforce is not None:
                    enforce()
        except Exception:
            for name, (_, handler) in new.items():
                if name not in old or old[name][1] is not handler:
                    handler.close()
            raise
        self._rewire(cfg, new)
        keep = {id(h) for _, h in new.values()}
        for _, handler in old.values():
            if id(handler) not in keep:
                handler.close()
        self.handlers, self.config = new, cfg

    def _rewire(self, cfg: LogConfig, new: dict[str, tuple[BackendSpec, logging.Handler]]) -> None:
        for name in self._routed - set(cfg.routes):
            self._bind(RouteSpec(name, None, (), True), {}, release=True)
        for route in cfg.routes.values():
            self._bind(route, new)
        self._routed = set(cfg.routes)

    def _bind(self, route: RouteSpec, handlers: dict[str, tuple[BackendSpec, logging.Handler]],
              release: bool = False) -> None:
        """Make the logger of ``route`` write to ``handlers``; ``release`` = give it back as it was before the store
        touched it (level, propagate; our handlers removed)."""
        logger = logging.getLogger(None if route.name == ROOT else route.name)
        self._saved.setdefault(route.name, (logger.level, logger.propagate))
        wanted = [handlers[name][1] for name in route.to if name in handlers]
        for handler in wanted:
            if handler not in logger.handlers:
                logger.addHandler(handler)
        for handler in list(logger.handlers):
            if getattr(handler, "logstore_owned", False) and handler not in wanted:
                logger.removeHandler(handler)
        if release:
            level, propagate = self._saved.pop(route.name)
            logger.setLevel(level)
            logger.propagate = propagate
            return
        logger.setLevel(route.level if route.level is not None else logging.NOTSET)
        logger.propagate = route.propagate

    # ---- questions and maintenance ----
    def where(self, logger: str, level: int | str) -> list[tuple[str, str]]:
        return where(self.config, logger, level)

    def routes(self) -> list[dict[str, object]]:
        return effective_routes(self.config)

    def enforce(self, name: str | None = None) -> dict[str, int]:
        """Run ``enforce`` on one backend or all bounded ones; returns what each removed."""
        result = {}
        for key, (_, handler) in list(self.handlers.items()):
            if (name is None or key == name) and isinstance(handler, BoundedHandler):
                result[key] = handler.enforce()
        return result

    def usage(self) -> dict[str, dict[str, Any]]:
        return {key: handler.usage() for key, (_, handler) in self.handlers.items() if hasattr(handler, "usage")}  # type: ignore[attr-defined]

    def maintain(self, _days: int = 0) -> int:
        """Reload check plus ``enforce`` everywhere; the hook for ``kikolib.logs.Pruner`` (it passes a day count
        that is not used here: each backend knows its own retention)."""
        self.poll(force=True)
        return sum(self.enforce().values())

    def close(self) -> None:
        """Detach from every logger and close every backend (files and locks are released)."""
        with self._lock:
            self._closed = True
            for name in list(self._routed):
                self._bind(RouteSpec(name, None, (), True), {}, release=True)
            self._routed = set()
            for _, handler in self.handlers.values():
                handler.close()
            self.handlers = {}


_current: LogStore | None = None
_guard = threading.Lock()


def configure(app: str, path: str | os.PathLike[str] | None = None, *, env: Mapping[str, str] | None = None,
              clock: Callable[[], float] | None = None, exe_dir: Any = AUTO,
              poll_seconds: float = POLL_SECONDS) -> LogStore:
    """Bind the loggers of this program to the backends of its ``logs.ini`` (lookup order: ``path``, ``<APP>_LOGS_INI``,
    next to the program, the app's config folder, then the built-in default: WARNING to stderr). Calling it again
    replaces the previous configuration. Never raises for a bad file: it warns and uses the built-in default."""
    global _current
    with _guard:
        if _current is not None:
            _current.close()
        _current = LogStore(app, path, env, clock, exe_dir, poll_seconds).start()
        return _current


def current() -> LogStore | None:
    return _current


def maintain(_days: int = 0) -> int:
    """Module-level hook for ``Pruner(logstore.maintain, lambda: 1)``; 0 when nothing is configured."""
    store = _current
    return store.maintain() if store is not None else 0


def shutdown() -> None:
    global _current
    with _guard:
        if _current is not None:
            _current.close()
            _current = None
