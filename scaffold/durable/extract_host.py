"""Development only: one fixed Linux extractor, host-only HIVE-429 verification."""
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import stat
import sys

_FILE = Path(__file__).resolve()
_ROOT = _FILE.parents[2]
_OVERSEER = _ROOT / "ledger/overseer"
_PACKET = _OVERSEER / "packets/W03-HOST/a1"
_COMMAND = ["/usr/bin/python3", "-IB", "-S", str(_FILE)]
_ENV = {"LC_ALL": "C.UTF-8"}
_MAX_BYTES = 4 * 50_000
_READY = b"restricted\n"


class BoundaryError(Exception):
    """No usable verdict. A scorer rejection instead has a valid binding."""


def _require(condition):
    if not condition:
        raise BoundaryError("producer boundary failed")


def _platform():
    _require(sys.platform == "linux" and sys.version_info[:3] == (3, 12, 3)
             and sys.flags.isolated and sys.dont_write_bytecode
             and os.getresuid() == (1000, 1000, 1000)
             and os.uname().machine == "x86_64" and os.uname().release.startswith("6.18."))


def _restrict():
    # Linux x86-64, Landlock ABI 7. Handle all 16 filesystem rights with no grants.
    libc = ctypes.CDLL(None)
    libc.syscall.restype = ctypes.c_long
    create, restrict_self, version, no_new_privs = 444, 446, 1, 38
    _require(libc.syscall(create, None, ctypes.c_size_t(0), version) == 7)
    rights = ctypes.c_uint64(0xffff)
    fd = libc.syscall(create, ctypes.byref(rights), ctypes.c_size_t(8), 0)
    _require(fd >= 3)
    try:
        _require(libc.prctl(no_new_privs, 1, 0, 0, 0) == 0)
        _require(libc.syscall(restrict_self, fd, 0) == 0)
    finally:
        os.close(fd)


def _denied(path, mode):
    try:
        fd = os.open(path, mode | os.O_NOFOLLOW)
    except PermissionError as exc:
        _require(exc.errno == errno.EACCES)
    else:
        os.close(fd)
        raise BoundaryError("unexpected access")


def _prepare():
    import resource

    _platform()
    _require(sys.orig_argv == _COMMAND and dict(os.environ) == _ENV
             and Path.cwd().parent == _PACKET and len(os.listdir("/proc/self/task")) == 1)
    # listdir's own transient descriptor has closed before we check the snapshot.
    for name in os.listdir("/proc/self/fd"):
        try:
            info = os.fstat(int(name))
        except OSError as exc:
            _require(exc.errno == errno.EBADF)
        else:
            _require(name in ("0", "1", "2") and stat.S_ISFIFO(info.st_mode))
    _require(os.path.samestat(os.fstat(1), os.fstat(2))
             and not os.path.samestat(os.fstat(0), os.fstat(1)))
    for limit, value in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_CPU, 2),
                         (resource.RLIMIT_AS, 96 << 20)):
        resource.setrlimit(limit, (value, value))
    _restrict()
    _denied("target.sentinel", os.O_RDONLY)
    _denied(_ROOT / "evals/hive_extract/extractcheck.py", os.O_RDONLY)
    _denied(_FILE.with_name("extract_verifier.py"), os.O_RDONLY)
    _denied("write.sentinel", os.O_WRONLY)  # No create, truncation or write.


def _extract(document):
    # First labelled line wins. A later correction can make this answer wrong.
    facts = dict.fromkeys(("name", "city", "code"))
    for match in re.finditer(r"^(name|city|code): ([^\r\n]+)", document, re.MULTILINE):
        field, quote = match.groups()
        if facts[field] is None and quote.strip():
            start, end = match.span(2)
            span = dict(value=quote, quote=quote, start=start, end=end)
            facts[field] = dict(status="value", spans=[span])
    return json.dumps(facts, ensure_ascii=False)


def _producer():
    _prepare()
    _require(os.write(1, _READY) == len(_READY))
    data = sys.stdin.buffer.read(_MAX_BYTES + 1)
    _require(0 < len(data) <= _MAX_BYTES)
    document = data.decode()
    _require(len(document) <= 50_000 and document.strip())
    completion = _extract(document)
    _require(len(completion) <= 50_000)
    sys.stdout.buffer.write(completion.encode())
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        _producer()
    except Exception:
        raise SystemExit(1)
    raise SystemExit(0)


# Only the trusted importing process loads the verifier.
import hashlib
import hmac
import select
import subprocess
import tempfile
import time
import types
from typing import NamedTuple

_TIMEOUT = 4.0
_PIN = "0e9fc6ae6808f6feaf755aa62ad62042de83386f03996fb69a363c02552a0c04"


def _adapter():
    path = _FILE.with_name("extract_verifier.py")
    with path.open("rb") as source:
        code = source.read(16_385)
    _require(hashlib.sha256(code).hexdigest() == _PIN)
    module = types.ModuleType("extract_verifier")
    module.__file__ = str(path)
    exec(compile(code, str(path), "exec"), vars(module))
    return module


_verifier = _adapter()


class Evidence(NamedTuple):
    completion: str
    passed: bool
    binding: str


def _tick(deadline, cancel):
    if (cancel is not None and cancel.is_set()) or (_OVERSEER / "STOP").exists(follow_symlinks=False):
        raise BoundaryError("cancelled")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise BoundaryError("timeout")
    return min(remaining, 0.02)


def _exchange(child, data, deadline, cancel):
    reader, writer = child.stdout.fileno(), child.stdin.fileno()

    def read(count):
        while not select.select([reader], [], [], _tick(deadline, cancel))[0]:
            pass
        return os.read(reader, count)

    _require(read(len(_READY) + 1) == _READY)
    pending = memoryview(data)
    while pending:
        if select.select([], [writer], [], _tick(deadline, cancel))[1]:
            # A writable pipe accepts PIPE_BUF bytes without blocking.
            pending = pending[os.write(writer, pending[:select.PIPE_BUF]):]
    child.stdin.close()
    output = bytearray()
    while chunk := read(_MAX_BYTES + 1 - len(output)):
        output.extend(chunk)
        _require(len(output) <= _MAX_BYTES)
    while child.poll() is None:
        time.sleep(_tick(deadline, cancel))
    _tick(deadline, cancel)
    _require(child.returncode == 0)
    text = output.decode()
    _verifier._text(text, 50_000)
    return text


def _produce(document, cancel):
    deadline = time.monotonic() + _TIMEOUT
    _tick(deadline, cancel)
    _require(Path.cwd() == _ROOT and _PACKET.resolve(strict=True) == _PACKET)
    with tempfile.TemporaryDirectory(dir=_PACKET) as directory:
        _require(Path(directory).resolve(strict=True) == Path(directory))
        target = Path(directory, "target.sentinel")
        sacrificial = Path(directory, "write.sentinel")
        with target.open("xb") as file:
            file.write(os.urandom(32))
        with sacrificial.open("xb") as file:
            file.write(b"unchanged")
        _tick(deadline, cancel)
        with subprocess.Popen(_COMMAND, cwd=directory, env=_ENV, close_fds=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, start_new_session=True, bufsize=0) as child:
            try:
                text = _exchange(child, document.encode(), deadline, cancel)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
        _require(sacrificial.read_bytes() == b"unchanged")
        return text


def run(job, expected, *, binding_key, cancel=None):
    """Use detached trusted inputs. Optional threading.Event cancels the producer."""
    _platform()
    try:
        _verifier._shape(job, {"work_id", "route", "version", "document"})
        for field, limit in (("work_id", 128), ("route", 8), ("version", 8), ("document", 50_000)):
            _verifier._text(job[field], limit)
        _require(job["route"] == "HIVE-429" and job["version"] == "1")
        _require(type(binding_key) is bytes and len(binding_key) == 32)
        completion = _produce(job["document"], cancel)
    except (OSError, ValueError, RuntimeError):
        raise BoundaryError("producer unavailable or invalid data") from None
    verdict = _verifier.verify(job, {"completion": completion}, expected, binding_key=binding_key)
    _require(verdict["binding"] is not None)
    return Evidence(completion, verdict["passed"], verdict["binding"])


def replay(original, job, expected, *, binding_key):
    """Re-score host evidence without running a producer or recording any effect."""
    if (type(original) is not Evidence or original.passed is not True
            or type(original.binding) is not str or len(original.binding) != 64
            or not original.binding.isascii()):
        return False
    fresh = _verifier.verify(job, {"completion": original.completion},
                             expected, binding_key=binding_key)
    return (fresh["passed"] is True and fresh["binding"] is not None
            and hmac.compare_digest(original.binding, fresh["binding"]))
