# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""Read-only questions about where a program's logs live, for tools that must not start any logging themselves
(a web page, a spy): which ``logs.ini`` is in force, which database holds the records of a logger, which file segment
is the newest. Nothing here opens, creates or writes a log."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from . import config as cfgmod
from .files import FileBackend
from .model import LogConfig, LogConfigError, limits_from, record_options_from
from .routing import where


def load_config(app: str, path: str | os.PathLike[str] | None = None, env: Mapping[str, str] | None = None,
                exe_dir: Path | None = None) -> tuple[LogConfig, Path | None]:
    """The configuration ``configure(app)`` would use now, and the file it came from (None = built-in default).
    An unusable file gives the built-in default, as ``configure`` does."""
    env = os.environ if env is None else env
    found, _ = cfgmod.find_ini(app, path, env, exe_dir)
    cfg = cfgmod.default_config()
    if found is not None:
        try:
            cfg = cfgmod.load_file(found, app)
        except LogConfigError:
            found = None
    return cfgmod.apply_env(cfg, app, env), found


def backend_path(cfg: LogConfig, logger: str, kind: str, level: str = "INFO") -> Path | None:
    """The path of the first ``kind`` backend ("sqlite", "file") that a record of ``logger`` at ``level`` reaches."""
    for name, _ in where(cfg, logger, level):
        spec = cfg.backends[name]
        if spec.type == kind and spec.path is not None:
            return spec.path
    return None


def current_segment(cfg: LogConfig, logger: str, level: str = "INFO") -> Path | None:
    """The newest segment of the first ``file`` backend that a record of ``logger`` reaches (what a tailer follows)."""
    for name, _ in where(cfg, logger, level):
        spec = cfg.backends[name]
        if spec.type == "file" and spec.path is not None:
            opts = dict(spec.options)
            segments = FileBackend(name, spec.path, limits_from(opts), record_options_from(opts)).segments()
            return segments[-1].path if segments else None
    return None
