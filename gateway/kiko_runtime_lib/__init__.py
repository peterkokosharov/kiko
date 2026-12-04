# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-4-8, claude-opus-5-5, claude-sonnet-5-5
"""kiko_runtime_lib: the library a kiko is assembled from, plus the in-process chat facade.

Assemble a kiko (a server with the proxy routes, the tray management API and a clean stop) in a few lines:

    from kiko_runtime_lib import Config, Server, run

    cfg = Config.from_args()          # or Config(home=..., port=..., models=...)
    Server(cfg).serve_forever()       # or srv = Server(cfg).start(); ...; srv.stop() when embedded
    run(home="./kiko-home", port=4000, no_auth=True)   # the same in one call (Config + serve_forever)

Everything of one kiko lives in its *home* folder: explicit ``home`` > env ``KIKO_HOME`` > ``<app folder>/data``;
``~/.kiko`` is never used unless asked for (``legacy=True``, which ``kiko-lite serve`` uses).

Talk to a gateway in-process, without any server (OpenAI-style chat, stream or not, with tools):

    from kiko_runtime_lib import Gateway

    gw = Gateway.from_config(models={"gpt-4.1": "openai/gpt-4.1", "flash": "gemini/gemini-3.8-flash"})
    answer = gw.chat({"model": "gpt-4.1", "messages": [{"role": "user", "content": "hi"}]})
"""

from __future__ import annotations

from .backend import BackendError, BackendProcess
from .config import Config, ConfigError, Resolved
from .gateway import Gateway, GatewayError, provider_table
from .runner import run
from .server import Server, ServerStopped

__all__ = ["BackendError", "BackendProcess", "Config", "ConfigError", "Gateway", "GatewayError", "Resolved",
           "Server", "ServerStopped", "provider_table", "run"]
__version__ = "0.4.0"
