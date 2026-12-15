"""Two synthetic HIVE-429 jobs. Private, detached Windows host inputs only."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import time
import types
from typing import NamedTuple

_MOUNT = "/mnt/d/hive-work/hx-resume-20261213/integration"
_ROOT = Path(_MOUNT if sys.platform == "linux" else "D:/hive-work/hx-resume-20261213/integration")
_DIR = _ROOT / "scaffold/durable"
_SELF = _DIR / "verified_city_route.py"
_PACKETS = _ROOT / "ledger/overseer/packets"
_PYTHON = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")
_WSL = Path("C:/Windows/System32/wsl.exe")
_COMMAND = (str(_WSL), "--distribution", "hexgenie", "--user", "hexgenie", "--cd", _MOUNT,
            "--exec", "/usr/bin/python3", "-IB", "-S", _MOUNT + "/scaffold/durable/verified_city_route.py",
            "relay")
_ENV = dict(SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows", PATH=r"C:\Windows\System32")
_HOST = _DIR / "extract_host.py"
_INSPECT = _DIR / "inspect_verification.py"
_PINS = {
    _HOST: "194262119c7aab218826ab72e4e6fc67a92eeed481c56c7b23c7d33eaabb1248",
    _INSPECT: "901fd512eadf9fa3362ed1af3cbcb6f24b3f29d0902c9d478d71593d184f8b4a",
    _DIR / "extract_verifier.py": "0e9fc6ae6808f6feaf755aa62ad62042de83386f03996fb69a363c02552a0c04",
    _ROOT / "evals/hive_extract/extractcheck.py": "cbd535e44e7f1d07295e6ad7ca6d2986c54b7dbd7fd4d98db586033baded5530",
    _PACKETS / "W03/a1/s9-ordered-pair.json": "19bb86fbbd611131c5fc766f8ef7e29aee6782eabe389f7ffd8dfaa56c670a38",
    _PACKETS / "W03/a1/requirements.txt": "7484e42d2ddde63d1ae2d93f419d6d34e0d2c24b75711fbe2e15c82273e0e858",
}
_PROJECT = "public-city-prefix-mask-v1"
_PROJECTIONS = ("3d4c33206509608bc151d98a248c18854ca7768b4076b8350687f6fc093733b0",
                "d5c9728a31bb45336bd58f55533356f04dacd5f7857838356afb48ded9c7a4a0")
_POLICY = "inspect-city-spans-v1"
_MAX = 2048
_TTL = 300 * 10**9


def _require(ok):
    if not ok:
        raise ValueError


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _file(path, bound=32768, links=1):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == links and 0 < info.st_size <= bound
             and path.resolve(strict=True) == path)
    with path.open("rb") as stream:
        data = stream.read(bound + 1)
    _require(len(data) == info.st_size)
    return data


_SOURCE = _sha(_file(_SELF))


def _profile():
    _require(Path(__file__) == _SELF and _ROOT.resolve(strict=True) == Path.cwd() == _ROOT
             and sys.flags.isolated and sys.dont_write_bytecode
             and not os.path.lexists(_PACKETS.parent / "STOP") and _sha(_file(_SELF)) == _SOURCE)
    if sys.platform == "linux":
        _require(sys.orig_argv == list(_COMMAND[-5:]) and sys.flags.no_site
                 and os.getresuid() == (1000,) * 3 and sys.version_info[:3] == (3, 12, 3)
                 and os.uname().release == "6.18.33.2-microsoft-standard-WSL2"
                 and dict(os.environ) == {"LC_ALL": "C.UTF-8"})
    else:
        _require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
                 and Path(sys.executable) == _PYTHON and os.environ["SystemRoot"] == _ENV["SystemRoot"]
                 and _sha(_file(_PYTHON, 103192)) == "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec"
                 and _sha(_file(_WSL, 274432, 2)) == "51d92e6e565162f4a84f2c9b34cc320ae24f3d5a2c6141fac4b8d122b05146fc")
    for path, pin in _PINS.items():
        _require(_sha(_file(path)) == pin)


def _load(path):
    code = _file(path)
    _require(_sha(code) == _PINS[path])
    module = types.ModuleType(path.stem)
    module.__file__ = str(path)
    exec(compile(code, str(path), "exec", dont_inherit=True), vars(module))
    return module


def _proof(request, stage, data=b""):
    return hashlib.sha256(_SOURCE.encode() + request + stage + data).digest()


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def _send(write, data, deadline):
    # Only short, fixed/bounded frames on the dedicated empty input pipe.
    while data:
        _remaining(deadline)
        n = write(data)
        _require(0 < n <= len(data))
        data = data[n:]
    _remaining(deadline)


def _receive(length, *, until=float("inf")):
    import select

    deadline = min(until, time.monotonic() + 2)
    data = bytearray()
    while len(data) < length:
        _require(select.select([0], [], [], _remaining(deadline))[0])
        chunk = os.read(0, length - len(data))
        _require(chunk and time.monotonic() < deadline)
        data.extend(chunk)
    return bytes(data)


def _relay():
    os.environ.clear()
    os.environ["LC_ALL"] = "C.UTF-8"
    _profile()
    host = _load(_HOST)
    host._platform()
    # Fixed frame: a 32-byte challenge and exactly one approved projection.
    request = _receive(32 + 33)
    document = request[32:]
    _require(_sha(document) in _PROJECTIONS)
    cancel = threading.Event()
    children = []
    sent = bytearray()
    ready = False

    # Observe the incumbent's real launch and pipe operations in this private
    # module only. Its deadline, restriction, exchange and cleanup remain intact.
    def launch(*args, **kwargs):
        _require(not children)
        child = subprocess.Popen(*args, **kwargs)
        children.append((child, Path(kwargs["cwd"])))
        return child

    def read(fd, count):
        nonlocal ready
        data = os.read(fd, count)
        if not ready:
            _require(data == host._READY)
            ready = True
            _send(lambda b: os.write(1, b), _proof(request, b"ready"), limit)
            ack = _receive(1, until=limit)
            _require(ack in (b"G", b"C"))
            if ack == b"C":
                cancel.set()
        return data

    def write(fd, data):
        _require(ready and not cancel.is_set() and children[0][0].stdin.fileno() == fd)
        n = os.write(fd, data)
        sent.extend(data[:n])
        return n

    host.subprocess = types.SimpleNamespace(Popen=launch, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT)
    host.os = types.SimpleNamespace(read=read, write=write, urandom=os.urandom)
    try:
        limit = time.monotonic() + host._TIMEOUT
        completion = host._produce(document.decode("ascii"), cancel).encode("ascii")
        _require(sent == document and not cancel.is_set() and 0 < len(completion) <= _MAX)
        reply = _proof(request, b"done", completion) + completion
        status = 0
    except host.BoundaryError:
        _require(ready and cancel.is_set() and not sent)
        reply = _proof(request, b"cancel")
        status = -9
    (child, folder), = children
    _require(child.returncode == status and child.stdin.closed and child.stdout.closed
             and not os.path.lexists(folder))
    try:
        os.waitpid(child.pid, os.WNOHANG)
    except ChildProcessError:
        pass
    else:
        raise ValueError
    host.os = os
    host._platform()
    _profile()
    # Never report relay success on a write alone. Await the host's receipt
    # for these exact bytes, after producer cleanup, bounded like the request.
    _send(lambda b: os.write(1, b), reply, time.monotonic() + 2)
    _require(_receive(32) == _proof(request, b"received", reply))


if __name__ == "__main__":
    try:
        _require(sys.platform == "linux")
        _relay()
    except BaseException:
        raise SystemExit(1) from None
    raise SystemExit(0)


class _Cancelled(Exception):
    """An acknowledged cancellation after restriction and before document delivery."""


def _read_block(stream, deadline, room):
    import _winapi
    import msvcrt

    handle = msvcrt.get_osfhandle(stream.fileno())
    while True:
        _remaining(deadline)
        try:
            available = _winapi.PeekNamedPipe(handle, 0)[0]
        except BrokenPipeError:
            return b""
        if available:
            _require(available <= room)
            block = stream.read(available)
            _require(block and len(block) <= available)
            return block
        time.sleep(min(0.005, _remaining(deadline)))


def _handshake(child, request, cancel, deadline):
    _send(child.stdin.write, request, deadline)
    ready = b""
    while len(ready) < 32:
        block = _read_block(child.stdout, deadline, 32 - len(ready))
        _require(block)
        ready += block
    _require(ready == _proof(request, b"ready"))
    ack = b"C" if cancel.is_set() else b"G"
    _send(child.stdin.write, ack, deadline)
    return ready, ack


def _reply(child, request, ack, deadline):
    # The proof identifies the end of a potentially fragmented frame. Do
    # not close stdin or rely on launcher exit to flush the final payload.
    tail = bytearray()
    while True:
        block = _read_block(child.stdout, deadline, 32 + _MAX - len(tail))
        _require(block)
        tail.extend(block)
        if ack == b"C":
            _require(len(tail) <= 32)
            if len(tail) == 32:
                _require(tail == _proof(request, b"cancel"))
                break
        elif len(tail) > 32 and tail[:32] == _proof(request, b"done", tail[32:]):
            break
    receipt = _proof(request, b"received", tail)
    _send(child.stdin.write, receipt, deadline)
    child.stdin.close()
    _require(not _read_block(child.stdout, deadline, 0))  # require EOF, no trailing data
    return bytes(tail)


def _transport(request, cancel):
    # A lost relay is indeterminate, never a valid cancellation.
    _profile()
    _require(sys.platform == "win32" and len(request) == 65 and _sha(request[32:]) in _PROJECTIONS)
    deadline = time.monotonic() + 20
    with subprocess.Popen(_COMMAND, cwd=_ROOT, env=_ENV.copy(), close_fds=True, bufsize=0,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        try:
            ready, ack = _handshake(child, request, cancel, deadline)
            response = ready + _reply(child, request, ack, deadline)
            _require(child.wait(timeout=_remaining(deadline)) == 0)
            _remaining(deadline)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=2)
    _profile()
    _remaining(deadline)
    return _candidate(request, response, ack, cancel)


def _candidate(request, response, ack, cancel):
    _require(type(response) is bytes and 64 <= len(response) <= 64 + _MAX
             and response[:32] == _proof(request, b"ready"))
    tail = response[32:]
    if ack == b"C" and tail == _proof(request, b"cancel"):
        raise _Cancelled
    completion = tail[32:]
    _require(ack == b"G" and not cancel.is_set() and 0 < len(completion) <= _MAX
             and tail[:32] == _proof(request, b"done", completion))
    return completion.decode("ascii")


class Job(NamedTuple):
    work_id: str
    public_case: int


class Evidence(NamedTuple):
    attempt: str
    started: int
    producer: str
    projection: str
    source: str
    profile: str
    completion: str
    score: dict
    binding: str


def _project(document):
    # Preserve every character position, including the first city label.
    return re.sub(r"^(?:Fact |Claim )", lambda m: " " * (len(m[0]) - 1) + "\n", document,
                  flags=re.MULTILINE)


def _prepare(job, key):
    _require(sys.platform == "win32" and type(job) is Job and type(job.public_case) is int and job.public_case in (0, 1)
             and type(key) is bytes and len(key) == 32)
    _profile()
    inspect = _load(_INSPECT)
    inspect._host._text(job.work_id, 128)
    document = inspect._DOCUMENTS[job.public_case]
    _require(len(document) == 33 and document.isascii())
    projected = _project(document).encode("ascii")
    _require(len(projected) == len(document) and _sha(projected) == _PROJECTIONS[job.public_case])
    original = dict(work_id=job.work_id, route="HIVE-429", version="1", document=document)
    return inspect, original, projected


def _bind(inspect, original, projected, attempt, started, completion, score, key):
    check = inspect._host
    check._shape(score, {"route", "policy", "inspect", "scorer", "schema", "exact", "accuracy",
                         "passed", "binding"})
    for field in ("route", "policy", "inspect", "scorer", "binding"):
        check._text(score[field], 64)
    _require((score["route"], score["policy"], score["inspect"], score["scorer"]) ==
             ("HIVE-429", _POLICY, "0.3.297", "facts_and_spans")
             and score["schema"] is True and type(score["accuracy"]) is float
             and score["accuracy"] in (0.0, 1.0)
             and score["exact"] is score["passed"] is (score["accuracy"] == 1.0)
             and re.fullmatch("[0-9a-f]{64}", score["binding"]))
    check._text(completion, _MAX)
    _require(type(attempt) is str and len(attempt) == 64 and re.fullmatch("[0-9a-f]{64}", attempt)
             and type(started) is int and 0 <= time.monotonic_ns() - started < _TTL)
    payload = ["w03-route-v1", _SOURCE, list(_PINS.values()), _PROJECT, _sha(projected),
               original, attempt, started, completion, score]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return Evidence(attempt, started, _PINS[_HOST], _sha(projected), _sha(original["document"].encode()),
                    _SOURCE, completion, score, hmac.digest(key, encoded, "sha256").hex())


def run(job: Job, *, binding_key: bytes, cancel: threading.Event | None = None) -> Evidence | None:
    """One fresh production. Keep the returned attempt ID separately for replay."""
    try:
        if cancel is None:
            cancel = threading.Event()
        _require(type(cancel) is threading.Event and not cancel.is_set())
        inspect, original, projected = _prepare(job, binding_key)
        _require(inspect._preflight() == _PINS[_INSPECT])
        _require(not cancel.is_set())
        nonce, started = os.urandom(32), time.monotonic_ns()
        completion = _transport(nonce + projected, cancel)
        _require(not cancel.is_set())
        score = inspect.verify(original, {"completion": completion}, policy=_POLICY, binding_key=binding_key)
        _profile()
        _require(score is not None and not cancel.is_set())
        return _bind(inspect, original, projected, nonce.hex(), started, completion, score, binding_key)
    except Exception:
        return None


def replay(prior: Evidence, job: Job, *, attempt: str, binding_key: bytes) -> bool:
    """An independently retained host attempt selects one pass, even for identical retries."""
    try:
        _require(type(prior) is Evidence and type(attempt) is str and len(attempt) == 64)
        for field in (prior.attempt, prior.producer, prior.projection, prior.source, prior.profile, prior.binding):
            _require(type(field) is str and len(field) == 64)
        _require(attempt == prior.attempt)
        inspect, original, projected = _prepare(job, binding_key)
        bound = _bind(inspect, original, projected, attempt, prior.started, prior.completion,
                      prior.score, binding_key)
        _require(hmac.compare_digest(prior.binding, bound.binding) and prior == bound)
        accepted = inspect.replay(prior.score, original, {"completion": prior.completion},
                                  policy=_POLICY, binding_key=binding_key)
        _profile()
        return accepted is True and 0 <= time.monotonic_ns() - prior.started < _TTL
    except Exception:
        return False
