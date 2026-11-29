# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# AI models: claude-opus-5-5
"""An optional backend child process of a kiko: the Claude CLI gateway (``claude_cli_gateway.py``, owned by rex).

Started with the same command ``tools/win/kiko_chain.py`` uses (``<python> -I <script> --port P --token-file F``),
its output goes to ``<home>/logs/claude-cli-gateway.log``, and it is stopped with its whole process tree (the
gateway runs ``claude`` children). The script itself is never read or changed here.
"""
from __future__ import annotations

import logging
import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import IO, Any

logger = logging.getLogger("kiko_runtime_lib.backend")

LOG_NAME = "claude-cli-gateway.log"


class BackendError(RuntimeError):
    """The backend could not be started (port taken, script missing, it exited, it never answered)."""


def port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _first_line(path: Path) -> str | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return (lines[0].strip() or None) if lines else None


def _private(path: Path) -> None:
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o600)  # an older, wider file too
        except OSError:
            pass


def _write_new(path: Path, value: str, flags: int) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(value + "\n")


def read_or_create_token(path: Path, *, memory_ok: bool = False) -> str:
    """First line of ``path`` (made 0600 on POSIX); else a new random token written with O_EXCL (0600). When
    another process creates the file at the same moment, its token wins. When the file cannot be written:
    ``memory_ok`` -> the new token, only for this process, with a warning; else the OSError."""
    value = _first_line(path)
    if value:
        _private(path)
        return value
    value = secrets.token_hex(32)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _write_new(path, value, os.O_EXCL)
        except FileExistsError:
            for _ in range(20):  # the other writer may not have written its line yet
                other = _first_line(path)
                if other:
                    _private(path)
                    return other
                time.sleep(0.025)
            _write_new(path, value, os.O_TRUNC)  # an empty file left from before
            _private(path)
    except OSError as e:
        if not memory_ok:
            raise
        logger.warning("cannot write %s (%s): the token is kept in memory for this run only", path,
                       type(e).__name__)
    return value


_SECRET_NAMES = {"MASTER_KEY", "CGW_TOKEN"}
# Never inherited by a backend child (docs/design/2026-11-28-backends-and-routing.md sec. 3.2): an API key beats
# the CLI login, and the owner's Claude Code points ANTHROPIC_BASE_URL at kiko (a child would call kiko again).
SCRUB_NAMES = frozenset({
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
    "CODEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN",
    "CLAUDE_CONFIG_DIR",  # set again by kiko from the backend's config_dir (or left out: the CLI's default)
})
SCRUB_PREFIXES = ("OPENAI_", "CLAUDE_CODE_USE_")  # the OpenAI key and base variables; the Bedrock, Vertex and Foundry switches


def _is_secret(name: str) -> bool:
    n = name.upper()
    if n in SCRUB_NAMES or n.startswith(SCRUB_PREFIXES):
        return True
    if n.startswith("CLAUDE_"):
        return False  # the Claude CLI's other settings (CLAUDE_CODE_* switches) stay
    return (n in _SECRET_NAMES or n.endswith("_API_KEY")
            or (n.startswith("KIKO_") and ("TOKEN" in n or n.endswith("_KEY"))))


def child_env(environ: Mapping[str, str] | None = None, config_dir: str | os.PathLike[str] | None = None
              ) -> dict[str, str]:
    """The backend's env: this process's env minus kiko's secrets (MASTER_KEY, every ``*_API_KEY``, KIKO_* tokens
    and keys, CGW_TOKEN) and minus everything that would replace the CLI login or loop back into kiko
    (``SCRUB_NAMES``, ``OPENAI_*``, ``CLAUDE_CODE_USE_*``). ``CLAUDE_CONFIG_DIR`` is ``config_dir`` when given,
    else absent (the CLI's default folder). PATH, HOME / USERPROFILE, APPDATA, LOCALAPPDATA, SYSTEMROOT, TEMP and
    the other CLAUDE_* settings are kept."""
    src = os.environ if environ is None else environ
    env = {k: v for k, v in src.items() if not _is_secret(k)}
    if config_dir is not None:
        env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    return env


class BackendProcess:
    """One child process serving HTTP on ``host:port``. ``start`` waits until the port answers."""

    def __init__(self, script: Path, port: int, token_file: Path, log_dir: Path, *, python: str | None = None,
                 host: str = "127.0.0.1", cwd: Path | None = None, ready_timeout: float = 60.0,
                 name: str = "claude-cli-gateway", config_dir: str | os.PathLike[str] | None = None,
                 log_name: str = LOG_NAME) -> None:
        # absolute: the child runs with cwd=<home>, where a relative path would point somewhere else
        self.script, self.port, self.token_file = Path(script).resolve(), int(port), Path(token_file).resolve()
        self.log_dir, self.python, self.host = Path(log_dir).resolve(), python or sys.executable, host
        self.cwd = Path(cwd).resolve() if cwd is not None else None
        self.ready_timeout, self.name = ready_timeout, name
        self.config_dir = Path(config_dir).resolve() if config_dir is not None else None  # CLAUDE_CONFIG_DIR
        self.log_name = log_name
        self._proc: subprocess.Popen[bytes] | None = None
        self._log: IO[bytes] | None = None

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    def token(self) -> str:
        return read_or_create_token(self.token_file)

    def command(self) -> list[str]:
        return [self.python, "-I", str(self.script), "--port", str(self.port), "--token-file", str(self.token_file)]

    def start(self) -> None:
        if not self.script.is_file():
            raise BackendError(f"{self.name}: script not found: {self.script}")
        if port_open(self.host, self.port):
            raise BackendError(f"{self.name}: port {self.port} is already in use")
        try:
            self.token()  # the child reads it from the file: an unwritable file is a start failure
        except OSError as e:
            raise BackendError(f"{self.name}: cannot write the token file {self.token_file} "
                               f"({type(e).__name__})") from None
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_dir / self.log_name, "ab")
        kw: dict[str, Any] = {}
        if sys.platform == "win32":
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True  # own process group: stop() reaches the claude children too
        try:
            self._proc = subprocess.Popen(self.command(), stdin=subprocess.DEVNULL, stdout=self._log,
                                          stderr=subprocess.STDOUT, cwd=str(self.cwd or self.log_dir.parent),
                                          env=child_env(config_dir=self.config_dir), **kw)
        except OSError as e:
            self._close_log()
            raise BackendError(f"{self.name}: could not start {self.python} ({type(e).__name__}: {e})") from None
        end = time.monotonic() + self.ready_timeout
        while time.monotonic() < end:
            code = self._proc.poll()
            if code is not None:
                self._close_log()
                self._proc = None
                raise BackendError(f"{self.name} exited at start (code {code}); see {self.log_dir / self.log_name}")
            if port_open(self.host, self.port):
                logger.info("%s running on %s:%d (pid %d)", self.name, self.host, self.port, self._proc.pid)
                return
            time.sleep(0.1)
        self.stop()
        raise BackendError(f"{self.name} did not answer on port {self.port} within {self.ready_timeout:.0f} s")

    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def stop(self, timeout: float = 10.0) -> None:
        """Stop the process tree, also when the gateway itself already died (its claude children may live on).
        POSIX: SIGTERM to the process group, SIGKILL to the group after ``timeout`` (the group outlives a dead
        leader). Windows: taskkill /T /F; the children of a gateway that already exited cannot be found that way
        (Windows keeps no tree of a dead parent) - see the README."""
        p = self._proc
        if p is None:
            return
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)  # we hold the handle:
            # the PID cannot be reused by another process meanwhile
        else:
            self._killpg(p.pid, "SIGTERM")
            if p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        try:
            p.wait(timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)
        if sys.platform != "win32":
            self._killpg(p.pid, "SIGKILL")  # whatever of the group ignored SIGTERM
        self._close_log()
        logger.info("%s stopped", self.name)

    @staticmethod
    def _killpg(pgid: int, name: str) -> None:
        import signal
        try:
            os.killpg(pgid, getattr(signal, name))
        except OSError:  # ProcessLookupError: the group is gone
            pass

    def _close_log(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    def health(self) -> dict[str, Any]:
        """Port, pid, running; never the token."""
        return {"name": self.name, "port": self.port, "pid": self.pid, "running": self.running()}
