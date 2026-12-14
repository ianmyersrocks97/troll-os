"""Trusted Windows host only. One pinned, offline W10 trial, no CLI or grant issuer."""
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as w
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time
import zipfile

from scaffold.runner import processes
from scaffold.runner.stage_receipt import Grant
from tools.scoped_collector import _locked, _plain


ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PACKET = ROOT / "ledger/overseer/packets/W10/a1"
STOP = ROOT / "ledger/overseer/STOP"
RUNTIME = Path("D:/Plans/hexGenieOS/runtime")
ARCHIVE = RUNTIME / "downloads/syft_1.57.2_windows_amd64.zip"
FALLBACK = RUNTIME / "tools/syft/1.57.2/syft.exe"
PINS_SHA = "5edd01af540d26e6cbff3d8439cc0d18ba57c015385936f8606a6b8d44e5f6ef"
CAPTURE_SHA = "02549f36a50c4d4fd5eaabb19c4f98f99002a4ddf58a2315e80248543b1d5903"
LOCK_SHA = "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1"
ARCHIVE_SHA = "0a10e03ffd124c304fd7e7491262dba2e5f68eb12378b106d7525146675b2e3a"
BINARY_SHA = "5c9d2ba5affae29c3c5ba5796ad28fc72780189fafcb893544325902a298b17e"
LICENSE_SHA = "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"
INSTALL = {"LICENSE": LICENSE_SHA, "syft.exe": BINARY_SHA}
ROWS = ("dbos==3.7.0", "psutil==7.2.2", "uvicorn==0.56.0", "websockets==15.0.1")
MANIFEST = ("\r\n".join(ROWS) + "\r\n").encode("ascii")
CONFIG = b"check-for-app-update: false\r\n"
CATALOGER = "python-package-cataloger"
FLAGS = ("--override-default-catalogers", CATALOGER, "--select-catalogers=-file",
         "-q", "-o", "syft-json")
SECONDS, MAX_BYTES = 20, 65536
INPUT_DIGEST = hashlib.sha256(json.dumps(
    [PINS_SHA, CAPTURE_SHA, ARCHIVE_SHA, BINARY_SHA, LICENSE_SHA, LOCK_SHA, ROWS,
     CONFIG.decode(), "scan", "dir:manifests", FLAGS, SECONDS, MAX_BYTES],
    separators=(",", ":")).encode()).hexdigest()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _guard(grant):
    try:
        STOP.lstat()
    except FileNotFoundError:
        return None if grant.active() else "EXPIRED_OR_REVOKED"
    return "STOP"


def _check(grant):
    reason = _guard(grant)
    if reason:
        raise InterruptedError(reason)


def _bind(grant):
    _require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode
             and Path.cwd() == ROOT == Path(__file__).absolute().parents[1], "wrong host")
    _require(type(grant) is Grant and type(grant.destination) is type(ROOT)
             and type(grant.operation) is str and grant.operation == "stage_syft_offline"
             and type(grant.work_id) is str and grant.work_id == "HX-W10"
             and type(grant.input_digest) is str and grant.input_digest == INPUT_DIGEST
             and grant.vault_ref is None and grant.active()
             and grant.expires_ns <= time.time_ns() + 120_000_000_000, "invalid authority")
    trial = grant.destination.parent
    _require(re.fullmatch(r"trial-[a-f0-9]{16}", trial.name)
             and str(grant.destination) == str(PACKET / trial.name / "install"), "destination")
    _plain(PACKET)
    _check(grant)
    return trial


@contextmanager
def _slot():
    """No sharing between drivers. A kernel mutex disappears with its last handle."""
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = w.HANDLE
    ct.set_last_error(0)
    handle = kernel.CreateMutexW(None, False, r"Local\HX-W10-syft-1-57-2")
    if not handle:
        raise ct.WinError(ct.get_last_error())
    try:
        if ct.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            raise BlockingIOError("trial already active")
        yield
    finally:
        if not kernel.CloseHandle(w.HANDLE(handle)):
            raise ct.WinError(ct.get_last_error())


def _digest(stream, expected):
    _require(stream.seek(0, os.SEEK_END) <= 89_475_072, "file exceeds pin ceiling")
    stream.seek(0)
    _require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "digest mismatch")
    stream.seek(0)


def _discover(pins, capture, lock):
    for stream, sha in ((pins, PINS_SHA), (capture, CAPTURE_SHA), (lock, LOCK_SHA)):
        _digest(stream, sha)
    pin = json.load(pins)["tools"]["syft"]
    evidence = json.load(capture)
    _require(pin["version"] == evidence["version"] == "1.57.2"
             and pin["url"] == evidence["source"] and evidence["tool"] == "syft"
             and pin["sha256"] == evidence["record"][ARCHIVE.name]["sha256"] == ARCHIVE_SHA
             and pin["license"] == evidence["license_label"] == "Apache-2.0"
             and evidence["api_label"] == "NOASSERTION"
             and pin["runtime_path"] == str(FALLBACK.parent)
             and evidence["executable"] == str(FALLBACK) and evidence["archive"] == str(ARCHIVE)
             and evidence["record"]["syft.exe"]["sha256"] == BINARY_SHA, "pin mismatch")
    lines = lock.read().decode("utf-8").splitlines()
    _require(all(lines.count(row + " \\") == 1 for row in ROWS), "missing lock row")
    return evidence["members"]


def _members(bundle, expected):
    entries = bundle.infolist()
    _require(sorted(e.orig_filename for e in entries) == sorted(expected), "ZIP member set")
    for entry in entries:
        name = entry.filename
        _require(name == entry.orig_filename and name in expected
                 and stat.S_ISREG(entry.external_attr >> 16) and not entry.external_attr & 0x410
                 and entry.file_size == expected[name]["bytes"], "unsafe member")
        with bundle.open(entry) as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        _require(actual == expected[name]["sha256"] == INSTALL.get(name, actual), "member digest")


def _same(path, original, *, file=False):
    _plain(path, file=file)
    _require(os.path.samestat(path.stat(), original), "identity changed")


def _copy(source, target, grant):
    while block := source.read(1024 * 1024):
        _check(grant)
        _require(target.write(block) == len(block), "short write")


def _undo_file(path, original, complete, bundle):
    """A short write permits only the exact archive prefix in our own file."""
    import msvcrt
    _same(path, original, file=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = w.HANDLE
    # GENERIC_READ | DELETE, FILE_SHARE_READ, OPEN_EXISTING, OPEN_REPARSE_POINT
    handle = kernel.CreateFileW(str(path), 0x80010000, 1, None, 3, 0x00200000, None)
    if handle == w.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        kernel.CloseHandle(w.HANDLE(handle))
        raise
    with os.fdopen(fd, "rb") as stream:
        _require(os.path.samestat(os.fstat(fd), original), "substituted file")
        if complete:
            _digest(stream, INSTALL[path.name])
        else:
            with bundle.open(path.name) as source:
                while block := stream.read(1024 * 1024):
                    _require(source.read(len(block)) == block, "foreign partial file")
        _same(path, original, file=True)
        # FileDispositionInfo targets the verified handle, never a replacement by name.
        delete = w.BOOL(True)
        if not kernel.SetFileInformationByHandle(w.HANDLE(handle), 4, ct.byref(delete), ct.sizeof(delete)):
            raise ct.WinError(ct.get_last_error())


@contextmanager
def _install(grant, bundle):
    folder = grant.destination
    _check(grant)
    folder.mkdir()
    _plain(folder)
    original = folder.stat()
    created, complete = {}, set()
    try:
        for name in INSTALL:
            _check(grant)
            _same(folder, original)
            path = folder / name
            with bundle.open(name) as source, path.open("xb") as out:
                created[path] = os.fstat(out.fileno())
                _copy(source, out, grant)
            complete.add(path)
        for path, identity in created.items():
            _same(path, identity, file=True)
        yield
    finally:
        refused = []
        for path in reversed(created):
            try:
                _same(folder, original)
                _undo_file(path, created[path], path in complete, bundle)
            except (OSError, ValueError, zipfile.BadZipFile):
                refused.append(path.name)
        try:
            _same(folder, original)
            if not refused:
                folder.rmdir()  # only when empty
        except (OSError, ValueError):
            refused.append("install")
        if refused:
            raise RuntimeError(f"rollback unconfirmed: {refused}")


def _environment(profile):
    # Fixed host system paths. No parent PATH, credentials, proxy or caller settings.
    _require(os.environ.get("SystemRoot") == r"C:\Windows", "unexpected system directory")
    env = {k: str(profile) for k in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA",
                                     "TEMP", "TMP", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                                     "XDG_DATA_HOME")}
    env.update(SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows", PATH=r"C:\Windows\System32",
               SYFT_CHECK_FOR_APP_UPDATE="false", SYFT_GOLANG_SEARCH_REMOTE_LICENSES="false",
               SYFT_JAVA_USE_NETWORK="false", SYFT_JAVASCRIPT_SEARCH_REMOTE_LICENSES="false",
               SYFT_PYTHON_SEARCH_REMOTE_LICENSES="false", DO_NOT_TRACK="1")
    return env


def _verify_sbom(data):
    def unique(pairs):
        obj = dict(pairs)
        _require(len(obj) == len(pairs), "duplicate SBOM key")
        return obj

    def finite(text):
        number = float(text)
        _require(math.isfinite(number), "non-finite SBOM number")
        return number

    report = json.loads(data, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)
    descriptor = report["descriptor"]
    config = descriptor["configuration"]
    _require(descriptor["name"] == "syft" and descriptor["version"] == "1.57.2"
             and config["catalogers"] == {"requested": {"default": [CATALOGER], "removal": ["file"]},
                                          "used": [CATALOGER]}, "wrong tool or catalogers")
    settings = config["packages"]
    _require(all(settings[key]["search-remote-licenses"] is False
                 for key in ("golang", "javascript", "python"))
             and settings["java-archive"]["use-network"] is False, "remote lookup enabled")
    source = report["source"]
    _require(source["type"] == "directory" and source["name"] == "manifests"
             and source["metadata"] == {"path": "manifests"}
             and [f["location"] for f in report["files"]] == [{"path": "/requirements.txt"}],
             "wrong source")
    packages = report["artifacts"]
    _require(type(packages) is list and len(packages) == len(ROWS), "wrong package count")
    for item in packages:
        _require(item["type"] == "python" and item["foundBy"] == CATALOGER
                 and item["locations"] == [{"path": "/requirements.txt", "accessPath": "/requirements.txt",
                                             "annotations": {"evidence": "primary"}}],
                 "wrong package scope")
    rows = sorted(item["name"] + "==" + item["version"] for item in packages)
    _require(rows == list(ROWS), "wrong dependencies")
    return rows


def _scope(trial):
    for folder, expected in ((trial, ["install", "manifests", "profile", "syft.yaml"]),
                             (trial / "install", sorted(INSTALL)), (trial / "profile", []),
                             (trial / "manifests", ["requirements.txt"])):
        _plain(folder)
        _require(sorted(p.name for p in folder.iterdir()) == expected, "unexpected directory contents")


def _scan(grant, trial):
    app = grant.destination / "syft.exe"
    config = trial / "syft.yaml"
    manifest = trial / "manifests/requirements.txt"
    stdout, stderr = trial / "sbom.json", trial / "stderr.log"
    with (_locked(app) as binary, _locked(app.parent / "LICENSE") as license_file,
          _locked(config) as settings, _locked(manifest) as rows):
        _digest(binary, BINARY_SHA)
        _digest(license_file, LICENSE_SHA)
        _require(settings.read(len(CONFIG) + 1) == CONFIG and rows.read(len(MANIFEST) + 1) == MANIFEST,
                 "changed task inputs")
        _scope(trial)
        argv = [str(app), "scan", "dir:manifests", "--config", str(config), *FLAGS]
        env = _environment(trial / "profile")

        def guard():
            reason = _guard(grant)
            if reason:
                return reason
            if stdout.stat().st_size + stderr.stat().st_size > MAX_BYTES:
                return "OUTPUT_LIMIT"
            return None

        _check(grant)
        run = processes.owned_run(argv, trial, env, "", stdout, stderr, SECONDS, guard)
        _check(grant)
        _require(run["exit_code"] == 0 and run["stop_reason"] is None
                 and 0 <= run["elapsed_seconds"] <= SECONDS
                 and run["tree_control"] == "Windows kill-on-close Job assigned before child resumes",
                 f"process refused: {run['exit_code']} {run['stop_reason']}")
        with _locked(stdout) as output, _locked(stderr) as error:
            _require(0 < stdout.stat().st_size == run["stdout"]["bytes"] <= MAX_BYTES
                     and stderr.stat().st_size == run["stderr"]["bytes"] == 0, "output bounds")
            _digest(output, run["stdout"]["sha256"])
            _digest(error, run["stderr"]["sha256"])
            packages = _verify_sbom(output.read())
        return dict(run=run, packages=packages, argv=argv, environment=env,
                    manifest_sha256=hashlib.sha256(MANIFEST).hexdigest(),
                    config_sha256=hashlib.sha256(CONFIG).hexdigest())


def provision(grant: Grant):
    """The trusted driver supplies one short-lived grant for a never-used destination."""
    trial = _bind(grant)
    with (_slot(), _locked(ROOT / "pins.yaml") as pins,
          _locked(PACKET / "s9-syft-pin.json") as capture,
          _locked(ROOT / "requirements.lock") as lock,
          _locked(ARCHIVE) as archive, _locked(FALLBACK) as installed):
        members = _discover(pins, capture, lock)
        _digest(archive, ARCHIVE_SHA)
        _digest(installed, BINARY_SHA)
        with zipfile.ZipFile(archive) as bundle:
            _members(bundle, members)
            _check(grant)
            trial.mkdir()  # consumed even on failure; a replay cannot start another child
            _plain(trial)
            (trial / "profile").mkdir()
            (trial / "manifests").mkdir()
            for path, data in ((trial / "syft.yaml", CONFIG),
                               (trial / "manifests/requirements.txt", MANIFEST)):
                with path.open("xb") as stream:
                    _require(stream.write(data) == len(data), "short write")
            with _install(grant, bundle):
                result = _scan(grant, trial)
        _require(not os.path.lexists(grant.destination), "rollback unconfirmed")
        _digest(installed, BINARY_SHA)
        _check(grant)
        return dict(result, work_id=grant.work_id, input_digest=INPUT_DIGEST,
                    archive_sha256=ARCHIVE_SHA, staged_sha256=BINARY_SHA,
                    license_sha256=LICENSE_SHA, fallback_sha256=BINARY_SHA, rollback="removed")
