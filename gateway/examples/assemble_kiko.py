# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""A whole kiko in a few lines: params from CLI / env / kiko.toml, the server, the management API, a clean stop.

    PYTHONPATH=<repo>/gateway python assemble_kiko.py --home DIR [--port 4000] [--no-auth] [--claude-cli SCRIPT]

Home (config, DB, logs, tokens): --home, else env KIKO_HOME, else <this folder>/data. Stop: Ctrl-C, SIGTERM, or
POST /kiko/v1/shutdown with the token of <home>/api-token.
"""
from kiko_runtime_lib import Config, ConfigError, Server

if __name__ == "__main__":
    try:
        Server(Config.from_args()).serve_forever()
    except ConfigError as e:
        raise SystemExit(f"kiko: {e}")
