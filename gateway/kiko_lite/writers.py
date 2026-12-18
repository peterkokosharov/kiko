# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""The ``on_result`` writers of kiko-lite: ``BillingWriter`` (billing + text rows) and ``AsyncWriter`` (one
background thread, bounded queue). ``resolver`` re-exports both; they log as ``kiko_lite.resolver``.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from kikolib import config as kconfig
from . import app as lite
from . import prices
from .db import Database, now_iso

if TYPE_CHECKING:
    from .resolver import Catalog, Snapshot

logger = logging.getLogger("kiko_lite.resolver")  # the name these writers always logged under


def _truthy(v: str | None) -> bool:
    return (v or "").strip().lower() in ("1", "true", "yes", "on")


class BillingWriter:
    """``on_result`` hook: one ``billing`` row per request (route "messages"), per request refused before the
    upstream (tokens 0, cost 0) and per health probe that reached the upstream (route "probe").
    Failed requests are recorded with the tokens the provider reported (none: cost 0)."""

    def __init__(self, db: Database, catalog: Catalog) -> None:
        self.db, self.catalog = db, catalog

    def price(self, snap: Snapshot, provider: str, upstream: str) -> tuple[float | None, float | None, float | None]:
        info = snap.by_pname.get(provider)
        if info is not None:
            r = info.row
            if r.get("price_in_per_mtok") is not None or r.get("price_out_per_mtok") is not None:
                return r.get("price_in_per_mtok"), r.get("price_out_per_mtok"), r.get("price_cache_read_per_mtok")
            if info.mapped is not None:
                hit = prices.lookup(info.mapped.provider, info.mapped.model_id)
                return hit if hit else (None, None, None)
        hit = prices.lookup(provider, upstream)
        return hit if hit else (None, None, None)

    def __call__(self, res: lite.RequestResult) -> None:
        snap = self.catalog.snapshot()
        self.store_text(res)
        if _truthy(snap.settings.get("disable_billing")):
            return
        usage = res.usage or {}
        cache = int(usage.get("cache_read_input_tokens") or 0)
        t_in, t_out = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
        info = snap.by_pname.get(res.provider)
        canonical = info.mapped.provider if info is not None and info.mapped else res.provider
        # Tokens the provider reported are billed even when the request ended in an error (zero tokens: 0).
        p_in, p_out, p_cache = self.price(snap, res.provider, res.upstream_model)
        cost = prices.cost(t_in, t_out, cache, p_in, p_out, p_cache)
        self.db.add_billing(
            res.upstream_model or res.client_model, t_in + cache, t_out, cost,
            ts=now_iso(), route=res.route, attempts=res.attempts, latency_ms=int(res.latency * 1000),
            upstream_model=f"{canonical}/{res.upstream_model}" if res.upstream_model else None, error=res.error,
            request_id=res.request_id if res.route == "messages" else None)

    def store_text(self, res: lite.RequestResult) -> None:
        """The Text log: one ``kiko.bodies`` log record per /v1/messages exchange (``rid`` = ``billing.request_id``),
        the client's JSON body and the final message or error body; logs.ini routes it (a bounded sqlite file by
        default). ``[logs] store_text`` = false stores nothing.
        A failure is one warning, never an error for the client."""
        if res.route != "messages" or res.request is None or res.response is None:
            return
        try:
            toml = getattr(self.catalog, "toml", None)
            cfg = toml() if callable(toml) else None
            if not (kconfig.value("logs.store_text") if cfg is None else kconfig.value("logs.store_text", cfg)):
                return
            self.db.add_response(res.request_id, json.dumps(res.request, ensure_ascii=False, default=str),
                                 json.dumps(res.response, ensure_ascii=False, default=str),
                                 res.upstream_model or res.client_model)
        except Exception as e:
            logger.warning("could not store the request text: %s", type(e).__name__)


def _billing_only(res: lite.RequestResult) -> lite.RequestResult:
    """A copy without the request and response bodies: ``store_text`` skips it, the billing row is unchanged."""
    return dataclasses.replace(res, request=None, response=None)


def _approx_bytes(res: lite.RequestResult) -> int:
    """Rough memory a queued result holds: the text (str) and bytes in the request and response bodies (the only
    big parts). Walks at most a few thousand nodes, so it stays cheap even for a huge body."""
    total, budget = 256, 5000
    stack: list[Any] = [res.request, res.response]
    while stack and budget > 0:
        budget -= 1
        x = stack.pop()
        if isinstance(x, (str, bytes, bytearray)):
            total += len(x)
        elif isinstance(x, dict):
            stack.extend(x.values())
        elif isinstance(x, (list, tuple)):
            stack.extend(x)
    return total


class AsyncWriter:
    """``on_result`` hook that keeps the request thread off the database: the result goes into a bounded queue and ONE
    background thread runs ``writer(res)`` (the billing row and the text row, JSON serialisation included).

    * BILLING IS NEVER DROPPED (the monthly cap gate reads ``billing``). Only the text can be dropped:
      - byte bound (``max_bytes``, default 32 MiB, approximate bytes of the queued request and response texts; an
        empty queue always takes one result, however large): a billing-only copy (request/response None, so
        ``store_text`` skips it) is queued instead; the text is dropped and counted in ``dropped``;
      - count bound (``maxsize``) / queue full: the billing-only copy is written INLINE on the request thread
        (a single small INSERT), text dropped, one warning per minute. This is the only case where a request
        thread touches the database while the writer runs, and it is the price of never losing a billing row;
    * not started (``start`` not called, e.g. in tests) or stopping / stopped: ``writer`` runs inline, as before;
    * every ``writer`` call from the thread, and every inline call when not started / stopping / stopped, is
      serialised by one lock, so such an inline write never runs next to the writer thread, even when ``stop``
      timed out and the old thread is still busy (it then waits for it: only at shutdown). The queue-full inline
      billing write does NOT take that lock (it must not wait behind a stuck writer; the database serialises its
      own writes);
    * ``stop(timeout)`` lets the thread drain what is queued, for at most ``timeout`` seconds in total (the
      sentinel wait and the join share one deadline), then gives up. It does not hold the main lock while it
      waits, so ``__call__`` never blocks on it; results arriving meanwhile are written inline. If the sentinel
      cannot be queued in time (queue full, writer stuck) the thread is told to stop by an event instead and
      exits as soon as it is idle;
    * lag: a row appears a moment after the answer, so the monthly cap gate may miss the spend of the results still
      queued (normally a few, written within milliseconds; at most the queue bound when the database is slow)."""

    def __init__(self, writer: Callable[[lite.RequestResult], None], maxsize: int = 1000,
                 max_bytes: int = 32 * 1024 * 1024) -> None:
        self.writer = writer
        self.queue: queue.Queue[Any] = queue.Queue(maxsize)
        self.max_bytes = max_bytes
        self.thread: threading.Thread | None = None
        self.dropped = 0  # results whose text was dropped (billing was kept)
        self._pending = 0  # approximate bytes in the queue
        self._lock = threading.Lock()  # start / stop / the thread switch (never held while waiting)
        self._plock = threading.Lock()  # the byte count (the writer thread takes only this one, so stop cannot stall it)
        self._wlock = threading.Lock()  # serialises every writer(res) call
        self._stopping: threading.Event | None = None  # set by stop for the running thread
        self._last_warn = 0.0

    def start(self) -> None:
        with self._lock:
            if self.thread is None:
                self._stopping = threading.Event()
                self.thread = threading.Thread(target=self._run, args=(self._stopping,), name="kiko-log-writer",
                                               daemon=True)
                self.thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        with self._lock:
            t, ev = self.thread, self._stopping
            if t is None or ev is None:
                return
            # From here on __call__ writes inline (serialised with the writer by _wlock) and ``start`` may make a
            # new thread; nothing more is queued behind the sentinel. The lock is NOT held while waiting below.
            self.thread = None
            ev.set()
        try:
            self.queue.put(None, timeout=max(0.0, deadline - time.monotonic()))
        except queue.Full:
            pass  # queue full and the writer stuck: the event makes the thread exit once it is idle (queue empty)
        t.join(max(0.0, deadline - time.monotonic()))  # a thread that outlives the timeout is harmless: _wlock

    def _inline(self, res: lite.RequestResult, serialise: bool = True) -> None:
        if serialise:
            with self._wlock:
                self._write(res)
        else:
            self._write(res)

    def _write(self, res: lite.RequestResult) -> None:
        try:
            self.writer(res)
        except Exception:
            logger.exception("log writer failed")

    def __call__(self, res: lite.RequestResult) -> None:
        if self.thread is None:  # a cheap peek (not started: inline); the real decision is made under the lock
            self._inline(res)
            return
        size = _approx_bytes(res)  # outside the lock
        with self._lock:
            ev = self._stopping
            full = False
            if self.thread is None or ev is None or ev.is_set():
                inline = True
            else:
                inline = False
                with self._plock:
                    over = bool(self._pending) and self._pending + size > self.max_bytes
                    if over:  # byte bound: keep the billing, drop the text
                        res = _billing_only(res)
                        size = 256
                        self.dropped += 1
                        self._warn()
                    try:
                        self.queue.put_nowait((size, res))
                        self._pending += size
                    except queue.Full:  # count bound: billing-only, written inline below
                        if not over:
                            res = _billing_only(res)
                            self.dropped += 1
                            self._warn()
                        inline = full = True
        if inline:
            self._inline(res, serialise=not full)

    def _warn(self) -> None:
        now = time.monotonic()
        if now - self._last_warn > 60:
            self._last_warn = now
            logger.warning("log writer queue is full: dropping request texts, billing rows are kept "
                           "(%d dropped so far)", self.dropped)

    def _run(self, stopping: threading.Event) -> None:
        while True:
            try:
                item = self.queue.get(timeout=0.5)
            except queue.Empty:
                if stopping.is_set():
                    return
                continue
            if item is None:
                return
            size, res = item
            with self._plock:
                self._pending -= size
            self._inline(res)
