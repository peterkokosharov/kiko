# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: DeepSeek V4.1 Flash
"""OS thread count for a PID (plan step T0.2).

The plan's acceptance criterion is an *OS* thread count, not `threading.active_count()`: a C library
or a native extension can start a thread that Python does not know about. Linux and FreeBSD are the
gated platforms; macOS is best effort; Windows is out of scope (legacy backend, plan step T7.1).
"""
import os
import subprocess
import sys


def os_thread_count(pid=None) -> int:
    """Number of OS threads in `pid` (default: this process)."""
    pid = os.getpid() if pid is None else int(pid)
    if sys.platform.startswith("linux"):
        return len(os.listdir("/proc/%d/task" % pid))
    if sys.platform.startswith("freebsd"):
        out = subprocess.run(
            ["procstat", "-t", str(pid)], capture_output=True, text=True, timeout=10, check=True
        ).stdout
        return _rows(out)
    if sys.platform == "darwin":
        out = subprocess.run(
            ["ps", "-M", str(pid)], capture_output=True, text=True, timeout=10, check=True
        ).stdout
        return _rows(out)
    raise RuntimeError("no OS thread count for platform %r" % sys.platform)


def _rows(output: str) -> int:
    """Count data rows in `procstat -t` / `ps -M` output (first line is a header)."""
    return sum(1 for line in output.splitlines()[1:] if line.strip())
