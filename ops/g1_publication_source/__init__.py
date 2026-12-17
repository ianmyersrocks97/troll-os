"""One private, fixed Notes source for the trusted G1 publication driver."""
import os
import secrets
import shutil
import subprocess
import threading
import time

from . import _wire as w

__all__ = ("Fixture",)


def _resume_owned(proc):
    """Bind the suspended venv launcher and its real Python child before either runs."""
    import ctypes as ct
    from ctypes import wintypes as win

    class Basic(ct.Structure):
        _fields_ = [("process_time", ct.c_longlong), ("job_time", ct.c_longlong), ("flags", win.DWORD),
                    ("minimum", ct.c_size_t), ("maximum", ct.c_size_t), ("count", win.DWORD),
                    ("affinity", ct.c_size_t), ("priority", win.DWORD), ("scheduling", win.DWORD)]

    class Limits(ct.Structure):
        _fields_ = [("basic", Basic), ("io", ct.c_ulonglong * 6), ("memory", ct.c_size_t * 4)]

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ct.c_void_p, win.LPCWSTR]
    kernel.CreateJobObjectW.restype = win.HANDLE
    kernel.CloseHandle.argtypes = [win.HANDLE]
    kernel.SetInformationJobObject.argtypes = [win.HANDLE, ct.c_int, ct.c_void_p, win.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [win.HANDLE, win.HANDLE]
    native = ct.WinDLL("ntdll")
    native.NtResumeProcess.argtypes = [win.HANDLE]
    native.NtResumeProcess.restype = ct.c_long
    limits = Limits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    child = win.HANDLE(int(proc._handle))
    handle = kernel.CreateJobObjectW(None, None)
    w.need(handle, "Notes job unavailable")
    try:
        w.need(kernel.SetInformationJobObject(handle, 9, ct.byref(limits), ct.sizeof(limits))
               and kernel.AssignProcessToJobObject(handle, child) and native.NtResumeProcess(child) == 0,
               "Notes ownership refused")
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    return lambda: kernel.CloseHandle(handle)


def _environment(home):
    """Include only the fixed Windows runtime and private per-profile locations."""
    env = dict.fromkeys(("TMP", "TEMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME",
                         "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), str(home))
    return dict(env, SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", SYSTEMDRIVE="C:",
                PATH=str(w.PYTHON.parent) + r";C:\Windows\System32", HIVE_RESOURCE_FIXTURE="1",
                DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true", DBOS_DISABLE_TELEMETRY="true")


class Fixture:
    """Use once as a context manager. The only caller-selectable input is a recipe."""

    def __init__(self, recipe):
        w.need(type(recipe) is str and recipe in w.RECIPES, "unsupported Notes fixture")
        self._recipe = recipe
        self._lock = threading.Lock()
        self._identity = secrets.token_hex(32)
        self._home = w.location(self._identity)
        self._proc = self._job = self._seals = self._sha = self._key = self._runtime = None
        self._release = self._pid = None
        self._phase = "new"
        self._reads = self._restarts = self._children = 0
        self._cleaned = self._preserved = False

    @property
    def recipe(self):
        return self._recipe

    @property
    def job(self):
        w.need(self._job is not None, "Notes job unavailable")
        return self._job

    @property
    def audit_sha256(self):
        w.need(self._sha is not None, "Notes audit unavailable")
        return self._sha

    @property
    def evidence(self):
        """Public facts only. The full audit belongs exclusively to the trusted adapter."""
        count = self._seals["count"] if self._seals else 0
        return dict(schema="g1-publication-source-v1", recipe=self.recipe, fixture=True,
                    accepted_jobs=count // 5, receipts=count // 5, sealed_files=count,
                    audits=self._reads, restarts=self._restarts, children=self._children,
                    originals_unchanged=self._preserved, cleaned=self._cleaned,
                    model_calls=0, paid_usd=0, production_admission="BLOCKED", activation=False,
                    permanent_activation=False, release_gate="NOT_RUN")

    def stopped(self):
        proc = self._proc
        return self._phase != "active" or proc is None or proc.poll() is not None or w.stopped(self._home)

    def __enter__(self):
        with self._lock:
            w.need(self._phase == "new", "single-use fixture")
            self._phase = "starting"
            try:
                self._runtime = w.guard(self._home)
                w.directory(w.BASE.parent)
                if os.path.lexists(w.BASE):
                    w.directory(w.BASE)
                w.need(not os.path.lexists(self._home) and not os.path.lexists(self._home.with_suffix(".desktop")),
                       "Notes profile collision")
                self._start("create")
                self._phase = "active"
                return self
            except BaseException:
                self._abort()
                raise

    def _start(self, action):
        w.need(self._proc is None and w.guard(self._home) == self._runtime)
        self._key = secrets.token_bytes(32)
        self._seq = 0
        self._proc = subprocess.Popen(
            [str(w.PYTHON), "-IB", str(w.HERE / "_child.py")], cwd=w.ROOT, env=_environment(self._home),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            shell=False, close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW | 4)  # CREATE_SUSPENDED
        self._release = _resume_owned(self._proc)
        self._children += 1
        return self._exchange(action)

    def _exchange(self, action):
        w.need(w.guard(self._home) == self._runtime)
        proc, key, seq = self._proc, self._key, self._seq
        w.need(proc is not None and proc.poll() is None)
        data = dict(seq=seq, action=action)
        if not seq:
            data.update(recipe=self.recipe, identity=self._identity, runtime=self._runtime)
        else:
            data.update(job=self.job)
        request = (key if not seq else b"") + w.frame(key, b"request", data, 1024)
        ready = threading.Event()
        replies = []

        def exchange():
            try:
                proc.stdin.write(request)
                proc.stdin.flush()
                replies.append(w.unpack(proc.stdout, key, b"response", 18432))
            except Exception:
                # No unverified Notes output, local paths or diagnostics reach the driver.
                pass
            finally:
                ready.set()

        # Never borrow a publication or gateway lock, callback, queue, or event loop.
        # This bounded pipe operation also works when invoked on the observer thread.
        thread = threading.Thread(target=exchange, name="G1 Notes pipe", daemon=True)
        end = time.monotonic() + (320 if action == "create" else 120)
        thread.start()
        while not ready.wait(.2):
            w.need(not w.stopped(self._home), "STOP")
            w.need(time.monotonic() < end, "Notes read timeout")
        thread.join()
        w.need(len(replies) == 1, "Notes child refused " + action)
        reply = replies[0]
        w.need(set(reply) == {"seq", "action", "pid", "launcher", "row", "seals"}
               and type(reply["seq"]) is int and reply["seq"] == seq
               and reply["action"] == action and reply["launcher"] == proc.pid
               and type(reply["pid"]) is int and reply["pid"] > 0 and reply["pid"] != proc.pid
               and (seq == 0 or reply["pid"] == self._pid), "Notes process identity")
        self._pid = reply["pid"]
        row, seals = reply["row"], reply["seals"]
        ids = w.validate(row, self._home, self.recipe)
        w.need(set(seals) == {"tree", "seals", "count"} and w.is_hash(seals["tree"]) and w.is_hash(seals["seals"])
               and type(seals["count"]) is int and seals["count"] == 5 * len(ids))
        w.need(w.guard(self._home) == self._runtime)
        if action == "create":
            self._sha, self._job, self._seals = w.digest(row), row["job"], seals
        else:
            w.need(row["job"] == self.job and w.digest(row) == self.audit_sha256
                   and seals == self._seals, "Notes original changed")
        self._seq += 1
        return row

    def _shutdown(self):
        proc = self._proc
        row = self._exchange("close")
        proc.stdin.close()
        w.need(proc.wait(timeout=10) == 0, "Notes child shutdown failed")
        self._release_tree()
        w.need(proc.stdout.read(1) == b"", "Notes child shutdown failed")
        proc.stdout.close()
        self._proc = self._key = None
        w.need(w.snapshot(self._identity, self.recipe, row) == self._seals, "Notes original changed")

    def _release_tree(self):
        if self._release is not None:
            release, self._release = self._release, None
            w.need(release(), "Notes process cleanup failed")

    def _abort(self):
        self._phase = "failed"
        proc, self._proc, self._key = self._proc, None, None
        owned = self._release is not None
        self._release_tree()
        if proc is not None:
            if proc.poll() is None:
                if not owned:
                    # Startup failed before the suspended launcher was assigned.
                    proc.kill()
                proc.wait(timeout=10)
            proc.stdin.close()
            proc.stdout.close()

    def audit(self, job):
        with self._lock:
            w.need(w.job(job) == self.job, "foreign Notes job")
            w.need(self._phase == "active", "inactive Notes fixture")
            try:
                row = self._exchange("audit")
                self._reads += 1
                return row
            except BaseException:
                self._abort()
                raise

    def restart(self):
        with self._lock:
            w.need(self._phase == "active", "inactive Notes fixture")
            self._phase = "restarting"
            try:
                self._shutdown()
                row = self._start("restart")
                self._restarts += 1
                self._phase = "active"
                return row
            except BaseException:
                self._abort()
                raise

    def close(self):
        with self._lock:
            if self._phase == "closed":
                return
            if self._phase == "new":
                self._phase = "closed"
                return
            w.need(self._phase == "active", "Notes cleanup withheld")
            self._phase = "closing"
            try:
                self._shutdown()
                # No live child or inherited handles. Delete only the newly
                # minted, same-identity, unchanged and link-free disposable tree.
                home = self._home
                w.need(w.guard(home) == self._runtime and home == w.location(self._identity)
                       and home.parent == w.BASE and home.resolve(strict=True) == home)
                w.need(w.read(home / "publication.owner") == w.marker(self._identity, self.recipe))
                self._preserved = True
                shutil.rmtree(home)
                w.need(not os.path.lexists(home), "Notes cleanup incomplete")
                self._cleaned = True
                self._phase = "closed"
            except BaseException:
                self._abort()
                raise

    def __exit__(self, exc_type, exc, tb):
        if exc is not None and self._phase == "failed":
            return False
        self.close()
        return False
