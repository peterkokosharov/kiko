# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Pure routing questions on a ``LogConfig``: what is configured (``effective_routes``) and where one record would
go (``where``). No logging objects are touched, so the answer is the same as a dry run of the real thing."""

from __future__ import annotations

import logging

from .model import ROOT, LogConfig, RouteSpec, parse_level


def _chain(cfg: LogConfig, logger: str) -> list[RouteSpec]:
    """The configured routes that apply to ``logger``, nearest first (the logger itself, its parents, then root),
    stopping after the first one that has propagate = no."""
    names = []
    parts = logger.split(".") if logger and logger != ROOT else []
    while parts:
        names.append(".".join(parts))
        parts.pop()
    names.append(ROOT)
    chain = []
    for name in names:
        route = cfg.routes.get(name)
        if route is None:
            continue
        chain.append(route)
        if not route.propagate:
            break
    return chain


def effective_level(cfg: LogConfig, logger: str) -> int:
    """The level of the nearest configured ancestor that sets one (as ``logging`` computes it)."""
    names = []
    parts = logger.split(".") if logger and logger != ROOT else []
    while parts:
        names.append(".".join(parts))
        parts.pop()
    names.append(ROOT)
    for name in names:
        route = cfg.routes.get(name)
        if route is not None and route.level is not None:
            return route.level
    return logging.NOTSET


def where(cfg: LogConfig, logger: str, level: int | str) -> list[tuple[str, str]]:
    """(backend, reason) pairs a record of ``logger`` at ``level`` would reach; [] when it is filtered out."""
    levelno = parse_level(level)
    if levelno < effective_level(cfg, logger):
        return []
    reached: dict[str, str] = {}
    for route in _chain(cfg, logger):
        for name in route.to:
            spec = cfg.backends[name]
            if spec.level is not None and levelno < spec.level:
                continue
            reached.setdefault(name, f"logger.{route.name} -> {name}")
    return list(reached.items())


def effective_routes(cfg: LogConfig) -> list[dict[str, object]]:
    """One row per configured logger for ``show``: name, level name, backends, propagate, the limits of each."""
    rows = []
    for name in sorted(cfg.routes, key=lambda n: (n != ROOT, n)):
        route = cfg.routes[name]
        rows.append({
            "logger": name,
            "level": logging.getLevelName(route.level) if route.level is not None else "inherit",
            "to": list(route.to),
            "propagate": route.propagate,
        })
    return rows
