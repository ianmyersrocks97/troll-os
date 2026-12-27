"""Tie a HIVE-owned, closed local worker and descendants to one request."""
from __future__ import annotations

import contextlib
from concurrent.futures import ThreadPoolExecutor, wait
import os
import signal
import subprocess
import time

from .execution import cancelled, stopped

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


@contextlib.contextmanager
def launch(command, directory, env, *, max_mib, max_processes=128,
           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL):
    """Only fixed, trusted adapters call this. No user programs or shell."""
    child = job = None
    options = {"start_new_session": True}
    if os.name == "nt":
        import ctypes
        from scaffold.sandbox import runner
        options = {"creationflags": subprocess.CREATE_NO_WINDOW | 0x4}  # CREATE_SUSPENDED
        api = runner._k32()
        job = runner._create_job(max_mib, max_processes)
    try:
        child = subprocess.Popen([str(p) for p in command], stdin=stdin, stdout=stdout, stderr=stderr,
                                 cwd=directory, env=env, **options)
        if job is not None:
            handle = int(child._handle)
            if (not api.AssignProcessToJobObject(job, handle)
                    or ctypes.windll.ntdll.NtResumeProcess(ctypes.c_void_p(handle))):
                child.kill()
                raise OSError("Worker isolation failed.")
        yield child
    finally:
        if job is not None:
            try:
                # A launcher may exit before its descendants finish releasing
                # files. Wait for the entire owned job before deleting scratch.
                api.TerminateJobObject(job, 1)
                accounting = runner._ACCOUNTING()
                until = time.monotonic() + 10
                while time.monotonic() < until:
                    if not api.QueryInformationJobObject(job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                        break
                    if not accounting.ActiveProcesses:
                        break
                    time.sleep(.02)
            finally:
                api.CloseHandle(job)
        elif child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=15)


def captured(command, directory, env, timeout, *, data=None, check=cancelled, max_mib=8192,
             max_processes=128):
    """Allow cancellation even if a child stalls while reading a full pipe.

    The lease exits before joining the I/O worker, unblocking communicate on
    Windows as well as POSIX. Keep the cancellation callback on the job thread.
    """
    stopped(check)
    deadline = time.monotonic() + timeout
    stdin = subprocess.PIPE if data is not None else subprocess.DEVNULL
    with ThreadPoolExecutor(max_workers=1) as io:
        with launch(command, directory, env, max_mib=max_mib, max_processes=max_processes, stdin=stdin,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            result = io.submit(proc.communicate, data)
            while True:
                stopped(check)
                left = deadline - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired(proc.args, timeout)
                if wait((result,), timeout=min(.1, left)).done:
                    out, err = result.result()
                    stopped(check)
                    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
