# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The thin backends: ``stderr``, ``stdout``, ``null`` and ``memory``. They hold no disk space, so they need no
bound (``memory`` keeps at most ``capacity`` records). Like the bounded ones they never raise into the program."""

from __future__ import annotations

import logging
import sys
from collections import deque
from collections.abc import Callable
from typing import Any

from .entry import Entry, build_entry, render
from .model import RecordOptions


class _Quiet(logging.Handler):
    """Common part: ``tick`` after each record, and no exception ever leaves ``emit``."""

    def __init__(self, tick: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.tick = tick
        self.dropped = 0

    def handle(self, record: logging.LogRecord) -> bool:
        result = super().handle(record)
        if self.tick is not None:
            try:
                self.tick()
            except Exception:
                pass
        return result

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._emit(record)
        except Exception:
            self.dropped += 1

    def _emit(self, record: logging.LogRecord) -> None:
        raise NotImplementedError

    def enforce(self, fraction: float = 0.9) -> int:
        return 0

    def usage(self) -> dict[str, Any]:
        return {"type": type(self).__name__, "dropped": self.dropped}


class StreamBackend(_Quiet):
    """Writes one line per record to ``sys.stderr`` or ``sys.stdout``, looked up at write time (so redirection and
    test capture keep working)."""

    def __init__(self, stream_name: str, options: RecordOptions, tick: Callable[[], None] | None = None) -> None:
        super().__init__(tick)
        self.stream_name, self.options = stream_name, options

    def _emit(self, record: logging.LogRecord) -> None:
        line = render(build_entry(record, self.options), self.options)
        stream = getattr(sys, self.stream_name, None)
        if stream is None:
            self.dropped += 1
            return
        stream.write(line + "\n")
        stream.flush()


class NullBackend(_Quiet):
    def _emit(self, record: logging.LogRecord) -> None:
        return None


class MemoryBackend(_Quiet):
    """The last ``capacity`` entries, newest last. For tests and for the spy ring."""

    def __init__(self, options: RecordOptions, capacity: int = 1000, tick: Callable[[], None] | None = None) -> None:
        super().__init__(tick)
        self.options = options
        self.entries: deque[Entry] = deque(maxlen=max(1, capacity))

    def _emit(self, record: logging.LogRecord) -> None:
        self.entries.append(build_entry(record, self.options))

    def messages(self) -> list[str]:
        return [e.msg for e in self.entries]
