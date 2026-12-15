"""W16 fixed document reader. The trusted Windows application owns every decision."""
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

ROOT = Path("/mnt/d/hive-work/hx-resume-20261213/integration")
PROGRAM = "scaffold/workspace/contained_preview.py"
PACKETS = "ledger/overseer/packets"
SCRATCH = ROOT / PACKETS / "W16-CONTAINED/a1"
LOCALE = {"LC_ALL": "C.UTF-8"}
PY = "/usr/bin/python3"
READY = b"restricted\n"


def check(ok):
    if not ok:
        raise ValueError("preview refused")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def linux():
    check(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
          and sys.version_info[:3] == (3, 12, 3) and os.getresuid() == (1000, 1000, 1000)
          and os.uname().machine == "x86_64" and os.uname().release.startswith("6.18."))
    check(Path(PY).resolve() == Path("/usr/bin/python3.12")
          and sha(Path(PY).read_bytes()) == "6aadb2fdb67d93edade833a074619e6be6b060d25ef47b0cebb6f0aa952bd410")

    def no_network(event, _):
        if event.startswith("socket."):
            raise PermissionError

    sys.addaudithook(no_network)


def restrict():
    """W03 on x86_64. No grants for any of the sixteen filesystem rights."""
    import ctypes
    import errno
    import resource

    here = Path.cwd()
    check(here == here.resolve() and here.parent == SCRATCH and re.fullmatch("probe-[a-z0-9_]{8}", here.name))
    check(sys.orig_argv == [PY, "-IB", "-S", str(ROOT / PROGRAM), "reader"]
          and dict(os.environ) == LOCALE and len(os.listdir("/proc/self/task")) == 1)
    descriptors = []
    for name in os.listdir("/proc/self/fd"):
        try:
            info = os.fstat(int(name))
        except OSError as exc:
            check(exc.errno == errno.EBADF)
        else:
            check(stat.S_ISFIFO(info.st_mode))
            descriptors.append(int(name))
    check(sorted(descriptors) == [0, 1, 2] and os.path.samestat(os.fstat(1), os.fstat(2))
          and not os.path.samestat(os.fstat(0), os.fstat(1)))
    sentinel = here / "probe"
    public = ROOT / PACKETS / "W03/a1/s9-abi-probe.json"
    check(public.resolve() == public and
          sha(public.read_bytes()) == "9f0ef63d01f54fbed4878db802c8c22fa02d7cc3e257ef01669624cb8c4c8ddd")
    check(sentinel.resolve() == sentinel and sentinel.stat().st_nlink == 1 and sentinel.read_bytes() == b"unchanged")
    os.close(os.open(sentinel, os.O_WRONLY | os.O_NOFOLLOW))
    b"A".decode("cp437")  # Load the ZIP filename codec before denying all opens.
    for key, n in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CPU, 2),
                   (resource.RLIMIT_AS, 96 << 20)):
        resource.setrlimit(key, (n, n))
    api = ctypes.CDLL(None)
    api.syscall.restype = ctypes.c_long
    check(api.syscall(444, None, ctypes.c_size_t(0), 1) == 7)
    rights = ctypes.c_uint64(0xffff)
    fd = api.syscall(444, ctypes.byref(rights), ctypes.c_size_t(8), 0)
    check(fd >= 3)
    try:
        check(api.prctl(38, 1, 0, 0, 0) == 0 and api.prctl(39, 0, 0, 0, 0) == 1)
        check(api.syscall(446, fd, 0) == 0)
    finally:
        os.close(fd)
    for path, mode in ((sentinel, os.O_RDONLY), (public, os.O_RDONLY), (sentinel, os.O_WRONLY)):
        try:
            fd = os.open(path, mode | os.O_NOFOLLOW)
        except PermissionError as exc:
            check(exc.errno == errno.EACCES)
        else:
            os.close(fd)
            raise ValueError


def extract(raw):
    """Only fixed, previously admitted archives. No extraction to disk or rendering."""
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        items = bundle.infolist()
        check(len(items) == 5 and all(0 < i.file_size <= 1024 and i.compress_type == 8 for i in items))
        files = {i.filename: bundle.read(i) for i in items}
    index = files["index.html"]
    title, = re.findall(rb"<h1>([^<]+)</h1>", index)
    image, = re.findall(rb'<img src="([^"]+)" alt="([^"]+)">', index)
    page, link = re.search(rb'<a href="([^"]+)">([^<]+)</a>', index).groups()
    paragraph, = re.findall(rb"<p>([^<]+)</p>", files[page.decode("ascii")])
    style, = re.findall(rb'<link rel="stylesheet" href="([^"]+)">', index)
    tile, = re.findall(rb"url\(([^)]+)\)", files[style.decode("ascii")])
    lines = (title + b"  /  index.html", image[1] + b"  /  " + image[0],
             link + b"  /  " + page, paragraph, b"Style  /  " + style + b"  +  " + tile)
    check(all(re.fullmatch(rb"[ -~]{1,48}", line) for line in lines))
    return b"\n".join(lines)


def reader():
    restrict()
    check(os.write(1, READY) == len(READY))
    data = sys.stdin.buffer.read(2049)
    check(0 < len(data) <= 2048)
    text = extract(data)
    check(os.write(1, text) == len(text))


# Exit before defining the supervisor or loading any application, policy or verifier.
if __name__ == "__main__" and sys.argv[1:] == ["reader"]:
    try:
        linux()
        reader()
    except BaseException:
        raise SystemExit(1) from None
    raise SystemExit(0)


def relay(mode):
    """Trusted Linux end of the pipe. No site bytes cross to the reader before READY."""
    import signal
    import subprocess
    import tempfile

    def timeout(*_):
        raise TimeoutError

    linux()
    check(Path.cwd() == ROOT and SCRATCH.resolve(strict=True) == SCRATCH
          and mode in ("read", "stall") and sys.orig_argv == [PY, "-IB", "-S", PROGRAM, mode])
    signal.signal(signal.SIGALRM, timeout)
    stop = ROOT / "ledger/overseer/STOP"
    check(not os.path.lexists(stop) and not os.path.lexists(SCRATCH / "STOP"))
    with tempfile.TemporaryDirectory(dir=SCRATCH, prefix="probe-") as tmp:
        probe = Path(tmp) / "probe"
        with probe.open("xb") as f:
            f.write(b"unchanged")
        cmd = [PY, "-IB", "-S", str(ROOT / PROGRAM), "reader"]
        with subprocess.Popen(cmd, cwd=tmp, env=LOCALE, close_fds=True, start_new_session=True, bufsize=0,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            status, result = "error", b""
            try:
                signal.alarm(7)
                check(child.stdout.readline(64) == READY and not os.path.lexists(stop))
                if mode == "stall":
                    os.kill(child.pid, signal.SIGSTOP)
                print("ready", child.pid, flush=True)
                raw = sys.stdin.buffer.read(2049)
                if not raw:
                    status = "cancel"
                else:
                    check(len(raw) <= 2048 and not os.path.lexists(stop))
                    check(child.stdin.write(raw) == len(raw))
                    child.stdin.close()
                    if mode == "stall":
                        signal.setitimer(signal.ITIMER_REAL, 0.25)
                    result = child.stdout.read(257)
                    check(0 < len(result) <= 256 and not child.stdout.read(1) and child.wait() == 0 and not os.path.lexists(stop))
                    status = "ok"
            except TimeoutError:
                status = "timeout"
            except Exception:
                pass
            finally:
                signal.alarm(0)
                if child.poll() is None:
                    child.kill()
                code = child.wait(timeout=2)
                try:
                    os.waitpid(child.pid, os.WNOHANG)
                except ChildProcessError:
                    pass
                else:
                    raise ValueError
        check(probe.read_bytes() == b"unchanged")
    check(not os.path.lexists(tmp))
    print("reaped", child.pid, code, status, flush=True)
    if status == "ok":
        sys.stdout.buffer.write(result)


if __name__ == "__main__":
    try:
        relay(sys.argv[1])
    except BaseException:
        raise SystemExit(1) from None
    raise SystemExit(0)


# Windows trusted host only.
import json
import subprocess
import threading
import time
from contextlib import contextmanager

from scaffold.runner import site_recipe as site
from scaffold.workspace import test_pantheon_desk as w15

TOOL = "site.preview.read_text"
WSL = Path("C:/Windows/System32/wsl.exe")
WSL_PIN = "51d92e6e565162f4a84f2c9b34cc320ae24f3d5a2c6141fac4b8d122b05146fc"
EVIDENCE = w15.BASE / PACKETS / "W16/a1/s9-contained-stdio.json"
PROBE_PIN = "7edb6e9b98ab7202afd67f97f2ff8f8709ef5b5f4785faf6c4c60008622420e2"
# Independent reading order and literal text from the reviewed W11 fixture identities.
EXPECTED = {
    "prints": b"Woodcuts  /  index.html\nHill print  /  hill.svg\nStudio notes  /  studio.html\n"
              b"Hand carved, then printed on rice paper.\nStyle  /  ink.css  +  grain.svg",
    "glass": b"Glass forms  /  index.html\nCobalt bowl  /  bowl.svg\nProcess  /  kiln.html\n"
             b"Cast blue glass, cooled slowly and polished.\nStyle  /  light.css  +  grid.svg",
}


def running(here):
    if any(os.path.lexists(p) for p in (w15.LEDGER / "STOP", here / "state/STOP",
                                        w15.BASE / PACKETS / "W16-CONTAINED/a1/STOP")):
        raise ValueError("STOP")


def verify(name, data):
    if type(data) is not bytes or data != EXPECTED[name]:
        raise ValueError("display mismatch")
    return data.decode("ascii")


def path_for(root, jid):
    check(re.fullmatch(r"wo-[0-9a-f]{16}", jid))
    return root / "state/output/workorders" / jid / "step-2/attempt-1/preview.zip"


def permission(m, gateway, evidence, tool=TOOL):
    path = path_for(Path.cwd(), evidence["ticket"]["job"])
    check(evidence["path"] == str(path))
    request = dict(kind="PERMISSION_CHECK", tool=tool, allowed_tools=[TOOL], path=str(path),
                   allowed_roots=[str(path.parent)], input_digest=site.digest(evidence))
    identity = m.DecisionRequest.from_mapping(request).sha256()
    answer = gateway.decide(request)
    if answer.outcome == "DENY":
        raise ValueError("gateway denied")
    check(type(answer) is m.Decision and answer.kind is m.DecisionKind.PERMISSION_CHECK
          and answer.outcome == "ALLOW" and answer.inputs_sha256 == identity
          and type(answer.policy_version) is int and answer.policy_version == 1 and tool == TOOL)
    return identity


def evidence_for(host, source):
    from scaffold.workspace import pantheon_desk as desk
    job, view = host.inspect()
    raw, result = host.archive()
    check(job["state"] == "VERIFIED" and result == view["result"]["sha256"])
    return dict(ticket=host.ticket, job=w15.report(desk, job, view), path=job["steps"][1]["accepted"],
                operation=TOOL, consent="v", source=source, manifest=site.SCOPES[host.name][0],
                archive=sha(raw), display=sha(EXPECTED[host.name]), tree=w15.tree(host.root))


def view_class(desk):
    from textual.binding import Binding

    class Reading(desk.Preview):
        BINDINGS = [Binding("v", "read_preview", priority=True)]

        def __init__(self, host, m, source, reopened):
            super().__init__(host)
            self.source = source
            self.reopened = reopened
            self.module = m
            self.gateway = m.DecisionGateway(m.ContextPolicy(policy_path=host.root / "policy.yaml",
                                                              store_root=host.root))

        def action_read_preview(self):
            self.choose("v")

        def show(self, page, progress, body, hint):
            if "2 of 2   /   Verified" in progress:
                hint = "V Read site text   O Receipts   Q Close"
            super().show(page, progress, body, hint)

        def navigate(self, key):
            if key != "v":
                return super().navigate(key)
            self.host.ready()
            request = evidence_for(self.host, self.source)
            identity = permission(self.module, self.gateway, request)
            self.host.ready()
            # The isolated Desk can only ask its trusted parent. It never spawns the worker.
            challenge = os.urandom(16).hex()
            send(sys.__stdout__.buffer, dict(request=request, permission=identity, challenge=challenge))
            answer = receive(sys.__stdin__.buffer)
            check(answer["binding"] == site.digest([site.digest([identity, request]), challenge]))
            body = verify(self.host.name, answer["text"].encode("ascii"))
            check(evidence_for(self.host, self.source) == request
                  and permission(self.module, self.gateway, request) == identity
                  and time.time_ns() < answer["expires"])
            self.host.ready()
            self.show("Saved site" if self.reopened else "Site text", "Verified  /  5 local files  /  Text only",
                      body, "O Receipts   T Status   Q Close")

    return Reading


def send(stream, obj):
    raw = site.canonical(obj) + b"\n"
    check(len(raw) <= 8192 and stream.write(raw) == len(raw))
    stream.flush()


def receive(stream):
    raw = stream.readline(8193)
    check(0 < len(raw) <= 8192 and raw.endswith(b"\n"))
    doc = json.loads(raw)
    check(raw == site.canonical(doc) + b"\n")
    return doc


@contextmanager
def pipes(command, cwd, env, timeout):
    with subprocess.Popen(command, cwd=cwd, env=env, close_fds=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            yield proc
        finally:
            timer.cancel()
            timer.join()
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)


def worker(grant, current, fault=None):
    """A fresh fixed WSL relay. The only data sent is the original accepted ZIP."""
    current()
    check(WSL.resolve(strict=True) == WSL and sha(WSL.read_bytes()) == WSL_PIN)
    w15.blob(EVIDENCE, PROBE_PIN)
    mode = "stall" if fault == "stall" else "read"
    command = [str(WSL), "--distribution", "hexgenie", "--user", "hexgenie", "--cd", str(ROOT).replace("\\", "/"),
               "--exec", PY, "-IB", "-S", PROGRAM, mode]
    start = time.monotonic()
    with pipes(command, w15.BASE, {"SystemRoot": "C:\\Windows", "WINDIR": "C:\\Windows"}, 24) as proc:
        challenge = proc.stdout.readline(64)
        if fault == "bad_ready":
            challenge = challenge.replace(b"ready", b"open")
        ready = re.fullmatch(rb"([a-z]+) ([1-9]\d{0,8})\n", challenge)
        check(ready)
        if fault == "revoke":
            grant.revoke()
        try:
            check(ready[1] == b"ready")
            raw = current()
        except Exception:
            raw = b""
        check(proc.stdin.write(raw) == len(raw))
        proc.stdin.close()
        ending = proc.stdout.readline(80)
        data = proc.stdout.read(257)
        check(proc.wait(timeout=3) == 0 and len(data) <= 256)
    done = re.fullmatch(rb"reaped (\d+) (-?\d+) (ok|timeout|cancel)\n", ending)
    check(done and done[1] == ready[2])
    status, code = done[3].decode(), int(done[2])
    check((status, code) in (("ok", 0), ("timeout", -9), ("cancel", -9)))
    print("Linux", int(done[1]), "reaped", code, status, "EACCES read x2 write x1", "sent", len(raw), "bytes",
          "seconds", round(time.monotonic() - start, 3), flush=True)
    if status == "cancel" and not raw and not data:
        raise ValueError("cancelled before transfer")
    if status == "timeout" and raw and not data:
        raise ValueError("worker deadline")
    check(status == "ok" and raw and current() == raw)
    return data


def closed(here, directory, tree):
    check(os.path.samestat(directory, site.authority._directory(here)) and w15.tree(here) == tree)


class Session:
    """One trusted parent per approved sample. Retain a witness, never a second Store."""
    def __init__(self, here, name, source):
        from scaffold.runner.test_site_recipe import site as fixture
        check(here.parent == w15.PACKET and re.fullmatch("desk-[a-z0-9_]{8}", here.name)
              and not any(here.iterdir()) and name in EXPECTED)
        self.directory = site.authority._directory(here)
        self.here, self.name, self.source = here, name, source
        self.files = fixture(name)
        check(site.digest({n: sha(b) for n, b in self.files.items()}) == site.SCOPES[name][0])
        self.saved = self.grant = None

    def unchanged(self):
        running(self.here)
        closed(self.here, self.directory, self.saved["request"]["tree"])

    def accept(self, message):
        req = message["request"]
        ticket, job = req["ticket"], req["job"]
        path = path_for(self.here, ticket["job"])
        check(req == dict(ticket=ticket, job=job, path=str(path), operation=TOOL, consent="v",
                          source=self.source, manifest=site.SCOPES[self.name][0], archive=job["outputs"][1]["preview.zip"],
                          display=sha(EXPECTED[self.name]), tree=req["tree"])
              and re.fullmatch("[0-9a-f]{64}", message["permission"]) and len(message) == 2
              and ticket["name"] == self.name and ticket["job"] == job["job"]
              and job["state"] == "VERIFIED" and job["desired"] == "RUNNING"
              and job["attempts"] == [1, 1] and len(job["receipts"]) == 2 and job["result"]
              and job["disk_admitted"] and all(job["policy"]) and job["verdict"])
        if self.saved is None:
            self.saved = json.loads(site.canonical(message))
        check(site.canonical(self.saved) == site.canonical(message))
        self.unchanged()
        return path, site.digest([message["permission"], req])

    def read(self, message, challenge, fault=None):
        check(re.fullmatch("[0-9a-f]{32}", challenge))
        path, scope = self.accept(message)
        binding = site.digest([scope, challenge])
        if self.grant:
            self.grant.revoke()
        grant = self.grant = site.authority.Grant(self.saved["request"]["ticket"]["job"], TOOL, path, binding,
                                                  time.time_ns() + 32_000_000_000)

        def current():
            check(grant.active() and grant.operation == TOOL and grant.work_id == message["request"]["ticket"]["job"]
                  and self.accept(message) == (grant.destination, scope) and grant.input_digest == binding)
            w15.blob(w15.BASE / PROGRAM, self.source)
            raw = site.read(path, 2048)
            check(sha(raw) == message["request"]["archive"])
            site.archive(raw, self.files)
            running(self.here)
            check(grant.active())
            return raw

        try:
            result = worker(grant, current, fault)
            if fault == "substitute":
                result = result.replace(b"Hill print", b"Mill print")
            if fault == "malformed":
                result += b"\x1b[2J"
            text = verify(self.name, result)
            current()
            return dict(binding=binding, text=text, expires=grant.expires_ns)
        except BaseException:
            grant.revoke()
            raise
