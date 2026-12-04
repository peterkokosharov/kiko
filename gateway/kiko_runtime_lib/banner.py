# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""The start banner: a version line and the address line. Never prints a secret; safe without a stdout (pythonw)."""
from __future__ import annotations

import sys

from .config import Config, Resolved


def print_banner(config: Config, resolved: Resolved, port: int, db_mode: bool) -> None:
    """``<name> (kiko-lite <version>)`` then ``<name> on http://host:port  db=...  status page: ...``."""
    if sys.stdout is None:  # pythonw / a service without a console
        return
    from . import __version__  # late: __init__ imports this module's caller first
    extra = f"  status page: http://127.0.0.1:{port}/ui" if db_mode else ""
    print(f"{config.name} (kiko-lite {__version__})", flush=True)
    print(f"{config.name} on http://{resolved.host}:{port}  db={resolved.db_path if db_mode else '-'}{extra}",
          flush=True)
