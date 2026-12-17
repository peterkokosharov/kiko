# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5, claude-sonnet-5-5
"""``Server``: a kiko brought up from a ``Config`` - the serve wiring that used to live in ``kiko_lite.cli``.

    srv = Server(Config(home=..., port=0, no_auth=True)).start()   # embedded: a thread, no signals
    ...
    srv.stop()

    Server(Config.from_args()).serve_forever()                      # an app: blocks, SIGINT/SIGTERM, sd_notify

Both paths share ``_build`` (config, backend, DB or models table, app, status page, management API, shutdown
route) and ``_teardown`` (prober, pruner, billing writer flush, backend, the log handlers this Server added).
Nothing happens in the constructor.

States: new -> starting -> running -> stopping -> stopped. Only ``start`` / ``serve_forever`` move "starting" to
"running"; a ``stop()`` (or a signal, or the shutdown endpoint) that comes while starting is never lost: the
starting thread sees it, tears everything down, and ``start`` raises ``ServerStopped`` (``serve_forever``
returns).
"""
from __future__ import annotations

import hmac
import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from kikolib import config as kconfig
from kikolib import keystore
from kikolib import logs as klogs
from kikolib import server as kserver
from kikolib.server import JsonResponse, Request

from .backend import BackendProcess, read_or_create_token
from .banner import print_banner
from .config import API_TOKEN_FILE, Config, ConfigError, Resolved

CLAUDE_CLI_KEY = "CGW_TOKEN"  # key name the cgw/<alias> rows use (kiko_chain.py puts it in the env)

_STATES = ("new", "starting", "running", "stopping", "stopped")
_STOP_SIGNALS = ("SIGINT", "SIGTERM", "SIGBREAK")  # whichever exist on this OS

logger = logging.getLogger("kiko_runtime_lib.server")


class ServerStopped(RuntimeError):
    """``start()`` was interrupted by ``stop()`` / the shutdown endpoint; nothing is left running."""


# ---- root-logger handlers, shared between the Servers of one process ---------------------------------------
# setup_logging=True is for apps: kiko_lite logs through its module loggers, which only the root logger sees, so
# the handlers go there. Each one is counted: the last Server that uses it removes and closes it (no duplicated
# lines, no open log file in a home after stop). Handlers the host made itself are never touched.

_LOG_LOCK = threading.Lock()
_SHARED: dict[str, list[Any]] = {}  # key -> [handler, users, root level to restore or None]


def _norm(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.realpath(path))


def _same_file(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> bool:
    """Same file, also with another spelling (case on Windows, 8.3 names, symlinks)."""
    return _norm(a) == _norm(b)


def _acquire_console(level: int) -> str | None:
    root = logging.getLogger()
    with _LOG_LOCK:
        if "console" in _SHARED:
            _SHARED["console"][1] += 1
            return "console"
        if root.handlers:
            return None  # the host set logging up (as logging.basicConfig would leave it)
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter(klogs.FORMAT))
        old = root.level
        root.addHandler(h)
        root.setLevel(level)
        _SHARED["console"] = [h, 1, old]
        return "console"


def _acquire_file(path: Path) -> str | None:
    root = logging.getLogger()
    key = "file:" + _norm(path)
    with _LOG_LOCK:
        if key in _SHARED:
            _SHARED[key][1] += 1
            return key
        for h in root.handlers:
            if isinstance(h, logging.FileHandler) and _same_file(h.baseFilename, path):
                return None  # the host's own handler for this file
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            h = logging.FileHandler(path, encoding="utf-8")
        except OSError as e:
            logger.warning("cannot open the log file %s: %s", path, type(e).__name__)
            return None
        h.setFormatter(logging.Formatter(klogs.FORMAT))
        root.addHandler(h)
        _SHARED[key] = [h, 1, None]
        return key


def _release(key: str) -> None:
    root = logging.getLogger()
    with _LOG_LOCK:
        entry = _SHARED.get(key)
        if entry is None:
            return
        entry[1] -= 1
        if entry[1] > 0:
            return
        del _SHARED[key]
        root.removeHandler(entry[0])
        entry[0].close()
        if entry[2] is not None:
            root.setLevel(entry[2])


class Server:
    """One kiko server. ``start`` / ``stop`` for embedding, ``serve_forever`` for an app; see the module doc."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.resolved: Resolved | None = None
        self.app: Any = None
        self.backend: BackendProcess | None = None
        self.supervisor: Any = None  # db mode: the managed backends (schema v13), see supervisor.py
        self.token: str | None = None  # management token (also guards /kiko/v1/shutdown)
        self.mode: str | None = None  # "db" | "table"
        self._lock = threading.RLock()
        self._state = "new"
        self._stopped = threading.Event()
        self._listener: kserver.Server | None = None  # start(): ours; serve_forever(): the one serve() made
        self._forever = False
        self._db: Any = None
        self._page: Any = None  # status page (db mode): its port is set after the bind
        self._api: Any = None  # management API (db mode): idem
        self._pruner: klogs.Pruner | None = None
        self._resp_pruner: klogs.Pruner | None = None
        self._started_at: float | None = None
        self._torn_down = False
        self._log_keys: list[str] = []
        self._signalled = False  # a stop signal came while serve_forever was building
        self._saved_signals: dict[int, Any] = {}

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

    def _secret_chain(self, env_file: Any) -> Any:
        """env -> OS store -> the home's .env (a real env var always wins over the file)."""
        log = self.log

        def secret(name: str) -> str | None:
            before = keystore.timeout_count()
            value = keystore.get_secret(name)
            if value:
                return value
            if keystore.timeout_count() > before:
                log.warning("key %s: %s", name, keystore.NO_ANSWER)
            return env_file.get(name) or None

        secret.version = env_file.version  # type: ignore[attr-defined]  # the gateway drops cached keys on change
        return secret

    def _with_backend_token(self, secret: Callable[[str], str | None]) -> Callable[[str], str | None]:
        """The backend's token answers ``CGW_TOKEN`` first - also in front of a ``Config(secret=...)``; then the
        token of a managed (supervised) backend whose key reference names ``name``."""
        def lookup(name: str) -> str | None:
            if self.backend is not None and name == CLAUDE_CLI_KEY:
                return self.backend.token()
            if self.supervisor is not None:
                value = self.supervisor.key_value(name)
                if value:
                    return value
            return secret(name)

        version = getattr(secret, "version", None)
        if version is not None:
            lookup.version = version  # type: ignore[attr-defined]
        return lookup

    def _toml(self) -> dict[str, Any] | None:
        r = self.resolved
        return None if r is None or r.config_env is None else kconfig.load_config(r.config_env)

    def _setup_logging(self, r: Resolved) -> None:
        """stderr (unless the host has root handlers) plus the ``[logs] file`` of the home (legacy: of the process
        config dir); removed again in ``_teardown``."""
        if not self.config.setup_logging:
            return
        for key in (_acquire_console(r.log_level), _acquire_file(r.log_file) if r.log_file is not None else None):
            if key is not None:
                self._log_keys.append(key)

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
            self.backend = BackendProcess(r.claude_cli, r.claude_cli_port, r.claude_cli_token_file, r.log_dir,
                                          python=cfg.claude_cli_python, cwd=r.home)
            self.backend.start()
        master = None if r.no_auth else r.master_key
        if cfg.models is not None:
            from .gateway import Gateway, provider_table
            self.mode = "table"
            env_file = WatchedEnv(None, env_path=r.env_path)
            secret = self._with_backend_token(cfg.secret or self._secret_chain(env_file))
            self._setup_logging(r)
            gw = Gateway.from_config(cfg.models, cfg.classes, providers=provider_table(cfg.providers),
                                     secret=secret, env=dict(cfg.env_layer()), master_key=master,
                                     auth=not r.no_auth, upstream_timeout=r.upstream_timeout,
                                     probe_timeout=r.probe_timeout)
            self.app = gw.app
            self.token = r.api_token or read_or_create_token(r.home / API_TOKEN_FILE, memory_ok=True)
        else:
            self.mode = "db"
            db = Database(r.db_path)
            self._db = db
            from .supervisor import BackendSupervisor
            self.supervisor = BackendSupervisor(db, r.home, r.log_dir, cgw_script=r.claude_cli,
                                                python=cfg.claude_cli_python)
            env_file = WatchedEnv(r.db_path) if cfg.legacy else WatchedEnv(r.db_path, env_path=r.env_path)
            secret = self._with_backend_token(cfg.secret or self._secret_chain(env_file))
            self._setup_logging(r)
            if kconfig.db_cap_zero(db.settings(), self._toml()):
                self.log.warning(kconfig.CAP_ZERO_NOTE)
            if r.no_auth and r.master_key:
                self.log.warning("--no-auth given: MASTER_KEY is ignored, no client auth")
            app = build_db_app(db, master, secret=secret, env=cfg.env_layer(), auth=not r.no_auth,
                               upstream_timeout=r.upstream_timeout, probe_timeout=r.probe_timeout,
                               config_env=r.config_env)
            page = ui.install(app, db, r.db_path, r.port, env_file)  # read-only status page: GET /ui (loopback)
            token = (r.api_token if cfg.legacy
                     else (r.api_token or read_or_create_token(r.home / API_TOKEN_FILE, memory_ok=True)))
            api = management.install(app, db, r.db_path, r.port, env_file, page, token=token,
                                     config_env=r.config_env)  # tray contract: /kiko/v1/* (own token)
            api.home, api.supervisor = r.home, self.supervisor
            self.supervisor.on_change = api.on_change
            self.app, self._page, self._api = app, page, api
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
        from kiko_lite import purge  # here, not at import: kiko_lite.cli imports this package
        self._resp_pruner = purge.make_pruner(self._db.path, lambda: kconfig.value(  # [logs] log_retention_days
            "logs.log_retention_days", None if self.config.legacy else self._toml()))
        self._resp_pruner.start()  # at start, then every 6 hours
        auto = self.config.backends_autostart
        if self.supervisor is not None and (auto if auto is not None else self._forever):
            self.supervisor.start_background()  # managed backends: autostart, then a health check every 30 s

    def _bound(self, port: int) -> None:
        """After the bind: the real port (port 0) for the status page and the management status, then the banner."""
        for obj in (self._page, self._api):
            if obj is not None:
                obj.port = port
        if self.config.banner and self.resolved is not None:
            print_banner(self.config, self.resolved, port, self.mode == "db")

    def _teardown(self) -> None:
        with self._lock:
            if self._torn_down:
                return
            self._torn_down = True
            self._state = "stopping"
        try:
            for pruner in (self._pruner, self._resp_pruner):
                if pruner is not None:
                    pruner.stop()
            if self.mode == "db" and self.app is not None:
                self.app.health.stop()
                self.app.results.stop(5.0)  # write what is still queued (at most 5 s)
        finally:
            try:
                if self.supervisor is not None:
                    self.supervisor.stop_all()  # only what kiko started itself (adopted ones stay)
                if self.backend is not None:
                    self.backend.stop()
            finally:
                # kiko_lite.db.Database opens a connection per call and holds no file open: nothing to close
                for key in self._log_keys:
                    _release(key)
                self._log_keys.clear()
                with self._lock:
                    self._state = "stopped"
                self._stopped.set()

    def _begin(self) -> None:
        with self._lock:
            if self._state != "new":
                raise RuntimeError(f"a Server runs once (state: {self._state}); make a new one")
            self._state = "starting"

    def _still_starting(self) -> bool:
        """False once a stop was asked for while starting (stop(), shutdown endpoint, signal)."""
        with self._lock:
            if self._signalled and self._state == "starting":
                self._state = "stopping"
            return self._state == "starting"

    # ---- signals while serve_forever builds -----------------------------------------------------------
    # kikolib.server.serve installs its handlers only after the build (which may start the backend and wait for
    # it); until then a SIGTERM would kill the process without a teardown and leave the backend child running.

    def _on_early_signal(self, signum: int, frame: object) -> None:
        if self._signalled and self._state == "starting":  # a second one during the build: stop waiting for it
            raise KeyboardInterrupt  # (the finally still tears down); never during the teardown itself
        self._signalled = True  # signal-handler safe: just a flag; the building thread checks it

    def _install_early_signals(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            return
        for name in _STOP_SIGNALS:
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            try:
                self._saved_signals[sig] = signal.getsignal(sig)
                signal.signal(sig, self._on_early_signal)
            except (OSError, ValueError):
                self._saved_signals.pop(sig, None)

    def _restore_signals(self, only_ours: bool = False) -> None:
        for sig, old in list(self._saved_signals.items()):  # NOSONAR copy: the loop deletes entries
            if only_ours and signal.getsignal(sig) != self._on_early_signal:
                continue  # kikolib.server.serve owns it now; restored at the end
            try:
                signal.signal(sig, old if old is not None else signal.SIG_DFL)
            except (OSError, ValueError):
                pass
            if only_ours:
                del self._saved_signals[sig]

    # ---- lifecycle ----------------------------------------------------------------------------------

    def start(self) -> Server:
        """Build and serve in a background thread; returns once listening. Raises ConfigError / BackendError /
        OSError (bind) / ServerStopped (a stop() came while starting) with nothing left running."""
        self._begin()
        try:
            self._build()
            if not self._still_starting():
                raise ServerStopped("the server was stopped while starting")
            r = self.resolved
            listener = kserver.Server(self.app, r.host, r.port,  # type: ignore[union-attr]
                                      allowed_hosts=r.allowed_hosts)  # type: ignore[union-attr]
            with self._lock:
                self._listener = listener
            self._start_workers()
            listener.start()
            with self._lock:
                running = self._state == "starting"
                if running:
                    self._state = "running"
                    self._started_at = time.time()
            if not running:
                raise ServerStopped("the server was stopped while starting")
        except BaseException:
            if self._listener is not None:
                self._listener.stop()  # also when never started: then it only closes the socket
            self._teardown()
            raise
        self._bound(listener.port)
        return self

    def serve_forever(self) -> None:
        """Build and serve in this thread until SIGINT/SIGTERM (main thread), the shutdown endpoint or
        ``stop()`` from another thread; drains in-flight requests, then stops the workers. ``SystemExit(75)``
        when the RSS limit was passed (``kikolib.server.serve``). The signal handlers it set are restored when it
        returns."""
        self._begin()
        self._forever = True
        self._install_early_signals()
        try:
            self._build()
            if not self._still_starting():
                return
            self._start_workers()
            r = self.resolved
            kserver.serve(self.app, r.host, r.port, rss_limit_mb=self.config.rss_limit_mb,  # type: ignore[union-attr]
                          ready=self._ready, allowed_hosts=list(r.allowed_hosts))  # type: ignore[union-attr]
        finally:
            try:
                self._teardown()
            finally:
                self._restore_signals()

    def _ready(self, listener: kserver.Server) -> None:
        self._restore_signals(only_ours=True)  # e.g. SIGTERM on Windows, which serve() does not take over
        with self._lock:
            self._listener = listener
            go = self._state == "starting" and not self._signalled
            if go:
                self._state = "running"
                self._started_at = time.time()
            else:
                self._state = "stopping"
        if not go:
            listener.request_stop()  # not accepting yet: serve_forever() returns at once, the finally tears down
            return
        self._bound(listener.port)

    def request_stop(self) -> None:
        """Stop accepting and let ``serve_forever`` return (or run ``stop`` for ``start``); does not wait."""
        threading.Thread(target=self.stop, name="kiko-runtime-stop", daemon=True).start()

    def stop(self, timeout: float = 30.0) -> None:
        """Graceful stop: stop accepting, drain, close, stop the workers and the backend. Idempotent; must not be
        called from a request handler (use ``request_stop``). While starting, the starting thread tears down and
        this waits for it (at most ``timeout``)."""
        with self._lock:
            state, listener = self._state, self._listener
            if state in ("new", "stopped"):
                return
            self._state = "stopping"
            if state != "running":
                listener = None  # "starting": the starting thread sees "stopping"; "stopping": someone else is
        if listener is not None:
            if self._forever:
                listener.request_stop()  # serve_forever drains and tears down in its own thread
            else:
                listener.stop()
                self._teardown()
        self._stopped.wait(timeout)

    def wait(self, timeout: float | None = None) -> bool:
        """True once the server has stopped. Polls in short slices so Ctrl+C (KeyboardInterrupt) works on Windows."""
        end = None if timeout is None else time.monotonic() + timeout
        while not self._stopped.wait(0.2 if end is None else max(0.0, min(0.2, end - time.monotonic()))):
            if end is not None and time.monotonic() >= end:
                return False
        return True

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
        """State and where things are; never a key or token. "running" only between a finished start and a stop."""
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


__all__ = ["Server", "ServerStopped", "ConfigError"]
