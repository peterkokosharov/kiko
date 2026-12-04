# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""``run(**config_fields)``: build a Config and a Server and serve until Ctrl+C / SIGTERM (three lines for an app)."""
from __future__ import annotations

from typing import Any

from .config import Config, ConfigError
from .server import Server


def run(**config_fields: Any) -> None:
    """``Server(Config(**config_fields)).serve_forever()``; a ``ConfigError`` ends the program with its plain
    message (``SystemExit``) instead of a traceback. ``banner`` defaults to True here."""
    config_fields.setdefault("banner", True)
    try:
        Server(Config(**config_fields)).serve_forever()
    except ConfigError as e:
        raise SystemExit(f"error: {e}") from None
