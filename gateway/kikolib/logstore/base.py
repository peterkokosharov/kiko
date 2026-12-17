# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``BoundedHandler``: the base of every backend that owns disk space.

The contract (design sec. 5.1): ``emit`` counts the bytes it writes; when ``slack`` bytes (a tenth of the cap) have
piled up it calls ``enforce``, which deletes the oldest data until the content is at most 0.9 x ``max_mb``.  So the
content never passes ``max_mb`` plus one record.  Age retention runs in the same ``enforce``.  Only ``enforce``
deletes, and only when ``keep`` is off.  A log write never raises into the program: a failed record is dropped and
counted; a full disk triggers an emergency trim and a 60 s back-off.
"""

from __future__ import annotations

import errno
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from typing import Any

from .entry import Entry, build_entry
from .model import Limits, RecordOptions

DAY = 86400.0
BACKOFF = 60.0
WARN_EVERY = 60.0
FALLBACK_MIN_LEVEL = logging.WARNING
log = logging.getLogger(__name__)

# on_expire(kind, ref) -> False vetoes the delete.  kind "segment": ref is a Path; kind "rows": ref is a list of seq.
ExpireHook = Callable[[str, Any], bool | None]


def is_disk_full(exc: BaseException) -> bool:
    if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
        return True
    return isinstance(exc, sqlite3.Error) and "full" in str(exc).lower()


class BoundedHandler(logging.Handler):
    """Subclasses implement ``_open``, ``_write(entry) -> bytes``, ``_enforce(fraction) -> deleted``, ``usage`` and
    ``_close``; everything else (limits, masking, counting, failure handling) lives here."""

    def __init__(self, name: str, limits: Limits, options: RecordOptions, *, clock: Callable[[], float] | None = None,
                 on_expire: ExpireHook | None = None, fallback: logging.Handler | None = None,
                 tick: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.backend_name = name
        self.limits, self.options = limits, options
        self.clock = clock or time.time
        self.on_expire, self.fallback, self.tick = on_expire, fallback, tick
        self.mono: Callable[[], float] = time.monotonic
        self.dropped = 0
        self.written = 0
        self.pending = 0
        self._opened = False
        self._next_open = 0.0
        self._blocked_until = 0.0
        self._warned: dict[str, float] = {}
        self._busy = threading.local()

    # ---- to implement ----
    def _open(self) -> None:
        raise NotImplementedError

    def _write(self, entry: Entry) -> int:
        raise NotImplementedError

    def _enforce(self, fraction: float) -> int:
        raise NotImplementedError

    def _close(self) -> None:
        raise NotImplementedError

    def usage(self) -> dict[str, Any]:
        raise NotImplementedError

    @property
    def available(self) -> bool:
        """True once the destination is open (a second file writer or an unwritable folder stays False)."""
        return self._opened

    # ---- shared ----
    def warn(self, key: str, text: str, *args: object) -> None:
        """One warning per ``key`` per minute, through the stdlib logger of this package."""
        now = self.mono()
        if now - self._warned.get(key, -WARN_EVERY) < WARN_EVERY:
            return
        self._warned[key] = now
        log.warning("log backend '%s': " + text, self.backend_name, *args)

    def _ensure_open(self) -> bool:
        if self._opened:
            return True
        now = self.mono()
        if now < self._next_open:
            return False
        try:
            self._open()
        except Exception as exc:
            self._next_open = now + BACKOFF
            self.warn("open", "cannot open (%s: %s); records go to the fallback", type(exc).__name__, exc)
            return False
        self._opened = True
        return True

    def _drop(self, record: logging.LogRecord | None) -> None:
        self.dropped += 1
        fb = self.fallback
        if fb is None or record is None or record.levelno < FALLBACK_MIN_LEVEL:
            return
        try:
            fb.handle(record)
        except Exception:
            pass

    def handle(self, record: logging.LogRecord) -> bool:
        result = super().handle(record)
        tick = self.tick
        if tick is not None:
            try:
                tick()
            except Exception:
                pass
        return result

    def emit(self, record: logging.LogRecord) -> None:
        if getattr(self._busy, "on", False):     # a warning of ours routed back into this backend
            self.dropped += 1
            return
        self._busy.on = True
        try:
            self._emit(record)
        except Exception:
            self.dropped += 1
        finally:
            self._busy.on = False

    def _emit(self, record: logging.LogRecord) -> None:
        if self.mono() < self._blocked_until or not self._ensure_open():
            self._drop(record)
            return
        entry = build_entry(record, self.options)
        try:
            size = self._write(entry)
        except Exception as exc:
            self._failed(exc, record)
            return
        self.written += 1
        self.pending += size
        if self.pending >= self.limits.slack:
            self._run_enforce(0.9)

    def _failed(self, exc: Exception, record: logging.LogRecord) -> None:
        self._drop(record)
        if is_disk_full(exc):
            self._blocked_until = self.mono() + BACKOFF
            self.warn("full", "disk is full; dropping records for %d s, trimming to half the cap", BACKOFF)
            self._run_enforce(0.5)
        else:
            self.warn("write", "write failed (%s: %s); record dropped", type(exc).__name__, exc)

    def _run_enforce(self, fraction: float) -> int:
        self.pending = 0
        try:
            return self._enforce(fraction)
        except Exception as exc:
            self.warn("enforce", "enforce failed (%s: %s)", type(exc).__name__, exc)
            return 0

    def enforce(self, fraction: float = 0.9) -> int:
        """Delete expired data and, while over ``fraction`` x ``max_mb``, the oldest data. Returns what was removed
        (rows or segments). Never raises. Does nothing when ``keep`` is on, except a warning past the cap."""
        self.acquire()
        try:
            if not self._ensure_open():
                return 0
            return self._run_enforce(fraction)
        finally:
            self.release()

    def close(self) -> None:
        self.acquire()
        try:
            if self._opened:
                try:
                    self._close()
                except Exception:
                    pass
                self._opened = False
            self._next_open = float("inf")
        finally:
            self.release()
        super().close()

    def cutoff(self) -> float:
        """Records older than this are past retention."""
        return self.clock() - self.limits.retention_days * DAY

    def keep_warning(self, used_bytes: int) -> None:
        if self.limits.keep and used_bytes > self.limits.max_bytes:
            self.warn("keep", "keep = yes and %d MB is over the %d MB warning line", used_bytes // (1024 * 1024),
                      self.limits.max_mb)
