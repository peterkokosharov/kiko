# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Keep every process a test run starts inside one box the runner can see and kill. KIT-OWNED.

What and why: round 4 of the red-team (2026-12-05) left processes behind after the test process ended: one that held
the runner's pipes for 6-9 s passed (the grace was two sequential 5 s joins), and one that held no pipe at all
(stdin/stdout/stderr = DEVNULL, close_fds) was never noticed. So run_unittest.py starts its child inside a box:
  POSIX    a new session (start_new_session): the child and everything it starts share one process group;
           after the child exited, any member still alive (os.killpg(pgid, 0)) is a process left behind.
  Windows  a job object (ctypes, stdlib): the parent assigns the child to the job BEFORE it hands the child its key
           (the child reads the key before it loads any test code, so nothing escapes the assignment); every process
           the child starts is in the job too (breakaway is not allowed); after the child exited, ActiveProcesses > 0
           is a process left behind. The job is created with KILL_ON_JOB_CLOSE, so a dying runner takes it along.
           CREATE_NEW_PROCESS_GROUP keeps console signals of the gate away from the tests and back.
A process left behind is RED (the caller decides; this module only answers alive() and kills).
Known limit (lib-kit/HANDOFF.md section 8): on POSIX a process that calls setsid() itself leaves the group and is
not seen. Standard library only (ctypes on Windows).
"""
import os
import subprocess

_JOB_BASIC_ACCOUNTING = 1
_JOB_EXTENDED_LIMITS = 9
_KILL_ON_JOB_CLOSE = 0x2000
_PROCESS_SET_QUOTA_TERMINATE = 0x0100 | 0x0001


def _win_api():
    import ctypes
    from ctypes import wintypes

    class Accounting(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                    ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                    ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

    class BasicLimits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimits), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                              ctypes.c_void_p]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    return ctypes, k32, Accounting, ExtendedLimits


class Box:
    """The process box of one test run (see module doc). Use: popen_kwargs(), attach(proc), alive(), kill()."""

    def __init__(self) -> None:
        self.pgid = 0
        self.job = None
        self.api = _win_api() if os.name == "nt" else None

    def popen_kwargs(self) -> dict:
        if os.name == "nt":
            return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        return {"start_new_session": True}

    def attach(self, proc) -> str:
        """Put proc (not yet running test code) into the box; '' or the reason it failed (the caller: RED)."""
        if os.name != "nt":
            self.pgid = proc.pid
            return ""
        ctypes, k32, _, ext_cls = self.api
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return f"CreateJobObject failed (error {ctypes.get_last_error()})"
        self.job = job
        ext = ext_cls()
        ext.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, _JOB_EXTENDED_LIMITS, ctypes.byref(ext), ctypes.sizeof(ext))
        h = k32.OpenProcess(_PROCESS_SET_QUOTA_TERMINATE, False, proc.pid)
        if not h:
            return f"OpenProcess failed (error {ctypes.get_last_error()})"
        try:
            if not k32.AssignProcessToJobObject(job, h):
                return f"AssignProcessToJobObject failed (error {ctypes.get_last_error()})"
        finally:
            k32.CloseHandle(h)
        return ""

    def alive(self) -> bool:
        """True while a process of the box is still running (call after the child itself has exited)."""
        if os.name != "nt":
            if not self.pgid:
                return False
            try:
                os.killpg(self.pgid, 0)
            except ProcessLookupError:
                return False
            except PermissionError:
                return True
            return True
        if not self.job:
            return False
        ctypes, k32, acc_cls, _ = self.api
        info = acc_cls()
        if not k32.QueryInformationJobObject(self.job, _JOB_BASIC_ACCOUNTING, ctypes.byref(info),
                                             ctypes.sizeof(info), None):
            return True
        return info.ActiveProcesses > 0

    def kill(self) -> None:
        """Kill every process of the box (the child included)."""
        try:
            if os.name != "nt":
                if self.pgid:
                    import signal
                    os.killpg(self.pgid, signal.SIGKILL)
            elif self.job:
                self.api[1].TerminateJobObject(self.job, 1)
        except OSError:
            pass

    def close(self) -> None:
        if os.name == "nt" and self.job:
            self.api[1].CloseHandle(self.job)
            self.job = None
