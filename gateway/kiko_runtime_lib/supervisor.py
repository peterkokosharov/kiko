# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""``BackendSupervisor``: the managed backends of one kiko (schema v13 ``backends`` rows with ``managed = 1``).

docs/design/2026-11-28-backends-and-routing.md sec. 3. P1 knows one launcher, ``cgw`` (the Claude CLI gateway,
``<python> -I <script> --port P --token-file F``, started through ``backend.BackendProcess`` with the scrubbed env
and ``CLAUDE_CONFIG_DIR`` = the backend's ``config_dir``). Rules checked before every start:

* M5: ``config_dir`` is NULL (the CLI's default folder) or exactly ``<home>/sessions/<backend>``; that folder is
  created private (0700; on Windows inheritance removed and only the current user granted, best effort);
* the token file lives in the home, and on Windows the home must be inside the user profile (the token file relies
  on the folder's ACL there);
* a port that already answers is *adopted* (e.g. ``tools/win/kiko_chain.py`` started the gateway itself): kiko then
  only checks it and never stops it.

Health: every ``interval`` seconds (and on demand) each managed backend gets one ``GET /v1/models`` with its token
(``kiko_lite.backend_probe``); the result goes to the ``backends`` status columns. External backends are only
tested on request (no traffic every 30 s to remote providers). Nothing here returns or logs a token.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .backend import BackendError, BackendProcess, port_open, read_or_create_token

logger = logging.getLogger("kiko_runtime_lib.supervisor")

CGW_SCRIPT_ENV = "KIKO_CGW_SCRIPT"
THREAD_NAME = "kiko-backends"


class SupervisorError(RuntimeError):
    """A start / stop that is refused; ``code`` is the management API error code."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code, self.status = code, status


def user_profile_roots() -> list[Path]:
    """Folders a token file may live in on Windows (the user profile and its AppData)."""
    roots = []
    for var in ("USERPROFILE", "LOCALAPPDATA", "APPDATA"):
        v = os.environ.get(var)
        if v:
            roots.append(Path(v))
    return roots


def _inside(path: Path, roots: list[Path]) -> bool:
    p = os.path.normcase(os.path.realpath(path))
    for r in roots:
        rr = os.path.normcase(os.path.realpath(r))
        try:
            if os.path.commonpath([p, rr]) == rr:
                return True
        except ValueError:
            continue
    return False


def make_private_dir(path: Path) -> None:
    """Create ``path`` (and parents) for one user only: mode 0700 on POSIX; on Windows inheritance is removed and
    only the current user gets full control (``icacls``, best effort, only for a folder created here)."""
    new = not path.exists()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
        return
    user = os.environ.get("USERNAME")
    if new and user:
        try:
            subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F"],
                           capture_output=True, timeout=15, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            logger.warning("could not restrict %s to the current user", path)


class BackendSupervisor:
    def __init__(self, db: Any, home: str | os.PathLike[str], log_dir: str | os.PathLike[str], *,
                 cgw_script: str | os.PathLike[str] | None = None, python: str | None = None,
                 interval: float = 30.0, ready_timeout: float = 60.0,
                 on_change: Callable[[], None] | None = None) -> None:
        self.db = db
        self.home = Path(home).resolve()
        self.log_dir = Path(log_dir)
        self.cgw_script = Path(cgw_script) if cgw_script else self.default_cgw_script()
        self.python = python
        self.interval, self.ready_timeout = interval, ready_timeout
        self.on_change = on_change or (lambda: None)
        self.procs: dict[str, BackendProcess] = {}
        self.adopted: set[str] = set()
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def default_cgw_script(self) -> Path:
        """env KIKO_CGW_SCRIPT, else the portable layout ``<app>/gateway/scripts/claude_cli_gateway.py`` (home =
        ``<app>/data``)."""
        env = os.environ.get(CGW_SCRIPT_ENV)
        if env:
            return Path(env)
        return self.home.parent / "gateway" / "scripts" / "claude_cli_gateway.py"

    # ---- files --------------------------------------------------------------------------------------------

    def token_file(self, name: str) -> Path:
        """``<home>/gwtoken`` for claude-comp (the file kiko_chain and the runtime already use), else
        ``<home>/gwtoken-<name>``."""
        from kiko_lite.backends import CLAUDE_COMP
        return self.home / ("gwtoken" if name == CLAUDE_COMP else f"gwtoken-{name}")

    def token(self, name: str) -> str:
        return read_or_create_token(self.token_file(name))

    def key_value(self, key_name: str) -> str | None:
        """The token of the managed backend whose key reference is ``env:<key_name>`` (or the bare name): the
        gateway's key lookup asks here first, so the model rows of a managed backend find its token."""
        from kiko_lite.keys import parse_key_ref
        for b in self._managed():
            try:
                src, prof, name = parse_key_ref(b.get("key_ref"))
            except ValueError:
                continue
            if prof is None and src in (None, "env") and name == key_name:
                tf = self.token_file(b["name"])
                if tf.is_file() or b["name"] in self.procs:
                    try:
                        return self.token(b["name"])
                    except OSError:
                        return None
        return None

    def _managed(self) -> list[dict[str, Any]]:
        try:
            return [b for b in self.db.list_backends() if b.get("managed")]
        except Exception:
            return []

    def _row(self, name: str) -> dict[str, Any]:
        b = self.db.get_backend(name)
        if b is None:
            raise SupervisorError("not_found", f"unknown backend {name}", 404)
        return b

    # ---- start / stop -------------------------------------------------------------------------------------

    def check_rules(self, b: dict[str, Any]) -> Path | None:
        """The rules before a start (see the module doc); returns the config folder to use (None = default)."""
        from kiko_lite.backends import BackendRuleError, check_config_dir
        if not b.get("managed"):
            raise SupervisorError("not_managed", f"backend {b['name']} is not managed by kiko")
        if b.get("launcher") != "cgw":
            raise SupervisorError("bad_launcher", f"launcher {b.get('launcher')} is not available (P1: cgw)")
        try:
            cfg = check_config_dir(b["name"], b.get("config_dir"), self.home)
        except BackendRuleError as e:
            raise SupervisorError(e.code, str(e), 400) from None
        if sys.platform == "win32" and not _inside(self.home, user_profile_roots()):
            raise SupervisorError("token_path_not_allowed", "the kiko home is outside the user profile; a backend "
                                                            "token file there is not private (refused)")
        if cfg is not None:
            make_private_dir(Path(cfg))
        return Path(cfg) if cfg is not None else None

    def start(self, name: str) -> dict[str, Any]:
        """Start one managed backend (blocks until it answers, at most ``ready_timeout``). SupervisorError when
        refused; the status columns are written either way."""
        with self._lock:
            b = self._row(name)
            if not b.get("enabled"):
                raise SupervisorError("backend_disabled", f"backend {name} is disabled")
            proc = self.procs.get(name)
            if proc is not None and proc.running():
                return self.info(name)
            cfg = self.check_rules(b)
            port = int(b.get("port") or 0)
            if port_open("127.0.0.1", port):
                self.adopted.add(name)  # someone else runs it (kiko_chain): check it, never stop it
                logger.info("backend %s: port %d already answers; adopted (not started by kiko)", name, port)
                self.check(name)
                return self.info(name)
            if not self.cgw_script.is_file():
                self.db.set_backend_status(name, "down", f"launcher script not found: {self.cgw_script}")
                raise SupervisorError("launcher_missing", f"the cgw script is not found: {self.cgw_script}")
            proc = BackendProcess(self.cgw_script, port, self.token_file(name), self.log_dir, python=self.python,
                                  cwd=self.home, ready_timeout=self.ready_timeout, name=name, config_dir=cfg,
                                  log_name=f"backend-{name}.log")
            self.db.set_backend_status(name, "starting")
            try:
                proc.start()
            except BackendError as e:
                self.db.set_backend_status(name, "down", str(e)[:200])
                self.on_change()
                raise SupervisorError("start_failed", str(e)) from None
            self.procs[name] = proc
            self.adopted.discard(name)
        self.check(name)
        return self.info(name)

    def stop(self, name: str) -> dict[str, Any]:
        with self._lock:
            self._row(name)
            proc = self.procs.pop(name, None)
            if proc is None:
                if name in self.adopted:
                    raise SupervisorError("not_started_by_kiko", f"backend {name} was not started by kiko; "
                                                                 "stop it where it was started")
                raise SupervisorError("not_running", f"backend {name} is not running")
            proc.stop()
            self.db.set_backend_status(name, "down", "stopped")
        self.on_change()
        return self.info(name)

    def stop_all(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(5.0)
        with self._lock:
            for name, proc in list(self.procs.items()):  # NOSONAR copy: the loop pops entries
                try:
                    proc.stop()
                except Exception:
                    logger.warning("backend %s did not stop cleanly", name, exc_info=True)
                self.procs.pop(name, None)

    def info(self, name: str) -> dict[str, Any]:
        proc = self.procs.get(name)
        return {"name": name, "pid": proc.pid if proc is not None else None,
                "running": bool(proc is not None and proc.running()), "adopted": name in self.adopted}

    # ---- health -------------------------------------------------------------------------------------------

    def check(self, name: str) -> dict[str, Any]:
        """One health check of a managed backend; writes and returns the probe result."""
        from kiko_lite.backend_probe import probe
        b = self._row(name)
        try:
            token = self.token(name) if (self.token_file(name).is_file() or name in self.procs) else None
        except OSError:
            token = None
        res = probe(str(b.get("base_url") or ""), token, timeout=10.0)
        self.db.set_backend_status(name, res["status"], res["error"], res["ms"])
        self.on_change()
        return res

    def check_all(self) -> None:
        for b in self._managed():
            if self._stop.is_set():
                return
            if b.get("enabled") and (b["name"] in self.procs or b["name"] in self.adopted):
                try:
                    self.check(b["name"])
                except Exception:
                    logger.warning("health check of backend %s failed", b["name"], exc_info=True)

    def autostart(self) -> None:
        """Start every enabled managed backend with ``autostart`` (errors are logged and stored, never raised)."""
        for b in self._managed():
            if self._stop.is_set():
                return
            if b.get("enabled") and b.get("autostart"):
                try:
                    self.start(b["name"])
                except SupervisorError as e:
                    logger.warning("backend %s not started: %s", b["name"], e)
                except Exception:
                    logger.exception("backend %s: start failed", b["name"])

    def start_background(self, autostart: bool = True) -> None:
        """The worker thread: autostart once, then a health check every ``interval`` seconds."""
        if self._thread is not None:
            return

        def run() -> None:
            if autostart:
                self.autostart()
            while not self._stop.wait(self.interval):
                self.check_all()

        self._stop.clear()
        self._thread = threading.Thread(target=run, name=THREAD_NAME, daemon=True)
        self._thread.start()
