# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kikolib.logstore - stdlib ``logging`` plus bounded backends, routed only by ``logs.ini``.

    from kikolib import logstore
    logstore.configure("myapp")                       # once, at start
    logging.getLogger("myapp.bodies").info("x %s", rid, extra={"rid": rid, "body": text})

Where records go (sqlite ``logs.db``, segmented files, stderr, stdout, null, memory) is chosen by configuration only.
Every backend that owns disk space enforces ``retention_days`` and ``max_mb`` (``keep = yes`` is the one explicit
exception); a log write never raises into the program. Documentation: the "logstore" section of the kikolib README
(https://github.com/peterkokosharov/kiko/tree/main/gateway/kikolib). Standard library only.
"""

from __future__ import annotations

from .base import BoundedHandler
from .config import apply_env, default_config, find_ini, parse_text
from .exchange import ExchangeError, export_records, import_records
from .files import FileBackend
from .lookup import backend_path, current_segment, load_config
from .model import Limits, LogConfig, LogConfigError, RecordOptions, limits_from, record_options_from
from .reader import LogReader
from .routing import effective_routes, where
from .runtime import LogStore, configure, current, maintain, shutdown
from .sqlite import SqliteBackend
from .streams import MemoryBackend, NullBackend, StreamBackend

__all__ = [
    "BoundedHandler", "ExchangeError", "FileBackend", "Limits", "LogConfig", "LogConfigError", "LogReader", "LogStore", "MemoryBackend",
    "NullBackend", "RecordOptions", "SqliteBackend", "StreamBackend", "apply_env", "backend_path", "configure", "current",
    "default_config", "effective_routes", "export_records", "find_ini", "import_records", "limits_from", "load_config", "maintain", "parse_text", "pruner",
    "record_options_from", "shutdown", "where",
]


def pruner(interval: float = 3600.0):
    """A ``kikolib.logs.Pruner`` that runs ``maintain`` (reload check + enforce of every backend) now and hourly."""
    from .. import logs
    return logs.Pruner(maintain, lambda: 1, interval)
