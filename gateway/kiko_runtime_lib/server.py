# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""``Server``: a kiko brought up from a ``Config`` - the serve wiring that used to live in ``kiko_lite.cli``.

    srv = Server(Config(home=..., port=0, no_auth=True)).start()   # embedded: a thread, no signals
    ...
    srv.stop()

    Server(Config.from_args()).serve_forever()                      # an app: blocks, SIGINT/SIGTERM, sd_notify

Both paths share ``_build`` (config, backend, DB or models table, app, status page, management API, shutdown
route) and ``_teardown`` (prober, pruner, billing writer flush, backend). Nothing happens in the constructor.
"""
from __future__ import annotations

import hmac
import logging
import os
import sys
import threading
import time
from typing import Any

from kikolib import config as kconfig
from kikolib import keystore
from kikolib import logs as klogs
from kikolib import server as kserver
from kikolib.server import JsonResponse, Request

from .backend import BackendProcess, read_or_create_token
from .config import API_TOKEN_FILE, Config, ConfigError, Resolved

CLAUDE_CLI_KEY = "CGW_TOKEN"  # key name the cgw/<alias> rows use (kiko_chain.py puts it in the env)

_STATES = ("new", "starting", "running", "stopping", "stopped")


class Server:
    """One kiko server. ``start`` / ``stop`` for embedding, ``serve_forever`` for an app; see the module doc."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.resolved: Resolved | None = None
        self.app: Any = None
        self.backend: BackendProcess | None = None
        self.token: str | None = None  # management token (also guards /kiko/v1/shutdown)
        self.mode: str | None = None  # "db" | "table"
        self._lock = threading.RLock()
        self._state = "new"
        self._stopped = threading.Event()
        self._listener: kserver.Server | None = None  # start(): ours; serve_forever(): the one serve() made
        self._forever = False
        self._db: Any = None
        self._pruner: klogs.Pruner | None = None
        self._started_at: float | None = None
        self._torn_down = False

    # ---- properties ---------------------------------------------------------------------------------

    @property
    def host(self) -> str | None:
        if self._listener is not None:
            return self._listener.host
        return self.resolved.host if self.resolved else None

    @property
    def port(self) -> int | None:
        if self._listener is not None:
            return self._listener.port
        return self.resolved.port if self.resolved else None

    @property
    def url(self) -> str | None:
        return f"http://{self.host}:{self.port}" if self.port else None  # NOSONAR - own loopback listener

    @property
    def log(self) -> logging.Logger:
        return logging.getLogger(self.config.log_name)

    # ---- build --------------------------------------------------------------------------------------

    def _secret_chain(self, r: Resolved, env_file: Any) -> Any:
        """env -> OS store -> the home's .env (a real env var always wins over the file); the backend token first."""
        log = self.log

        def secret(name: str) -> str | None:
            if self.backend is not None and name == CLAUDE_CLI_KEY:
                return self.backend.token()
            before = keystore.timeout_count()
            value = keystore.get_secret(name)
            if value:
                return value
            if keystore.timeout_count() > before:
                log.warning("key %s: %s", name, keystore.NO_ANSWER)
            return env_file.get(name) or None

        secret.version = env_file.version  # type: ignore[attr-defined]  # the gateway drops cached keys on change
        return secret

    def _toml(self) -> dict[str, Any] | None:
        r = self.resolved
        return None if r is None or r.config_env is None else kconfig.load_config(r.config_env)

    def _setup_logging(self, r: Resolved) -> None:
        if not self.config.setup_logging:
            return
        if self.config.legacy:
            klogs.setup_logging(r.log_level)  # console, plus the file of [logs] file (process config dir)
            return
        logging.basicConfig(level=r.log_level, format=klogs.FORMAT)
        if r.log_file is not None:
            klogs.add_file_handler(r.log_file)

    def _build(self) -> None:
        from kiko_lite import management, ui  # here, not at import: kiko_lite.cli imports this package
        from kiko_lite.db import Database
        from kiko_lite.keys import WatchedEnv
        from kiko_lite.resolver import build_db_app

        cfg = self.config
        r = cfg.resolve()
        self.resolved = r
        print(r.where(), file=sys.stderr, flush=True)
        if r.claude_cli is not None:
            self.backend = BackendProcess(r.claude_cli, cfg.claude_cli_port, r.claude_cli_token_file, r.log_dir,
                                          python=cfg.claude_cli_python, cwd=r.home)
            self.backend.start()
        master = None if r.no_auth else r.master_key
        if cfg.models is not None:
            from .gateway import Gateway, provider_table
            self.mode = "table"
            env_file = WatchedEnv(None, env_path=r.env_path)
            secret = cfg.secret or self._secret_chain(r, env_file)
            self._setup_logging(r)
            gw = Gateway.from_config(cfg.models, cfg.classes, providers=provider_table(cfg.providers),
                                     secret=secret, env=dict(cfg.env) if cfg.env is not None else {},
                                     master_key=master, auth=not r.no_auth,
                                     upstream_timeout=r.upstream_timeout, probe_timeout=r.probe_timeout)
            self.app = gw.app
            self.token = r.api_token or read_or_create_token(r.home / API_TOKEN_FILE)
        else:
            self.mode = "db"
            db = Database(r.db_path)
            self._db = db
            env_file = WatchedEnv(r.db_path) if cfg.legacy else WatchedEnv(r.db_path, env_path=r.env_path)
            secret = cfg.secret or self._secret_chain(r, env_file)
            self._setup_logging(r)
            if kconfig.db_cap_zero(db.settings(), self._toml()):
                self.log.warning(kconfig.CAP_ZERO_NOTE)
            if r.no_auth and r.master_key:
                self.log.warning("--no-auth given: MASTER_KEY is ignored, no client auth")
            app = build_db_app(db, master, secret=secret, auth=not r.no_auth, upstream_timeout=r.upstream_timeout,
                               probe_timeout=r.probe_timeout, config_env=r.config_env)
            page = ui.install(app, db, r.db_path, r.port, env_file)  # read-only status page: GET /ui (loopback)
            token = r.api_token if cfg.legacy else (r.api_token or read_or_create_token(r.home / API_TOKEN_FILE))
            api = management.install(app, db, r.db_path, r.port, env_file, page, token=token,
                                     config_env=r.config_env)  # tray contract: /kiko/v1/* (own token)
            self.app = app
            self.token = api.token
        if cfg.stop_endpoint:
            self.app.route("POST", "/kiko/v1/shutdown")(self._shutdown_route)

    def _start_workers(self) -> None:
        if self.mode != "db":
            return
        self.app.results.start()  # background writer of the billing and text rows (flushed in _teardown)
        self.app.health.start()  # background prober (setting health_check_interval; 0 = off)
        if self.config.legacy:
            days = lambda: kconfig.value("logs.retention_days")  # noqa: E731
        else:
            days = lambda: kconfig.value("logs.retention_days", self._toml())  # noqa: E731
        self._pruner = klogs.Pruner(self._db.prune_logs, days)  # [logs] retention_days
        self._pruner.start()  # at start, then once a day

    def _banner(self, port: int | None) -> None:
        if self.config.banner and self.resolved is not None:
            r = self.resolved
            extra = f"  status page: http://127.0.0.1:{port}/ui" if self.mode == "db" else ""
            print(f"{self.config.name} on http://{r.host}:{port}  db={r.db_path if self.mode == 'db' else '-'}"
                  f"{extra}", flush=True)

    def _teardown(self) -> None:
        with self._lock:
            if self._torn_down:
                return
            self._torn_down = True
        try:
            if self._pruner is not None:
                self._pruner.stop()
            if self.mode == "db" and self.app is not None:
                self.app.health.stop()
                self.app.results.stop(5.0)  # write what is still queued (at most 5 s)
        finally:
            try:
                if self.backend is not None:
                    self.backend.stop()
            finally:
                with self._lock:
                    self._state = "stopped"
                self._stopped.set()

    def _begin(self) -> None:
        with self._lock:
            if self._state != "new":
                raise RuntimeError(f"a Server runs once (state: {self._state}); make a new one")
            self._state = "starting"

    # ---- lifecycle ----------------------------------------------------------------------------------

    def start(self) -> Server:
        """Build and serve in a background thread; returns once listening. Raises ConfigError / BackendError /
        OSError (bind) with nothing left running."""
        self._begin()
        try:
            self._build()
            self._listener = kserver.Server(self.app, self.resolved.host, self.resolved.port)  # type: ignore[union-attr]
            self._start_workers()
            self._listener.start()
        except BaseException:
            if self._listener is not None:
                self._listener.close()
            self._teardown()
            raise
        with self._lock:
            self._state = "running"
            self._started_at = time.time()
        self._banner(self._listener.port)
        return self

    def serve_forever(self) -> None:
        """Build and serve in this thread until SIGINT/SIGTERM (main thread), the shutdown endpoint or
        ``stop()`` from another thread; drains in-flight requests, then stops the workers. ``SystemExit(75)``
        when the RSS limit was passed (``kikolib.server.serve``)."""
        self._begin()
        self._forever = True
        try:
            self._build()
            r = self.resolved
            self._banner(r.port)  # type: ignore[union-attr]
            self._start_workers()
            kserver.serve(self.app, r.host, r.port, rss_limit_mb=self.config.rss_limit_mb,  # type: ignore[union-attr]
                          ready=self._ready)
        finally:
            self._teardown()

    def _ready(self, listener: kserver.Server) -> None:
        with self._lock:
            self._listener = listener
            self._state = "running"
            self._started_at = time.time()

    def request_stop(self) -> None:
        """Stop accepting and let ``serve_forever`` return (or run ``stop`` for ``start``); does not wait."""
        threading.Thread(target=self.stop, name="kiko-runtime-stop", daemon=True).start()

    def stop(self, timeout: float = 30.0) -> None:
        """Graceful stop: stop accepting, drain, close, stop the workers and the backend. Idempotent; must not be
        called from a request handler (use ``request_stop``)."""
        with self._lock:
            state, listener = self._state, self._listener
            if state in ("new", "stopped"):
                return
            if state == "stopping":
                listener = None  # someone else is stopping it: just wait
            else:
                self._state = "stopping"
        if listener is not None:
            if self._forever:
                listener.request_stop()  # serve_forever drains and tears down in its own thread
            else:
                listener.stop()
                self._teardown()
        self._stopped.wait(timeout)

    def wait(self, timeout: float | None = None) -> bool:
        """True once the server has stopped."""
        return self._stopped.wait(timeout)

    def __enter__(self) -> Server:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # ---- command API --------------------------------------------------------------------------------

    def _shutdown_route(self, req: Request) -> JsonResponse:
        from kiko_lite import management
        denied = management._loopback(req)
        if denied is not None:
            return denied
        supplied = req.headers.get("authorization", "")
        supplied = supplied[7:].strip() if supplied[:7].lower() == "bearer " else req.headers.get("x-api-key", "").strip()
        if not supplied or not self.token or not hmac.compare_digest(supplied.encode(), self.token.encode()):
            return management._err(401, "unauthorized", "invalid management token")
        self.log.warning("shutdown requested over the management API")
        self.request_stop()
        return JsonResponse({"stopping": True}, headers={"Cache-Control": "no-store", "Connection": "close"})

    def health(self) -> dict[str, Any]:
        """State and where things are; never a key or token."""
        with self._lock:
            state, started = self._state, self._started_at
        r = self.resolved
        return {
            "status": state,
            "name": self.config.name,
            "url": self.url if state == "running" else None,
            "host": self.host,
            "port": self.port,
            "pid": os.getpid(),
            "uptime_s": int(time.time() - started) if started and state == "running" else 0,
            "mode": self.mode,
            "home": str(r.home) if r else None,
            "db_path": str(r.db_path) if r and self.mode == "db" else None,
            "backend": self.backend.health() if self.backend is not None else None,
        }

    def client(self) -> Any:
        """An in-process ``kiko_runtime_lib.Gateway`` over this server's app (chat without HTTP)."""
        from .gateway import Gateway
        if self.app is None:
            raise RuntimeError("the server is not built yet: call start() first")
        return Gateway(self.app)


__all__ = ["Server", "ConfigError"]
