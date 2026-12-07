# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: DeepSeek V4.1 Flash
"""Runtime thread-count gate (plan step T0.2).

A bare import of the library and of the app must leave the process with exactly one OS thread. The
count is taken inside the child process (`/proc/self/task`, `procstat -t`, `ps -M`), so there is no
race between "process started" and "parent reads the count". Windows is skipped: it keeps the legacy
threaded backend by design (plan step T7.1).
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

if __package__:
    from .threads import os_thread_count
else:  # direct execution
    from threads import os_thread_count

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows keeps the legacy threaded backend (plan step T7.1)"
)

GATEWAY = Path(__file__).resolve().parents[2]

CHILD = textwrap.dedent(
    r"""
    import os
    import subprocess
    import sys
    import threading
    import time

    import kikolib

    module = os.environ.get("KIKO_IMPORT_MODULE", "")
    if module:
        __import__(module)

    if os.environ.get("KIKO_PLANT_THREAD") == "1":
        stop = threading.Event()
        threading.Thread(target=stop.wait, daemon=True).start()
        while threading.active_count() < 2:
            time.sleep(0.01)

    if sys.platform.startswith("linux"):
        n = len(os.listdir("/proc/self/task"))
    elif sys.platform.startswith("freebsd"):
        out = subprocess.run(["procstat", "-t", str(os.getpid())],
                             capture_output=True, text=True, check=True).stdout
        n = sum(1 for line in out.splitlines()[1:] if line.strip())
    else:
        out = subprocess.run(["ps", "-M", str(os.getpid())],
                             capture_output=True, text=True, check=True).stdout
        n = sum(1 for line in out.splitlines()[1:] if line.strip())

    print("THREADS=%d" % n)
    """
)


def run_child(module="kikolib", plant=False, timeout=90) -> int:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(GATEWAY) + os.pathsep + env.get("PYTHONPATH", "")
    env["KIKO_IMPORT_MODULE"] = module
    env["KIKO_PLANT_THREAD"] = "1" if plant else "0"
    proc = subprocess.run(
        [sys.executable, "-c", CHILD],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert proc.returncode == 0, "child failed:\n%s" % proc.stderr
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith("THREADS="):
            return int(line.split("=", 1)[1])
    raise AssertionError("child printed no THREADS= line:\n%s" % proc.stdout)


def test_bare_kikolib_import_is_single_threaded():
    assert run_child("kikolib") == 1


def test_bare_kiko_lite_app_import_is_single_threaded():
    assert run_child("kiko_lite.app") == 1


def test_planted_thread_is_detected():
    assert run_child("kikolib", plant=True) == 2


def test_probe_reports_at_least_one_thread():
    assert os_thread_count() >= 1
