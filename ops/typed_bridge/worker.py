"""First-party desktop pipe. One static launcher, one bounded request, one response."""
from contextlib import contextmanager
from hashlib import sha256
import msvcrt
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time

ROOT = Path("D:/hive-work/genesis-1217")
HERE = ROOT / "ops/typed_bridge"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
PROFILE = "trial-bd9e1217"
INPUT_SECONDS = 5
TOTAL_SECONDS = 180
PINS = {
    PYTHON: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
    ROOT / "ops/typed_genie/genie.py": "98f1dff88882e8038829f0c198b3048cb1f92c41185028408db92e5037545463",
    ROOT / "ops/typed_genie/host.py": "fd51c597a5953e6775b1603d8559115025d00991c77a1df433b0faaaedbb8bb7",
    ROOT / "ops/typed_genie/proof.py": "c8ec899bb0afeff2779c5f07c4776fc88a17e45b1fcbc3e20e4bde8fddb08eec",
    ROOT / "ops/typed_genie/worker.py": "1034fb21ed787a3395a48e328a33966dc88fa4b8725d102423f66995bfe1d086",
}

if __name__ == "__main__":
    if not sys.flags.isolated or not sys.dont_write_bytecode or Path(__file__).resolve() != HERE / "worker.py":
        raise SystemExit(2)
    sys.path.insert(0, str(ROOT))

from ops.typed_bridge import contract as c


def runtime():
    c.require(Path.cwd() == ROOT and Path(sys.executable) == PYTHON and sys.version_info[:3] == (3, 11, 9)
              and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
              and Path(__file__).resolve(strict=True) == HERE / "worker.py", "bad_launcher")
    for path, expected in PINS.items():
        c.require(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == expected,
                  "bad_launcher")
    from ops.typed_genie import genie, host
    c.require(host.ROOT == ROOT and host.PYTHON == PYTHON and host.WORK == ROOT.parent / "genesis-checks-1217/typed-genie"
              and host.version() == c.encode(dict(schema="typed-genie-v1", g1=host.PINS,
                  adapter={p.name: pin for p, pin in PINS.items() if p != PYTHON})), "bad_launcher")
    return genie, host


def plain(path):
    for ancestor in (*reversed(path.parents), path):
        info = ancestor.lstat()
        c.require(stat.S_ISDIR(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    c.require(path.resolve(strict=True) == path)


@contextmanager
def exclusive(host, home, create):
    """A profile-wide byte lock spans verification, dispatch and projection.

    W28 keeps its own controller and worker lease locks. A profile cannot
    be adopted from another application just because its name happens to match.
    """
    root = host.WORK
    plain(root.parent)
    if not os.path.lexists(root):
        c.require(create and not host.stopped(home))
        _, trusted = host.dependencies()
        trusted.create_home(root)
    plain(root)
    if os.path.lexists(home):
        plain(home)
    marker = root / (home.name + ".desktop")
    identity = (c.SCHEMA + "/" + home.name + "\n").encode("ascii")
    if not os.path.lexists(marker):
        c.require(create and not os.path.lexists(home) and not host.stopped(home))
        try:
            with marker.open("xb") as stream:
                stream.write(identity)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            raise c.Refusal("busy") from None
    info = marker.lstat()
    c.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == len(identity)
              and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
              and marker.resolve(strict=True) == marker)
    with marker.open("r+b", buffering=0) as stream:
        c.require(os.path.samestat(info, os.fstat(stream.fileno())))
        stream.seek(len(identity))
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise c.Refusal("busy") from None
        stream.seek(0)
        c.require(stream.read(len(identity)) == identity and os.path.samestat(info, marker.lstat()))
        yield
        c.require(os.path.samestat(info, marker.lstat()))


def process(packet, profile):
    genie, host = runtime()
    c.require(re.fullmatch(host.TRIAL, profile), "bad_launcher")
    home = host.WORK / profile
    action = packet["action"]
    c.require(not host.stopped(home), "stopped")
    # A first comparison acquires its lock before W28 creates the home. An
    # overlapping status must respect that lock even during initialization.
    if action != "compare" and not os.path.lexists(home) and not os.path.lexists(home.with_suffix(".desktop")):
        c.require(action == "status")
        result = {"jobs": []}
    else:
        with exclusive(host, home, action == "compare"):
            c.require(not host.stopped(home), "stopped")
            raw = genie.execute(c.command(packet), profile)
            if action in ("status", "restart"):
                result = c.inventory(raw)
            else:
                from scaffold.runner import genie_notes
                c.require(genie_notes.ROOT == host.RELEASE)
                result = c.report(packet, raw, home, genie_notes)
            c.require(not host.stopped(home), "stopped")
    return c.output(dict(c.SAFETY, ok=True, action=action, result=result))


def reply(raw, profile):
    try:
        return 0, process(c.parse(raw), profile)
    except c.Refusal as exc:
        return 2, c.failure(str(exc))
    except Exception as exc:
        reason = {"controller busy": "busy", "STOP": "stopped"}.get(str(exc), "unavailable")
        return 2, c.failure(reason)


def receive(fd):
    chunks = bytearray()
    while len(chunks) <= c.MAX_INPUT:
        part = os.read(fd, c.MAX_INPUT + 1 - len(chunks))
        if not part:
            break
        chunks.extend(part)
    return bytes(chunks)


def serve(profile):
    """Only the fixed desktop entry and the disposable smoke driver call this function."""
    started = time.monotonic()
    msvcrt.setmode(0, os.O_BINARY)
    destination = os.dup(1)
    msvcrt.setmode(destination, os.O_BINARY)
    os.set_inheritable(destination, False)
    # A dependency printing a traceback or a diagnostic cannot corrupt the pipe.
    with open(os.devnull, "wb", buffering=0) as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    received, finished = threading.Event(), threading.Event()
    sending = threading.Lock()

    def send(data):
        while data:
            written = os.write(destination, data)
            if not written:
                raise BrokenPipeError
            data = data[written:]

    def deadline():
        if received.wait(INPUT_SECONDS) and finished.wait(max(0, started + TOTAL_SECONDS - time.monotonic())):
            return
        try:
            if sending.acquire(False):
                send(c.failure("timeout"))
        finally:
            # W28's Windows job is kill-on-close. The next request must recover
            # through the original lease and publication fences.
            os._exit(2)

    threading.Thread(target=deadline, daemon=True).start()
    try:
        raw = receive(0)
        received.set()
        code, data = reply(raw, profile)
        with sending:
            send(data)
            finished.set()
        return code
    except OSError:
        return 2
    finally:
        os.close(destination)


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.stdout.buffer.write(c.failure("bad_request"))
        raise SystemExit(2)
    raise SystemExit(serve(PROFILE))
