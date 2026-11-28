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


def read_or_create_token(path: Path) -> str:
    """First line of ``path``; a new random token (0600 where the OS has modes) when missing or empty."""
    try:
        value = path.read_text(encoding="utf-8").splitlines()[0].strip()
        if value:
            return value
    except (OSError, IndexError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_hex(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(value + "\n")
    return value


class BackendProcess:
    """One child process serving HTTP on ``host:port``. ``start`` waits until the port answers."""

    def __init__(self, script: Path, port: int, token_file: Path, log_dir: Path, *, python: str | None = None,
                 host: str = "127.0.0.1", cwd: Path | None = None, ready_timeout: float = 60.0,
                 name: str = "claude-cli-gateway") -> None:
        self.script, self.port, self.token_file = Path(script), int(port), Path(token_file)
        self.log_dir, self.python, self.host = Path(log_dir), python or sys.executable, host
        self.cwd, self.ready_timeout, self.name = cwd, ready_timeout, name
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
        self.token()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_dir / LOG_NAME, "ab")
        kw: dict[str, Any] = {}
        if sys.platform == "win32":
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True  # own process group: stop() reaches the claude children too
        self._proc = subprocess.Popen(self.command(), stdin=subprocess.DEVNULL, stdout=self._log,
                                      stderr=subprocess.STDOUT, cwd=str(self.cwd or self.log_dir.parent), **kw)
        end = time.monotonic() + self.ready_timeout
        while time.monotonic() < end:
            code = self._proc.poll()
            if code is not None:
                self._close_log()
                self._proc = None
                raise BackendError(f"{self.name} exited at start (code {code}); see {self.log_dir / LOG_NAME}")
            if port_open(self.host, self.port):
                logger.info("%s running on %s:%d (pid %d)", self.name, self.host, self.port, self._proc.pid)
                return
            time.sleep(0.1)
        self.stop()
        raise BackendError(f"{self.name} did not answer on port {self.port} within {self.ready_timeout:.0f} s")

    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def stop(self, timeout: float = 10.0) -> None:
        """Stop the process tree (Windows: taskkill /T /F; POSIX: SIGTERM to the group, SIGKILL after timeout)."""
        p = self._proc
        if p is None:
            return
        if p.poll() is None:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
            else:
                import signal
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except OSError:
                    p.terminate()
            try:
                p.wait(timeout)
            except subprocess.TimeoutExpired:
                if sys.platform != "win32":
                    import signal
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except OSError:
                        pass
                p.kill()
                p.wait(5)
        self._close_log()
        logger.info("%s stopped", self.name)

    def _close_log(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    def health(self) -> dict[str, Any]:
        """Port, pid, running; never the token."""
        return {"name": self.name, "port": self.port, "pid": self.pid, "running": self.running()}
