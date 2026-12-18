# SPDX-License-Identifier: MIT
# Author: Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-sonnet-5-5
"""kiko's ``logs.ini``: the default that is written on first start, and where the web page and the spy find the logs.

Records go through stdlib ``logging``; ``logs.ini`` (see ``kikolib.logstore``) decides where they land. The stored text
of every exchange is logged as ``kiko.bodies`` into ``logs/logs.db`` (sqlite, bounded); everything else goes to a
bounded text file and to the console. Billing is business data and never goes through here.
"""
from __future__ import annotations

import os
from pathlib import Path

from kikolib import config as kconfig
from kikolib import logstore
from kikolib.logstore import LogConfig

APP = "kiko"
INI_NAME = "logs.ini"
BODIES = "kiko.bodies"
BODIES_RETENTION_DAYS = 35

DEFAULT_INI = f"""\
# logs.ini - where kiko's logs go. Change a line, save: a running kiko picks it up within seconds.
# Show / check / edit from the command line:  python -m kikolib.logstore.cli --app kiko show
# Every backend that uses disk space has retention_days and max_mb: nothing grows without bound.

[defaults]
retention_days = 14
max_mb = 64

# The stored request and answer of every exchange (the web "Text log"). Secrets are masked (redact).
[backend.bodies]
type = sqlite
path = logs/logs.db
retention_days = {BODIES_RETENTION_DAYS}
max_mb = 10240
body = full
body_max_kb = 4096
redact = yes

# kiko's own messages as a text file (segments logs/kiko-YYYYMMDD-NNN.log, oldest removed first).
[backend.app]
type = file
path = logs/kiko.log
retention_days = 14
max_mb = 64

[backend.console]
type = stderr
level = WARNING

[logger.kiko.bodies]
level = INFO
to = bodies
propagate = no

[logger.root]
level = INFO
to = app, console
"""


def ensure(home: str | os.PathLike[str] | None = None, env: dict[str, str] | None = None) -> Path | None:
    """The ``logs.ini`` to configure with: ``<home>/logs.ini`` (the default text is written there when missing), or
    None when ``KIKO_LOGS_INI`` names one (the normal lookup then finds it). Never raises for an unwritable home."""
    env = os.environ if env is None else env
    if env.get("KIKO_LOGS_INI"):
        return None
    path = Path(home if home is not None else kconfig.config_dir()) / INI_NAME
    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(DEFAULT_INI, encoding="utf-8", newline="\n")
        except OSError:
            return None
    return path


def home_for(db_path: str | os.PathLike[str], flag_given: bool = False, env: dict[str, str] | None = None) -> Path | None:
    """The home for a database whose path is explicit (the ``--db`` flag, ``flag_given``, or ``KIKO_DB_PATH``): its
    folder, unless ``KIKO_CONFIG_DIR`` is set (then None: the config folder is the home). With a default database path
    it is None too. So a command run on an install kept in its own folder finds that install's ``logs.ini`` and
    writes its ``logs/`` there, not into ``~/.kiko``."""
    env = os.environ if env is None else env
    if env.get("KIKO_CONFIG_DIR") or not (flag_given or env.get("KIKO_DB_PATH")):
        return None
    return Path(db_path).resolve().parent


def config_file(home: str | os.PathLike[str] | None = None) -> Path | None:
    """The ``logs.ini`` in force for ``home`` (None = the built-in default)."""
    path = Path(home) / INI_NAME if home is not None else None
    return logstore.load_config(APP, path if path is not None and path.exists() else None)[1]


def config(home: str | os.PathLike[str] | None = None) -> LogConfig:
    """The logging configuration in force for ``home`` (default: the config folder); no side effects."""
    path = Path(home) / INI_NAME if home is not None else None
    return logstore.load_config(APP, path if path is not None and path.exists() else None)[0]


def bodies_db(home: str | os.PathLike[str] | None = None) -> Path | None:
    """The sqlite file that holds the stored exchanges (None when ``kiko.bodies`` is not routed to a sqlite backend)."""
    return logstore.backend_path(config(home), BODIES, "sqlite")


def app_log(home: str | os.PathLike[str] | None = None) -> Path | None:
    """The newest segment of kiko's own text log (what the spy follows); None when there is none yet."""
    return logstore.current_segment(config(home), "kiko_lite")
