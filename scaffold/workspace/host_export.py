"""W17. One disposable Windows export. Only the trusted Pilot driver holds Desktop."""
from __future__ import annotations

import ctypes
import json
import os
import re
import stat
import subprocess
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes as win
from pathlib import Path

from scaffold.runner import file_primitives as files, stage_receipt as stage
from scaffold.runner.site_recipe import BASE, LEDGER, SCOPES, archive, digest, require, sha

PILOT = (r"D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe", "-IB", "-S",
         str(Path(__file__).with_name("test_host_export.py")), "pilot")

PACKET = LEDGER / "packets/W17/a1"
PS = Path("C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
DLL = Path("C:/Windows/Microsoft.NET/assembly/GAC_MSIL/System.IO.Compression/"
           "v4.0_4.0.0.0__b77a5c561934e089/System.IO.Compression.dll")
PINS = ((PS, "95ce2acbc6cd9d7f4a22759d39a8d40fc2a53ceeecf068ef856849f0d2076961"),
        (DLL, "3aa72611a1fdc07e6f0057bbba031fa32b7db3b6d9ae0cbe9d1e4820b58180ad"))
# No parameters or payload interpolation. Hash the exact name and bytes of each
# member in central directory order. Never send names or content to the console.
CHECKER = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
$loaded = [IO.Compression.ZipArchive].Assembly.Location
if ($loaded -ine 'C:\Windows\Microsoft.NET\assembly\GAC_MSIL\System.IO.Compression\v4.0_4.0.0.0__b77a5c561934e089\System.IO.Compression.dll' -or
    (Get-FileHash -Algorithm SHA256 -LiteralPath $loaded).Hash -ne '3aa72611a1fdc07e6f0057bbba031fa32b7db3b6d9ae0cbe9d1e4820b58180ad') {throw 'pin'}
$f = [IO.File]::OpenRead([IO.Path]::Combine([Environment]::CurrentDirectory, 'preview.zip'))
try {
    if ($f.Length -gt 4096) {throw 'size'}
    $z = [IO.Compression.ZipArchive]::new($f, [IO.Compression.ZipArchiveMode]::Read)
    try {
        if ($z.Entries.Count -ne 5) {throw 'count'}
        foreach ($e in $z.Entries) {
            if ($e.Length -lt 1 -or $e.Length -gt 1024) {throw 'entry'}
            $s = $e.Open()
            $h = [Security.Cryptography.SHA256]::Create()
            try {
                $n = $h.ComputeHash([Text.Encoding]::UTF8.GetBytes($e.FullName))
                $b = $h.ComputeHash($s)
                [Console]::WriteLine([BitConverter]::ToString($n + $b).Replace('-','').ToLowerInvariant())
            } finally { $h.Dispose(); $s.Dispose() }
        }
    } finally { $z.Dispose() }
} finally { $f.Dispose() }
"""
COMMAND = (str(PS), "-NoProfile", "-NonInteractive", "-NoLogo", "-Command", CHECKER)
SAVE, VERIFY = "create_preview_zip", "read_preview_zip_dotnet"
TTL = 20


def _folder(path):
    info = stage._directory(path)
    require(str(path.resolve(strict=True)) == str(path) and info.st_ino, "folder")
    return info.st_dev, info.st_ino, info.st_ctime_ns


def _apps():
    stamps = []
    for path, pin in PINS:
        _folder(path.parent)
        # These installed system files already have Windows servicing links.
        info = path.lstat()
        stamp = files._identity(info)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == (2 if path == PS else 4)
                and 0 < info.st_size <= 6_000_000 and str(path.resolve(strict=True)) == str(path)
                and sha(path.read_bytes()) == pin and files._identity(path.lstat()) == stamp, "checker")
        stamps.append((str(path), pin, stamp))
    return stamps


def _plain_stream(path):
    """Reject extra NTFS data streams, even when the ordinary bytes still match."""
    class Stream(ctypes.Structure):
        _fields_ = [("size", ctypes.c_longlong), ("name", win.WCHAR * 296)]

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    first, more = api.FindFirstStreamW, api.FindNextStreamW
    first.argtypes = [win.LPCWSTR, win.DWORD, ctypes.POINTER(Stream), win.DWORD]
    first.restype = win.HANDLE
    more.argtypes = [win.HANDLE, ctypes.POINTER(Stream)]
    api.FindClose.argtypes = [win.HANDLE]
    stream = Stream()
    handle = first(str(path), 0, ctypes.byref(stream), 0)
    if handle == win.HANDLE(-1).value:
        require(ctypes.get_last_error() == 38 and path.is_dir(), "streams")
        return
    try:
        require(stream.name == "::$DATA" and not more(handle, ctypes.byref(stream))
                and ctypes.get_last_error() == 38, "alternate stream")
    finally:
        api.FindClose(handle)


@contextmanager
def owned(argv, cwd, env, *, pipe=False, before_resume=None):
    """W05/runner Windows pattern. Assign suspended, kill the tree on close, reap the child."""
    if pipe:
        require(argv == PILOT and cwd.parent == LEDGER / "packets/W15-WORKSPACE/a1"
                and re.fullmatch("desk-[a-z0-9_]{8}", cwd.name), "driver")
    else:
        require(argv == COMMAND and cwd.parent.parent == PACKET and cwd.name == "Windows-Preview"
                and env == environment(cwd.parent / "private") and before_resume is not None, "checker")
    class Basic(ctypes.Structure):
        _fields_ = [("user", ctypes.c_longlong), ("job", ctypes.c_longlong), ("flags", win.DWORD),
                    ("minimum", ctypes.c_size_t), ("maximum", ctypes.c_size_t), ("count", win.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", win.DWORD), ("schedule", win.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_ulonglong * 6), ("memory", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.argtypes, k.CreateJobObjectW.restype = [ctypes.c_void_p, win.LPCWSTR], win.HANDLE
    k.SetInformationJobObject.argtypes = [win.HANDLE, ctypes.c_int, ctypes.c_void_p, win.DWORD]
    k.AssignProcessToJobObject.argtypes = [win.HANDLE, win.HANDLE]
    k.TerminateJobObject.argtypes = [win.HANDLE, win.UINT]
    k.CloseHandle.argtypes = [win.HANDLE]
    resume = ctypes.WinDLL("ntdll").NtResumeProcess
    resume.argtypes, resume.restype = [win.HANDLE], ctypes.c_long
    job, limits, proc = k.CreateJobObjectW(None, None), Extended(), None
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    require(job, "job")
    try:
        require(k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)), "job limit")
        proc = subprocess.Popen(argv, cwd=cwd, env=env, creationflags=subprocess.CREATE_NO_WINDOW | 4,
                                stdin=subprocess.PIPE if pipe else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        require(k.AssignProcessToJobObject(job, int(proc._handle)), "assign job")
        if before_resume:
            before_resume()
        require(resume(int(proc._handle)) == 0, "resume")
        timer = threading.Timer(75 if pipe else 12, k.TerminateJobObject, (job, 1))
        timer.start()
        try:
            yield proc
        finally:
            timer.cancel()
            timer.join()
    finally:
        k.CloseHandle(job)
        if proc:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            for channel in (proc.stdin, proc.stdout, proc.stderr):
                if channel:
                    channel.close()


def environment(profile):
    env = dict(SYSTEMROOT="C:\\Windows", WINDIR="C:\\Windows", SYSTEMDRIVE="C:",
               OS="Windows_NT", PROCESSOR_ARCHITECTURE="AMD64",
               PATH=str(PS.parent) + ";C:\\Windows\\System32", PSModulePath=str(PS.parent / "Modules"),
               PSModuleAnalysisCachePath=str(profile / "module.cache"), POWERSHELL_TELEMETRY_OPTOUT="1",
               DO_NOT_TRACK="1")
    env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                              "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"), str(profile)))
    return env


def proof_digest(manifest):
    expected = "".join(sha(n.encode()) + manifest[n] + "\r\n" for n in sorted(manifest)).encode("ascii")
    require(len(manifest) == 5, "count")
    return sha(expected)


def proof(output, manifest):
    require(type(output) is bytes and len(output) == 650 and sha(output) == proof_digest(manifest), "readback")
    return sha(output)


def current(desk):
    """Only inside the isolated W15 child. Never trust displayed job state."""
    raw, result = desk.archive()
    job, view = desk.inspect(status=True)
    require(job["state"] == "VERIFIED" and job["cursor"] == 2, "incomplete")
    return dict(name=desk.name, ticket=desk.ticket.copy(), task=view["task"]["sha256"],
                binding=view["binding"]["digest"], tools=job["tools"]["snapshot_revision"],
                manifest=SCOPES[desk.name][0], result=result, zip=sha(raw)), raw


def permit(owner, desk, description, grant):
    """Recheck live W15 work and W08's typed W04 decision on each operation."""
    require(type(grant) is stage.Grant and grant.operation in (SAVE, VERIFY)
            and grant.work_id == "HX-W17" and grant.vault_ref is None and grant.active()
            and description == current(desk)[0], "approval")
    owner._check(grant)
    owner._permit(grant)
    owner._check(grant)
    require(description == current(desk)[0] and grant.active(), "changed")


class Desktop:
    """Exclusive trusted parent. No RPC to program selection, paths or grant issuance."""

    def __init__(self, root, here, name, sample):
        require(type(root) is type(PACKET) and str(root.parent) == str(PACKET)
                and re.fullmatch("export-[a-z0-9_]{8}", root.name)
                and type(here) is type(PACKET) and str(here.parent) == str(LEDGER / "packets/W15-WORKSPACE/a1")
                and re.fullmatch("desk-[a-z0-9_]{8}", here.name), "scratch")
        self.root, self.here, self.name, self.sample = root, here, name, sample
        self.folder, self.profile = root / "Windows-Preview", root / "private"
        self.target = self.folder / "preview.zip"
        self.manifest = {n: sha(b) for n, b in sample.items()}
        require(digest(self.manifest) == SCOPES[name][0], "sample")
        _folder(root)
        _folder(here)
        require(not any(root.iterdir()), "new scratch")
        self.folder.mkdir()
        self.profile.mkdir()
        self.parents = self._folders()
        self.apps = _apps()
        self.bound = self.saved = self.verified = self.pending = None
        self.creates = self.launches = self.reaped = self.decisions = 0
        self.pilot = None
        self.cancel()

    def _folders(self):
        return [_folder(p) for p in (self.here, self.root, self.profile, self.folder)]

    def cancel(self):
        if self.pending is not None:
            self.pending.revoke()
        self.pending = self.intent = None
        self.deadline = 0

    def _live(self):
        require(self.parents == self._folders() and str(self.target) == str(self.root / "Windows-Preview/preview.zip"),
                "scope")
        _folder(self.here / "state")
        for path in (BASE, LEDGER, PACKET, self.root, self.here, self.here / "state"):
            try:
                (path / "STOP").lstat()
            except FileNotFoundError:
                continue
            raise ValueError("stopped")

    def switch(self, key, description, raw):
        """Called only by the trusted keyboard driver after an independent X event."""
        self.cancel()
        self._live()
        require(type(key) is str and key == "x" and type(raw) is bytes and 0 < len(raw) <= 4096
                and description["name"] == self.name and description["zip"] == sha(raw)
                and description["manifest"] == digest(self.manifest)
                and description["ticket"]["name"] == self.name, "sample")
        archive(raw, self.sample)
        witness = digest(description)
        require(self.bound in (None, witness), "project changed")
        self.bound, self.raw = witness, raw
        self.intent = VERIFY if self.saved else SAVE
        self.deadline = time.monotonic() + TTL
        return self.intent

    def _digest(self, operation, expiry):
        return digest(["HX-W17", self.bound, operation, self.parents, str(self.target), self.apps, COMMAND,
                       self.saved if operation == VERIFY else None, sha(self.raw), self.manifest, expiry])

    def confirm(self, key):
        """One new host approval. A presentation state or request cannot construct this."""
        try:
            require(type(key) is str and key in ("w", "v") and self.intent == {"w": SAVE, "v": VERIFY}[key]
                    and self.pending is None and time.monotonic() < self.deadline, "no review")
            expiry = time.time_ns() + TTL * 1_000_000_000
            self.pending = stage.Grant("HX-W17", self.intent, self.target, self._digest(self.intent, expiry), expiry)
            return self.pending
        except Exception:
            self.cancel()
            raise

    def _check(self, grant):
        require(type(grant) is stage.Grant
                and type(grant.work_id) is str and grant.work_id == "HX-W17"
                and type(grant.operation) is str and grant.operation == self.intent
                and type(grant.destination) is type(PACKET) and str(grant.destination) == str(self.target)
                and grant.vault_ref is None and type(grant.input_digest) is str and type(grant.expires_ns) is int
                and grant.input_digest == self._digest(self.intent, grant.expires_ns)
                and grant.active() and grant is self.pending and time.monotonic() < self.deadline, "grant")
        require(self.pilot is not None and self.pilot.poll() is None, "closed")
        self._live()

    def _inspect(self, grant):
        self._check(grant)
        require(_apps() == self.apps, "app changed")
        _plain_stream(self.folder)
        expected = ["preview.zip"] if self.saved else []
        require([p.name for p in self.folder.iterdir()] == expected, "conflict")
        if self.saved:
            require(files._regular(self.target, 4096) == self.saved, "changed")
            _plain_stream(self.target)
            require(files._read(self.target, self.saved) == self.raw, "bytes")
        self._check(grant)

    def _save(self, grant, cut):
        require(not self.creates and not self.saved and grant.operation == SAVE, "duplicate")
        stage_path = self.root / "pending.zip"
        with stage_path.open("xb") as stream:
            stream.write(self.raw)
            stream.flush()
            os.fsync(stream.fileno())
        stamp = files._regular(stage_path, 4096)
        _plain_stream(stage_path)
        require(files._read(stage_path, stamp) == self.raw, "stage")
        self._inspect(grant)
        if cut == "before":
            raise InterruptedError
        # Windows same-volume rename never replaces a conflicting destination.
        require(os.name == "nt", "Windows only")
        os.rename(stage_path, self.target)
        self.creates += 1
        self.saved = stamp
        if cut == "after":
            raise InterruptedError
        self._inspect(grant)
        return "saved"

    def _verify(self, grant, cut):
        require(grant.operation == VERIFY and self.saved and self.creates == 1, "no witness")
        if self.verified is not None:
            require(self.verified == (proof_digest(self.manifest), self.saved, self.bound), "replay")
            return "replay"
        require(not self.launches, "uncertain readback")
        self._inspect(grant)
        started = time.monotonic()
        proc = None
        try:
            with owned(COMMAND, self.folder, environment(self.profile),
                       before_resume=lambda: self._inspect(grant)) as proc:
                self.launches += 1
                if cut == "cancel":
                    grant.revoke()
                while proc.poll() is None:
                    self._check(grant)
                    require(time.monotonic() - started < 12, "timeout")
                    time.sleep(.025)
                require(proc.returncode == 0 and not proc.stderr.read(1), "checker failed")
                checked = proof(proc.stdout.read(1024), self.manifest)
        finally:
            if proc is not None:
                require(proc.poll() is not None, "unreaped")
                self.reaped += 1
        self.seconds = round(time.monotonic() - started, 3)
        self._inspect(grant)
        self.verified = (checked, self.saved, self.bound)
        return "checked"

    def _permission(self, grant):
        # Private pipe to the already running, hash-checked W15 child. Never
        # accept a request-supplied function, menu value or cached approval.
        proc = self.pilot
        require(type(proc) is subprocess.Popen and proc.args == PILOT and proc.poll() is None, "desk closed")
        request = dict(gate=[grant.operation, str(grant.destination), grant.input_digest, grant.expires_ns],
                       binding=self.bound)
        proc.stdin.write(json.dumps(request).encode() + b"\n")
        proc.stdin.flush()
        require(proc.stdout.readline(256).rstrip(b"\r\n") == json.dumps(grant.input_digest).encode(), "permission")
        self.decisions += 1

    def perform(self, grant, *, cut=None):
        """Consume the grant even on interruption."""
        try:
            self._check(grant)
            self._permission(grant)
            self._inspect(grant)
            outcome = self._save(grant, cut) if self.intent == SAVE else self._verify(grant, cut)
        finally:
            self.cancel()
        if outcome == "saved":
            self.intent = VERIFY
            self.deadline = time.monotonic() + TTL
        return outcome


def preview(desk):
    """Isolated W15 UI. Shortcuts emit requests only. The parent drives Pilot."""
    class Export(desk.Preview):
        event_key = None
        review = None

        def choose(self, key):
            # W15 already routes C and Enter on the Cancel button here.
            if key == "c" and self.review:
                self.outcome("back")
                return
            self.review = None
            super().choose(key)
            if self.page == "Outputs" and self.host.ticket:
                try:
                    self.host.archive()
                except Exception:
                    return
                self.query_one("#hint").update("Local only. X reviews a Windows export. Q quits.")

        def on_key(self, event):
            if event.key not in ("x", "w", "v", "escape"):
                return
            event.stop()
            event.prevent_default()
            key = event.key
            if key == "escape":
                self.outcome("back")
                return
            try:
                require(key == "x" or self.review == key, "review first")
                if key == "x":
                    self.selection = current(self.host)
                else:
                    self.host.archive()
                self.event_key = key
            except Exception:
                self.outcome("denied")

        def outcome(self, status):
            self.review = None
            if status in (SAVE, VERIFY, "saved"):
                self.review = "w" if status == SAVE else "v"
                question = ("W   Save this ZIP once" if self.review == "w" else
                            "V   Allow one read-only check of this ZIP")
                self.show("Windows export", self.host.name.title() + "   /   " +
                          ("Review only" if self.review == "w" else "Saved   /   Check pending"),
                          "Only preview.zip leaves the local demo.\n"
                          "Destination   Windows Preview (temporary folder)\n"
                          "Windows PowerShell / .NET reads all 5 files.\n"
                          "No extraction or publishing. Exit removes files.\n\n" + question,
                          "Esc or C backs out. Approval expires in 20 seconds.")
            elif status in ("checked", "replay"):
                self.show("Windows export", "Verified export   /   5 of 5 files match",
                          "Windows Preview has one preview.zip.\n" +
                          ("Prior readback still matches." if status == "replay" else "Read-only check complete."),
                          "Local only again. O for local files. Q quits.")
            else:
                self.show("Local only", "Export closed" if status == "back" else "Export not approved",
                          "No further Windows access. Existing files stay put.\n"
                          "An interrupted save may be unverified.",
                          "O for local files. Q closes the temporary demo.")
    return Export
