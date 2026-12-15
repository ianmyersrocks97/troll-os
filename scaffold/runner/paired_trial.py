"""W19 development fixture. A single trusted host, a fixed child and two public tasks."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import ssl
import stat
import struct
import subprocess
import sys
import threading
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec

PUBLIC = {"HX-PAIR-A": bytes(range(128)), "HX-PAIR-B": bytes(range(256)) * 12}
ROLE = b"worker/HIVE-024/file_checksum/"
DNS = "checksum.worker.invalid"
ROOT = Path(__file__).parents[2]
HERE = Path.cwd()
MAX = 8192
LIMIT = 8


class Denied(Exception):
    """Never stringify a peer response, exception, certificate or path."""


def require(ok):
    if not ok:
        raise Denied


def running():
    for stop in (ROOT / "STOP", ROOT / "ledger/overseer/STOP", HERE / "STOP"):
        try:
            stop.lstat()
        except FileNotFoundError:
            continue
        raise InterruptedError


def private():
    return ec.generate_private_key(ec.SECP256R1())


def issue(key, role, issuer=None):
    ca = issuer is None
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, role)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name if ca else issuer[0].subject)
            .public_key(key.public_key() if ca else key).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(seconds=10)).not_valid_after(now + timedelta(minutes=3))
            .add_extension(x509.BasicConstraints(ca, 0 if ca else None), critical=True))
    if not ca:
        purpose = x509.ExtendedKeyUsageOID.SERVER_AUTH if role == DNS else x509.ExtendedKeyUsageOID.CLIENT_AUTH
        cert = (cert.add_extension(x509.SubjectAlternativeName([x509.DNSName(role)]), critical=False)
                .add_extension(x509.ExtendedKeyUsage([purpose]), critical=True))
    return cert.sign(issuer[1] if issuer else key, hashes.SHA256())


def pin(cert):
    return cert.fingerprint(hashes.SHA256())


def context(root, leaf, key, server):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cadata=root.public_bytes(ser.Encoding.DER))
    require(ctx.keylog_filename is None and (server or ctx.check_hostname))
    if server:
        ctx.num_tickets = 0
    if leaf is not None:
        # Fresh owner-only profile. No shared name, caller path, or persistent key.
        path = HERE / ("key-" + secrets.token_hex(16))
        require(HERE.resolve(strict=True) == HERE)
        password = secrets.token_hex(32).encode()
        stream = path.open("xb")
        try:
            with stream:
                stream.write(leaf.public_bytes(ser.Encoding.PEM))
                stream.write(key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8,
                                               ser.BestAvailableEncryption(password)))
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    and info.st_nlink == 1 and path.resolve(strict=True) == path)
            ctx.load_cert_chain(str(path), password=password)
        finally:
            path.unlink()
    return ctx


class Pipe:
    """Bootstrap publicly shareable certificates, then one small write per TLS record."""
    def __init__(self, src, dst, forward=False):
        self.src, self.dst, self.forward = src, dst, forward
        self.rx = self.tx = self.copied = 0
        self.deadline = time.monotonic() + 24

    def check(self):
        running()
        require(time.monotonic() < self.deadline and self.rx + self.tx < 131072)

    def hop(self, block):
        if not self.forward or not hasattr(self, "tls"):
            return block
        # An additional local copy and framing pass, no second channel.
        packet = struct.pack("!H", len(block)) + block
        size, = struct.unpack("!H", packet[:2])
        require(size == len(packet) - 2)
        self.copied += size
        return packet[2:]

    def send(self, block):
        self.check()
        require(0 < len(block) <= MAX)
        wire = struct.pack("!H", len(block)) + self.hop(block)
        require(self.dst.write(wire) == len(wire))
        self.dst.flush()
        self.tx += len(wire)

    def exact(self, n):
        data = self.src.read(n)
        if len(data) != n:
            raise EOFError
        return data

    def receive(self):
        self.check()
        n, = struct.unpack("!H", self.exact(2))
        require(0 < n <= MAX)
        self.rx += n + 2
        return self.hop(self.exact(n))

    def pump(self, method, *args):
        for _ in range(12):
            try:
                return method(*args)
            except ssl.SSLWantReadError:
                self.flush()
                self.rx_bio.write(self.receive())
            finally:
                self.flush()
        raise Denied

    def flush(self):
        if self.tx_bio.pending:
            self.send(self.tx_bio.read())

    def secure(self, ctx, expected, server):
        self.rx_bio, self.tx_bio = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = ctx.wrap_bio(self.rx_bio, self.tx_bio, server_side=server,
                                server_hostname=None if server else DNS)
        self.pump(self.tls.do_handshake)
        peer = sha256(self.tls.getpeercert(binary_form=True)).digest()
        require(peer == expected)
        self.peer = peer

    def write(self, block):
        self.check()
        require(0 < len(block) <= 4096 and self.pump(self.tls.write, block) == len(block))

    def read(self):
        self.check()
        data = self.pump(self.tls.read, 4097)
        require(0 < len(data) <= 4096)
        return data


def worker():
    pipe = Pipe(sys.stdin.buffer, sys.stdout.buffer)
    key = private()
    pipe.send(key.public_key().public_bytes(ser.Encoding.DER, ser.PublicFormat.SubjectPublicKeyInfo))
    root, leaf = (x509.load_der_x509_certificate(pipe.receive()) for _ in range(2))
    pipe.secure(context(root, leaf, key, True), pipe.receive(), True)
    pipe.write(ROLE + pin(leaf))
    seen = set()
    for _ in range(10):
        request = pipe.read()
        if request == b"end":
            pipe.write(b"bye")
            return
        header, raw = request.split(b"\n", 1)
        grant = json.loads(header)
        require(set(grant) == {"peer", "work_id", "source", "operation", "owner", "attempt",
                               "generation", "expires_ns", "digest"})
        require(grant["peer"] == pin(leaf).hex() and grant["source"] == "public-fixture"
                and grant["operation"] == "file_checksum" and raw == PUBLIC[grant["work_id"]]
                and grant["digest"] == sha256(raw).hexdigest()
                and time.time_ns() < grant["expires_ns"])
        binding = sha256(request).digest()
        require(binding not in seen)
        seen.add(binding)
        digest = sha256(raw[:64])
        pipe.write(b"started" + binding)
        signal = pipe.read()
        if signal == b"cancel":
            pipe.write(b"cancelled")
            continue
        require(signal == b"finish")
        digest.update(raw[64:])
        pipe.write(binding + digest.digest())
    raise Denied


@contextmanager
def connection(forward=False, fault=None):
    """Spawn the reviewed test worker inside the inherited kill-on-close Job."""
    running()
    launcher = ROOT / "scaffold/runner/test_paired_trial.py"
    require(sha256(launcher.read_bytes()).digest() == LAUNCHER)
    child = subprocess.Popen([sys.executable, "-IB", "-S", str(launcher), "_worker"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=dict(os.environ), cwd=HERE, creationflags=subprocess.CREATE_NO_WINDOW)
    pipe = Pipe(child.stdout, child.stdin, forward)
    timer = threading.Timer(24, child.kill)
    timer.start()
    try:
        public = ser.load_der_public_key(pipe.receive())
        require(isinstance(public, ec.EllipticCurvePublicKey) and isinstance(public.curve, ec.SECP256R1))
        root_key, host_key = private(), private()
        root = issue(root_key, "trial.invalid")
        host = issue(host_key.public_key(), "driver.invalid", (root, root_key))
        leaf = issue(public, DNS, (root, root_key))
        pipe.send(root.public_bytes(ser.Encoding.DER))
        pipe.send(leaf.public_bytes(ser.Encoding.DER))
        pipe.send(pin(leaf) if fault == "wrong-driver" else pin(host))
        ctx = context(root, None if fault == "missing" else host, host_key, False)
        # This host choice comes from enrollment, never from the advertisement.
        pipe.approved = pin(leaf)
        pipe.secure(ctx, pin(host) if fault == "wrong-worker" else pipe.approved, False)
        require(pipe.read() == ROLE + pipe.peer)
        pipe.child = child
        if fault == "timeout":
            timer.cancel()
            timer.join(timeout=1)
            elapsed = threading.Event()

            def interrupt():
                elapsed.set()
                child.kill()
            timer = threading.Timer(.15, interrupt)
            timer.start()
            try:
                pipe.read()  # intentionally withhold work
            except EOFError:
                require(elapsed.is_set())
                raise TimeoutError from None
            raise AssertionError
        yield pipe
        if child.poll() is None:
            pipe.write(b"end")
            require(pipe.read() == b"bye")
            require(child.wait(timeout=2) == 0)
    finally:
        timer.cancel()
        timer.join(timeout=1)
        if fault in ("missing", "wrong-driver"):
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        if child.poll() is None:
            child.kill()
        child.wait(timeout=2)
        child.stdin.close()
        child.stdout.close()
        with child.stderr:
            require(child.stderr.read(1) == b"")
        require(child.poll() is not None and not timer.is_alive())
        require(not list(HERE.glob("key-*")))
        if fault in ("missing", "wrong-driver"):
            require(child.returncode == (11 if fault == "missing" else 12))


LAUNCHER = sha256((ROOT / "scaffold/runner/test_paired_trial.py").read_bytes()).digest()


def sensors():
    """Synthetic W06 sample only. No hardware API, provider, or telemetry."""
    now = time.monotonic()
    return dict(at=now, obs_at=now, cpu=10, gpu=5, temp_c=42, activeFps=60,
                ram_free=5 << 30, ram_total=16 << 30, disk_free=8 << 30, disk_total=20 << 30,
                vram_free=1 << 30, vram_used=1 << 30, vram_total=2 << 30,
                renderTotalFrames=60, renderSkippedFrames=0, outputTotalFrames=60, outputSkippedFrames=0)


@contextmanager
def task(host, work_id):
    """Private HIVE Store and W08 scope. Only the host chooses a fixture."""
    import continuation as c
    from contextlib import closing
    running()
    require(type(work_id) is str and work_id in PUBLIC)
    folder = HERE / ("store-" + secrets.token_hex(8))
    folder.mkdir()
    driver = c.Driver(folder)
    with closing(driver.s), driver.lock.locked():
        yield Task(host, driver, work_id)


class Task:
    def __init__(self, host, driver, work_id):
        import continuation as c
        from scaffold.runner import file_primitives as files
        self.host, self.d = host, driver
        self.path = driver.root / "receipt.json"
        self.directory = HERE / ("files-" + secrets.token_hex(8))
        (self.directory / "source").mkdir(parents=True)
        raw = PUBLIC[work_id]
        with (self.directory / "source/fixture.bin").open("xb") as stream:
            stream.write(raw)
        self.spec = dict(name="w19", report="file_checksum", work_id=work_id, digest=sha256(raw).hexdigest(),
                         source="public-fixture", policy=c.binding(driver.p), paid_usd=0,
                         base={"head": sha256(Path(__file__).read_bytes()).hexdigest()})
        self.jid = driver.s.enqueue_once("hx/w19", self.spec)
        self.request = dict(work_id=work_id, operation="file_checksum", argument="fixture.bin",
                            capability=files.OPERATIONS["file_checksum"])
        self.manifest = (("fixture.bin", self.spec["digest"]),)

    def local(self):
        """Direct W08 fallback. Re-run independently for result verification."""
        from scaffold.runner import file_primitives as files
        running()
        digest = files.input_digest(self.directory, self.manifest, self.request)
        grant = files.stage.Grant(self.spec["work_id"], "file_checksum", self.directory / "result",
                                  digest, time.time_ns() + LIMIT * 10**9)
        submit = self.host.bind_files(directory=self.directory, grant=grant, manifest=self.manifest,
                                      argument="fixture.bin")
        result = submit(self.request)
        require(result == files.Result("HIVE-024", "file_checksum", self.spec["digest"]))
        return bytes.fromhex(result.value)


class Attempt:
    """One explicit approval. The driver alone owns transitions and the receipt."""
    def __init__(self, task, approved):
        import continuation as c
        from scaffold.runner.stage_receipt import Grant
        running()
        d = task.d
        current = d.s.get_job(task.jid)
        require(type(approved) is bytes and len(approved) == 32 and current["spec"] == task.spec)
        self.history = history = d.meta(current)["history"]
        require(not task.path.exists() and not any(row["pending"] for row in history)
                and len(history) < min(2, d.p["max_attempts"]))
        if current["state"] == "RETRY_READY":
            d.s.transition(task.jid, "QUEUED")
        self.task = task
        self.job = job = d.s.claim(secrets.token_hex(16), task.jid)
        require(job and d.renew(job, history)["last_attempt"] == len(history))
        deadline = history[0]["deadline"] if history else time.monotonic() + 20
        self.entry = dict(attempt=len(history) + 1, pending=True, deadline=deadline, debit=0,
                          sensors="fixture", input_bytes=0, model=None)
        history.append(self.entry)
        expires = time.time_ns() + LIMIT * 10**9
        self.lease = dict(owner=job["owner"], generation=job["generation"], peer=approved.hex(),
                          expires=expires / 1e9, pid=os.getpid(), token=c._start_token(os.getpid()))
        self.header = dict(work_id=task.spec["work_id"], source="public-fixture", operation="file_checksum",
                           peer=approved.hex(), owner=job["owner"], generation=job["generation"],
                           attempt=len(history), expires_ns=expires, digest=task.spec["digest"])
        self.grant = Grant(task.spec["work_id"], "file_checksum", task.path, c.binding(self.header), expires)
        self.cancel = threading.Event()
        self.sent = False
        d.checkpoint(job, attempt=len(history), history=history, lease=self.lease)

    def fence(self, pipe, state="RUNNING"):
        import continuation as c
        import resource_window as w
        running()
        d, job = self.task.d, self.job
        live, meta = d.s.get_job(job["id"]), d.meta(job)
        require(type(pipe) is Pipe and pipe.child.poll() is None
                and sha256(pipe.tls.getpeercert(binary_form=True)).hexdigest() == self.header["peer"]
                and live["state"] == state and live["spec"] == self.task.spec
                and live["owner"] == job["owner"] and live["generation"] == job["generation"]
                and meta["lease"] == self.lease and meta["attempt"] == self.entry["attempt"]
                and d.s.get("hx/policy") == d.p == c.policy()
                and self.grant.input_digest == c.binding(self.header)
                and w.assess(sensors()) is None)
        require(self.grant.active())
        self.task.host._check(self.grant)
        pipe.check()
        require(not self.cancel.is_set() and self.grant.active()
                and time.monotonic() < self.entry["deadline"] and time.time() < self.lease["expires"])

    def start(self, pipe, header, raw):
        # Only this canonical, pre-approved packet can cross the boundary.
        import continuation as c
        require(not self.sent and type(header) is dict and len(header) == len(self.header)
                and all(type(k) is str and type(v) in (int, str) for k, v in header.items())
                and header == self.header and c.binding(header) == self.grant.input_digest
                and type(raw) is bytes and raw == PUBLIC[self.task.spec["work_id"]])
        request = json.dumps(self.header, sort_keys=True, separators=(",", ":")).encode() + b"\n" + raw
        self.binding = sha256(request).digest()
        self.fence(pipe)
        self.task.local()
        self.task.host._permit(self.grant)
        self.fence(pipe)
        self.sent = True
        pipe.write(request)
        self.entry["input_bytes"] = len(raw)
        self.task.d.checkpoint(self.job, history=self.history)
        require(pipe.read() == b"started" + self.binding)

    def answer(self, pipe):
        require(self.sent)
        try:
            self.fence(pipe)
        except Denied:
            pipe.write(b"cancel")
            require(pipe.read() == b"cancelled")
            raise
        pipe.write(b"finish")
        self.reply = pipe.read()
        return self.reply

    def stop(self, reason):
        running()
        d = self.task.d
        require(d.s.get_job(self.job["id"])["state"] == "RUNNING" and d.meta(self.job)["lease"] == self.lease)
        self.entry.update(pending=False, reason=reason)
        d.checkpoint(self.job, history=self.history, lease=None)
        retry = reason == "disconnect" and self.entry["attempt"] == 1
        d.finish(self.job, "RETRY_READY" if retry else "BLOCKED", {"reason": reason})
        self.grant.revoke()

    def commit(self, pipe, answer):
        import continuation as c
        self.fence(pipe)
        require(self.sent and type(answer) is bytes and len(answer) == 64 and answer[:32] == self.binding)
        task, job = self.task, self.job
        d = task.d
        expected = task.local()
        require(answer[32:] == expected and answer == getattr(self, "reply", None))
        d.transition(job, "VERIFYING")
        usage = dict(input_tokens=0, output_tokens=0, total_tokens=0, paid_usd=0,
                     peak_ram=None, peak_vram=None, energy_j=None, gpu_minutes=None,
                     unknowns=["fixture sensors only, no attributed hardware measurements"])
        rec = dict(work_id=self.grant.work_id, status="PASS", scope="same-host synthetic only",
                   verdict=dict(sha256=expected.hex(), generation=job["generation"], attempt=self.entry["attempt"]),
                   input_digest=self.grant.input_digest, usage=usage, routes_used=[{"kind": "pipe-mtls-checksum"}])
        self.entry.update(usage=usage, debit=c.usage(rec))
        d.checkpoint(job, history=self.history)
        d.transition(job, "REVIEWING")
        task.host._permit(self.grant)
        require(not os.path.lexists(task.path))
        self.fence(pipe, "REVIEWING")
        require(c.receipt_effect.write_once(task.path, rec) == "created")
        self.entry.update(pending=False, sha256=sha256(task.path.read_bytes()).hexdigest())
        d.checkpoint(job, history=self.history, lease=None)
        d.finish(job, "PROMOTED", {"sha256": self.entry["sha256"], "scope": rec["scope"]})
        self.grant.revoke()
        return rec
