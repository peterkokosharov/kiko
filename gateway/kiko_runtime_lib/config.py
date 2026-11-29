# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""``Config``: where a kiko keeps its files and how it serves. Precedence CLI > env > file > defaults.

The home rule (owner decision 2026-11-28): one folder, the *home*, holds everything of one kiko - ``kiko.toml``,
``kiko.db``, ``.env``, ``api-token``, ``masterkey``, ``gwtoken``, ``logs/``. It is resolved as

    explicit argument (``home=`` / ``--home``)  >  env ``KIKO_HOME``  >  ``<hosting app folder>/data``

where the hosting app folder is ``app_dir=`` or, when not given, the folder of the running main script. The
library never reads or writes ``~/.kiko``, ``%APPDATA%`` or any other home location by itself; the old
``KIKO_CONFIG_DIR`` / ``~/.kiko`` / ``KIKO_DB_PATH`` rules are used only when a caller opts in with
``legacy=True`` (``python -m kiko_lite serve`` does, so its behaviour stays as it was).

``Config(...)`` reads no environment at all; ``Config.from_env`` / ``from_args`` / ``from_namespace`` add the env
layer. ``resolve()`` turns a Config into a ``Resolved`` with every value concrete (paths, port, timeouts) or raises
``ConfigError`` with a plain message.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import os
import sys
import sysconfig
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kikolib import config as kconfig
from kikolib import keystore

HOME_ENV = "KIKO_HOME"
HOST_ENV = "KIKO_LISTEN_HOST"  # not KIKO_PORT: that one is "the port the tray talks to"
PORT_ENV = "KIKO_LISTEN_PORT"
AUTH_ENV = "KIKO_AUTH"  # "none" = home mode, as in kiko-lite
MASTER_ENV = "MASTER_KEY"
TOKEN_ENV = "KIKO_API_TOKEN"
LOG_LEVEL_ENV = "KIKO_LOG_LEVEL"
CLAUDE_CLI_ENV = "KIKO_CLAUDE_CLI"
ALLOWED_HOSTS_ENV = "KIKO_ALLOWED_HOSTS"  # extra Host names for a non-loopback bind (as kikolib.server.serve reads)
NEW_ENV = (HOME_ENV, HOST_ENV, PORT_ENV, LOG_LEVEL_ENV, CLAUDE_CLI_ENV)  # read only outside legacy mode
HOME_SUBDIR = "data"  # <app>/data: the portable default, as the live install uses apps/kiko/data
MASTER_FILE = "masterkey"  # same name kiko_chain.py uses
API_TOKEN_FILE = "api-token"
CLAUDE_CLI_TOKEN_FILE = "gwtoken"
CLAUDE_CLI_PORT = 4100


class ConfigError(ValueError):
    """A configuration that cannot run; the message is plain text for a person (never a secret)."""


def _main_dir() -> Path | None:
    main = sys.modules.get("__main__")
    f = getattr(main, "__file__", None)
    return Path(f).resolve().parent if f else None


def _norm(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.realpath(path))


def _inside_python(path: Path) -> bool:
    """True when ``path`` lies in a Python installation's own folders (stdlib, site-packages, Scripts/bin) - e.g.
    ``python -m pytest`` makes ``__main__`` live in site-packages; a home there would be lost on the next update."""
    keys = ("stdlib", "platstdlib", "purelib", "platlib", "scripts")
    roots = {v for k, v in sysconfig.get_paths().items() if k in keys}
    try:
        import site
        # only the real package folders: on Windows getsitepackages() also lists sys.prefix itself, and an app
        # may well sit next to its own (embedded) python.exe
        roots.update(p for p in [*site.getsitepackages(), site.getusersitepackages()]
                     if Path(p).name.lower() in ("site-packages", "dist-packages"))
    except (AttributeError, OSError):  # pragma: no cover - some embedded interpreters lack these
        pass
    target = _norm(path)
    for root in filter(None, roots):
        r = _norm(root)
        try:
            if os.path.commonpath([target, r]) == r:
                return True
        except ValueError:  # another drive
            continue
    return False


def _abs(path: str | os.PathLike[str]) -> Path:
    """Absolute, user-expanded (a relative path would mean something else in a child started with cwd=home)."""
    return Path(path).expanduser().resolve()


def _port(value: Any, what: str, low: int = 0) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        port = -1
    if not low <= port <= 65535:
        raise ConfigError(f"{what} must be a port number ({low}-65535), not {value!r}")
    return port


@dataclass
class Config:
    """What a kiko is told. ``None`` = not given here (the env layer, the file or the default decides)."""

    home: str | os.PathLike[str] | None = None
    app_dir: str | os.PathLike[str] | None = None  # hosting app folder; default home = <app_dir>/data
    db_path: str | os.PathLike[str] | None = None  # default: [database] path of kiko.toml, else <home>/kiko.db
    host: str | None = None
    port: int | None = None  # 0 = any free port (see Server.port)
    no_auth: bool = False  # home mode: no client key (loopback only)
    master_key: str | None = field(default=None, repr=False)
    api_token: str | None = field(default=None, repr=False)  # management token; default <home>/api-token
    upstream_timeout: float | str | None = None
    probe_timeout: float | str | None = None
    rss_limit_mb: float | None = None  # serve_forever only: graceful exit 75 over this RSS
    models: Mapping[str, str] | None = None  # table mode: client glob -> "provider/upstream-id"
    classes: Mapping[str, str] | None = None
    providers: Mapping[str, Mapping[str, Any]] | None = None  # table mode: provider entries added / replaced
    secret: Callable[[str], str | None] | None = field(default=None, repr=False)  # key name -> value
    stop_endpoint: bool = True  # POST /kiko/v1/shutdown (management token)
    claude_cli: str | os.PathLike[str] | None = None  # claude_cli_gateway.py: started as a child process
    claude_cli_port: int = CLAUDE_CLI_PORT
    claude_cli_token_file: str | os.PathLike[str] | None = None  # default <home>/gwtoken
    claude_cli_python: str | None = None  # default: this interpreter
    # schema v13 managed backends: start the autostart ones and check them every 30 s. None = only in
    # serve_forever (the app), not in an embedded start() (tests, hosts) unless asked for.
    backends_autostart: bool | None = None
    log_level: str | int | None = None
    setup_logging: bool = False  # True: stderr + [logs] file handlers on the root logger (apps, not embedders)
    log_name: str = "kiko_runtime_lib"
    name: str = "kiko"  # shown in the banner
    banner: bool = False  # print "<name> on http://host:port ..." to stdout when serving
    legacy: bool = False  # kiko-lite rules: KIKO_CONFIG_DIR / ~/.kiko, KIKO_DB_PATH, OS keystore MASTER_KEY
    env: Mapping[str, str] | None = field(default=None, repr=False)  # the env layer; None = no env layer

    # ---- constructors -------------------------------------------------------------------------------

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **overrides: Any) -> Config:
        """Env layer (``os.environ`` by default) under ``overrides`` (the CLI layer)."""
        return cls(env=dict(os.environ if env is None else env), **overrides)

    @classmethod
    def from_args(cls, argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None,
                  **fixed: Any) -> Config:
        """Command line (``sys.argv[1:]``) > env > file > defaults; sets up logging and the banner like an app."""
        args = build_parser().parse_args(argv)
        fixed.setdefault("setup_logging", True)
        fixed.setdefault("banner", True)
        return cls.from_namespace(args, env, **fixed)

    @classmethod
    def from_namespace(cls, args: argparse.Namespace, env: Mapping[str, str] | None = None,
                       **fixed: Any) -> Config:
        """From an ``argparse`` result (an existing parser, e.g. kiko-lite's ``serve``); missing attributes are
        not given. ``fixed`` are explicit field values."""
        def a(name: str) -> Any:
            return getattr(args, name, None)

        given: dict[str, Any] = {
            "home": a("home"), "db_path": a("db"), "host": a("host"), "port": a("port"),
            "no_auth": bool(a("no_auth")), "upstream_timeout": a("upstream_timeout"),
            "rss_limit_mb": a("rss_limit_mb"), "log_level": a("log_level"), "claude_cli": a("claude_cli"),
        }
        if a("claude_cli_port") is not None:
            given["claude_cli_port"] = a("claude_cli_port")
        if a("no_stop_endpoint"):
            given["stop_endpoint"] = False
        given = {k: v for k, v in given.items() if v is not None}
        given.update(fixed)
        return cls.from_env(env, **given)

    # ---- resolution ---------------------------------------------------------------------------------

    def env_layer(self) -> Mapping[str, str]:
        """The env this Config reads: ``env``; in legacy mode without one the process env (as kiko-lite always
        read it); otherwise nothing."""
        if self.env is not None:
            return self.env
        return os.environ if self.legacy else {}

    def _env(self, name: str) -> str | None:
        if self.legacy and name in NEW_ENV:
            return None  # kiko-lite serve never read these: they must not move a legacy server
        v = self.env_layer().get(name)
        return v if v not in (None, "") else None

    def allowed_hosts(self) -> list[str]:
        """Extra Host names (``KIKO_ALLOWED_HOSTS`` of the env layer) for a non-loopback bind."""
        return [h.strip() for h in (self._env(ALLOWED_HOSTS_ENV) or "").split(",") if h.strip()]

    def resolve_home(self) -> Path:
        if self.legacy:
            return _abs(kconfig.config_dir(self.env_layer()))
        if self.home is not None:
            return _abs(self.home)
        if self._env(HOME_ENV):
            return _abs(self._env(HOME_ENV))  # type: ignore[arg-type]
        if self.app_dir is not None:
            return _abs(Path(self.app_dir) / HOME_SUBDIR)
        app = _main_dir()
        if app is None:
            raise ConfigError(f"no kiko home: pass home=..., set env {HOME_ENV}, or run from an app folder "
                              f"(the home is then <app>/{HOME_SUBDIR})")
        if _inside_python(app):
            raise ConfigError(f"no kiko home: the main script runs from a Python installation ({app}); pass "
                              f"home=... / --home or set env {HOME_ENV} (a home there would be lost on an update)")
        return _abs(app / HOME_SUBDIR)

    def resolve(self, lookup_master: bool = True) -> Resolved:
        home = self.resolve_home()
        cenv = None if self.legacy else {kconfig.CONFIG_DIR_ENV: str(home)}
        file_env = self.env_layer() if self.legacy else cenv
        toml = kconfig.load_config(file_env)

        if self.db_path:  # "" (e.g. --db "") = not given
            db_path = _abs(self.db_path)
        elif self.legacy:
            db_path = _abs(kconfig.database_path(env=self.env_layer()))
        else:
            db_path = _abs(kconfig.database_path(toml, env=cenv))

        host = self.host or self._env(HOST_ENV) or kconfig.proxy_host(toml)
        if self.port is not None:
            port = _port(self.port, "port")
        elif self._env(PORT_ENV):
            port = _port(self._env(PORT_ENV), PORT_ENV)
        else:
            port = _port(kconfig.proxy_port(toml), "[proxy] port")
        cli_port = _port(self.claude_cli_port, "claude_cli_port", low=1)

        # any layer may switch home mode on (as kiko-lite always did)
        no_auth = bool(self.no_auth or (self._env(AUTH_ENV) or "").strip().lower() == "none"
                       or kconfig.value("proxy.no_auth", toml))
        refusal = kconfig.check_no_auth(host, no_auth)
        if refusal:
            raise ConfigError(refusal)

        master, no_answer = self.master_key, False
        if master is None and lookup_master:
            master, no_answer = self._find_master(home)
        if lookup_master and not master and not no_auth:
            why = f" ({keystore.NO_ANSWER})" if no_answer else ""
            if self.legacy:
                raise ConfigError("no master key: set env MASTER_KEY or store it in the OS keystore as MASTER_KEY "
                                  f"(or run with --no-auth for home mode){why}")
            raise ConfigError(f"no master key: pass master_key=..., set env {MASTER_ENV} (from_env / from_args) "
                              f"or write it to {home / MASTER_FILE} (or use no_auth / --no-auth for home mode)")

        upstream = self._seconds("proxy.upstream_timeout", self.upstream_timeout, toml)
        probe = self._seconds("proxy.probe_timeout", self.probe_timeout, toml)
        level = self.log_level if self.log_level is not None else (self._env(LOG_LEVEL_ENV) or "INFO")
        if isinstance(level, str):
            num = logging.getLevelName(level.strip().upper())
            if not isinstance(num, int):
                raise ConfigError(f"unknown log level {level!r} (DEBUG, INFO, WARNING, ERROR)")
            level = num
        cli = self.claude_cli if self.claude_cli is not None else self._env(CLAUDE_CLI_ENV)
        token = self.api_token or self._env(TOKEN_ENV)
        return Resolved(
            config=self, home=home, config_path=home / kconfig.TOML_NAME, db_path=db_path,
            env_path=home / kconfig.ENV_NAME, log_dir=home / kconfig.LOG_DIR_NAME,
            log_file=kconfig.log_file(toml, file_env), host=host, port=port, no_auth=no_auth, master_key=master,
            api_token=token, upstream_timeout=upstream, probe_timeout=probe, log_level=level,
            claude_cli=_abs(cli) if cli else None, claude_cli_port=cli_port,
            claude_cli_token_file=(_abs(self.claude_cli_token_file) if self.claude_cli_token_file
                                   else home / CLAUDE_CLI_TOKEN_FILE),
            config_env=cenv, toml=toml, allowed_hosts=tuple(self.allowed_hosts()))

    def _find_master(self, home: Path) -> tuple[str | None, bool]:
        """(master key, did the keystore time out). Legacy: env MASTER_KEY, then the OS keystore (kiko-lite).
        Otherwise: the env layer's MASTER_KEY, then ``<home>/masterkey`` - never the OS keystore."""
        if self.legacy:
            before = keystore.timeout_count()
            value = self.env_layer().get(MASTER_ENV) or keystore.get_secret(MASTER_ENV)
            return value, keystore.timeout_count() > before
        if self._env(MASTER_ENV):
            return self._env(MASTER_ENV), False
        try:
            lines = (home / MASTER_FILE).read_text(encoding="utf-8").splitlines()
            return (lines[0].strip() or None) if lines else None, False
        except OSError:
            return None, False

    @staticmethod
    def _seconds(name: str, given: Any, toml: dict[str, Any]) -> float:
        if given is None:
            return float(kconfig.value(name, toml))
        try:
            return float(kconfig.parse_value(kconfig.BY_NAME[name], given))
        except ValueError as e:
            raise ConfigError(str(e)) from None


@dataclass(frozen=True)
class Resolved:
    """Every value concrete. ``config_env`` is what kiko_lite gets to read the home's kiko.toml / .env
    ({"KIKO_CONFIG_DIR": home}); None in legacy mode (the process config dir, as kiko-lite always did)."""

    config: Config
    home: Path
    config_path: Path
    db_path: Path
    env_path: Path
    log_dir: Path
    log_file: Path | None
    host: str
    port: int
    no_auth: bool
    master_key: str | None = field(repr=False)
    api_token: str | None = field(repr=False)
    upstream_timeout: float
    probe_timeout: float
    log_level: int
    claude_cli: Path | None
    claude_cli_port: int
    claude_cli_token_file: Path
    config_env: Mapping[str, str] | None = field(repr=False)
    toml: dict[str, Any] = field(repr=False)
    allowed_hosts: tuple[str, ...] = ()

    def where(self) -> str:
        """One line for stderr: the home and where config, DB and logs are (paths only, never a value)."""
        return (f"kiko home: {self.home} (config {self.config_path}, db {self.db_path}, "
                f"logs {self.log_file or self.log_dir})")

    def replace(self, **kw: Any) -> Resolved:
        return dataclasses.replace(self, **kw)  # NOSONAR returns Resolved (dataclasses.replace keeps the type)


def build_parser(prog: str = "kiko") -> argparse.ArgumentParser:
    """The flags of an assembled kiko: kiko-lite's ``serve`` flags plus the home, logging, stop and backend ones."""
    p = argparse.ArgumentParser(prog=prog, description="kiko: Anthropic / OpenAI / Gemini API in front of other "
                                                        "providers (assembled from kiko_runtime_lib)")
    p.add_argument("--home", metavar="DIR", help=f"kiko home: config, DB, logs, tokens (default: env {HOME_ENV}, "
                                                 f"else <app folder>/{HOME_SUBDIR})")
    p.add_argument("--db", metavar="PATH", help="database file (default: [database] path of kiko.toml, else "
                                                "<home>/kiko.db)")
    p.add_argument("--host", default=None, help=f"bind address (default: env {HOST_ENV}, [proxy] host, 127.0.0.1)")
    p.add_argument("--port", type=int, default=None,
                   help=f"port, 0 = any free one (default: env {PORT_ENV}, [proxy] port, 4000)")
    p.add_argument("--no-auth", action="store_true",
                   help=f"home mode: no client key (also env {AUTH_ENV}=none); loopback only")
    p.add_argument("--upstream-timeout", default=None, metavar="SECONDS",
                   help="seconds to wait on a model for the first byte and between chunks (default: [proxy] "
                        "upstream_timeout, 300)")
    p.add_argument("--rss-limit-mb", type=float, default=None, metavar="MB",
                   help="restart gracefully (exit code 75) when the process memory passes MB")
    p.add_argument("--log-level", default=None, metavar="LEVEL", help=f"DEBUG, INFO, ... (default: env "
                                                                      f"{LOG_LEVEL_ENV}, INFO)")
    p.add_argument("--no-stop-endpoint", action="store_true",
                   help="do not serve POST /kiko/v1/shutdown (clean stop with the management token)")
    p.add_argument("--claude-cli", metavar="SCRIPT", default=None,
                   help=f"start this Claude CLI gateway script as a child process (also env {CLAUDE_CLI_ENV})")
    p.add_argument("--claude-cli-port", type=int, default=None, metavar="PORT",
                   help=f"port of the Claude CLI gateway (default {CLAUDE_CLI_PORT})")
    return p
