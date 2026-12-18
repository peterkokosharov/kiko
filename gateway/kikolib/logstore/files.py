# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The ``file`` backend: segments ``<dir>/<name>-YYYYMMDD-NNN<suffix>`` (UTC date, number).

A segment is never renamed (Windows refuses to rename a file another process holds open): a new segment is a new
file, and ``enforce`` deletes whole old segments, never the active one. One writer per name, held with an exclusive
lock on ``<name>.lock``; a second writer process falls back. Each record is one ``os.write`` on an ``O_APPEND``
descriptor. Formats: ``text`` or ``jsonl`` (collector-friendly, see ``entry.to_jsonl``).
"""

from __future__ import annotations

import calendar
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import posix
from .base import DAY, BoundedHandler
from .entry import Entry, render
from .lockfile import FileLock
from .model import MIB, Limits, RecordOptions


@dataclass(frozen=True)
class Segment:
    path: Path
    day: str      # YYYYMMDD, UTC
    number: int
    size: int

    @property
    def end_ts(self) -> float:
        """Upper bound of the newest record in a closed segment: the end of its UTC day."""
        return utc_midnight(self.day) + DAY


def utc_midnight(day: str) -> float:
    return float(calendar.timegm(time.strptime(day, "%Y%m%d")))


class FileBackend(BoundedHandler):
    def __init__(self, name: str, path: Path, limits: Limits, options: RecordOptions, **kw: Any) -> None:
        super().__init__(name, limits, options, **kw)
        path = Path(path)
        self.dir, self.stem, self.suffix = path.parent, path.stem, path.suffix or ".log"
        self._pattern = re.compile(rf"^{re.escape(self.stem)}-(\d{{8}})-(\d{{3,}}){re.escape(self.suffix)}$")
        self._flock = FileLock(self.dir / (self.stem + self.suffix + ".lock"))
        self._fd: int | None = None
        self._size = 0
        self._active: Path | None = None
        self._day = ""
        self._number = 0
        self._warned_paths: set[Path] = set()

    @property
    def segment_bytes(self) -> int:
        """The segment size: ``segment_mb``, but at most a quarter of the cap so old segments can always go."""
        return max(1, min(self.limits.segment_mb * MIB, self.limits.max_bytes // 4))

    # ---- segments ----
    def segments(self) -> list[Segment]:
        found = []
        try:
            names = os.listdir(self.dir)
        except OSError:
            return []
        for name in names:
            m = self._pattern.match(name)
            if not m:
                continue
            path = self.dir / name
            try:
                found.append(Segment(path, m.group(1), int(m.group(2)), path.stat().st_size))
            except OSError:
                continue
        return sorted(found, key=lambda s: (s.day, s.number))

    def current_path(self) -> Path | None:
        """The segment being written (tailers follow this); None before the first write."""
        return self._active

    def _today(self) -> str:
        return time.strftime("%Y%m%d", time.gmtime(self.clock()))

    def _segment_path(self, day: str, number: int) -> Path:
        return self.dir / f"{self.stem}-{day}-{number:03d}{self.suffix}"

    def _open(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self._flock.acquire():
            raise RuntimeError("another process is the writer of this log")
        # no segment yet: it is created by the first record, so an ``enforce`` of an idle log leaves no empty file

    def _start_segment(self, new: bool) -> None:
        day = self._today()
        same_day = [s for s in self.segments() if s.day == day]
        if not same_day:
            number = 1
        elif new or same_day[-1].size >= self.segment_bytes:
            number = same_day[-1].number + 1
        else:
            number = same_day[-1].number
        path = self._segment_path(day, number)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        size = os.fstat(fd).st_size
        if size and not self._ends_with_newline(path):
            size += os.write(fd, b"\n")              # a torn last line stays as it is; the next record starts fresh
        try:
            posix.make_private(path)
        except OSError:
            pass
        self._fd, self._size, self._active, self._day, self._number = fd, size, path, day, number

    @staticmethod
    def _ends_with_newline(path: Path) -> bool:
        with open(path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            return f.read(1) == b"\n"

    def _close_segment(self) -> None:
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)

    # ---- write ----
    def _write(self, entry: Entry) -> int:
        data = (render(entry, self.options) + "\n").encode("utf-8", "replace")
        if self._fd is None:
            self._start_segment(new=False)
        elif self._today() != self._day or (self._size and self._size + len(data) > self.segment_bytes):
            self._close_segment()
            self._start_segment(new=True)
        fd = self._fd
        assert fd is not None
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        self._size += len(data)
        return len(data)

    # ---- retention ----
    def _remove(self, seg: Segment) -> bool:
        if self.on_expire is not None and self.on_expire("segment", seg.path) is False:
            return False
        try:
            os.remove(seg.path)
        except OSError as exc:
            if seg.path not in self._warned_paths:
                self._warned_paths.add(seg.path)
                self.warn("seg:" + seg.path.name, "cannot delete %s (%s); will retry", seg.path.name,
                          type(exc).__name__)
            return False
        self._warned_paths.discard(seg.path)
        return True

    def _enforce(self, fraction: float) -> int:
        segs = self.segments()
        if self.limits.keep:
            self.keep_warning(sum(s.size for s in segs))
            return 0
        protected = self._active or (segs[-1].path if segs else None)     # never the segment being (or next) written
        closed = [s for s in segs if s.path != protected]
        deleted, cutoff = 0, self.cutoff()
        for seg in list(closed):
            if seg.end_ts < cutoff and self._remove(seg):
                closed.remove(seg)
                deleted += 1
        total = sum(s.size for s in closed) + sum(s.size for s in segs if s.path == protected)
        target = self.limits.max_bytes * fraction
        for seg in list(closed):
            if total <= target:
                break
            if self._remove(seg):
                total -= seg.size
                deleted += 1
        return deleted

    # ---- info ----
    def usage(self) -> dict[str, Any]:
        segs = self.segments()
        oldest = utc_midnight(segs[0].day) if segs else None
        return {"type": "file", "available": self._opened, "bytes": sum(s.size for s in segs), "segments": len(segs),
                "oldest": oldest, "current": str(self._active) if self._active else None,
                "dropped": self.dropped, "written": self.written, "keep": self.limits.keep}

    def _close(self) -> None:
        self._close_segment()
        self._flock.release()
