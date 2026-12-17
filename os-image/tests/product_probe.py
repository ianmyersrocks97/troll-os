"""W14 product-guest probe, host side. Offline, stdlib only, virtual disposable guests only.

Separate from guest_probe.py (stock Fedora build guest), whose stock assertions are reused, not copied.
Never starts, mounts or contacts a guest. It issues a challenge, then verifies the console record that
a product guest must emit. cloud-init is not used: delivery is a QEMU fw_cfg string or kernel argument.
"""
import ast
import base64
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import os
import secrets
import stat
import sys
from types import ModuleType
import uuid

ROOT = Path(__file__).resolve().parents[2]
PREFIX = b"HIVE_PRODUCT_V1:"
STOCK_MARK = b"HIVE_W14_"
LINE_LIMIT = 98304      # base64 characters of the product line (inventory is ~100 paths)
TTL_MAX = 3600          # seconds a challenge may live
PROFILES = ("fedora44", "debian13")
HEX32, HEX64 = "[0-9a-f]{32}", "[0-9a-f]{64}"
PACKETS = "ledger/overseer/packets/"
# Existing W14 evidence, pinned over LF-normalised bytes. Re-pin only after review of regenerated evidence.
EVIDENCE = {
    "disks": (PACKETS + "HX-MASTER/a2/fedora.json",
              "6bfd72e9e3f36097bd21975cab0717104646ad3cfdd4547a5536ce706b3cda7c"),
    "inputs": (PACKETS + "W14-GUEST/a1/inputs.json",
               "7025644884c1ca9a0c360a84ad24ae4d90f231f2ddaeff2ec455c3af6ba89cfa"),
    "debian": (PACKETS + "W14-GUEST/a1/debian/signed-build-inputs.json",
               "655ed3357f90f154c0a5be0fafeba7f9a6ec391882198e551b6d305d6caea6af"),
    "security": (PACKETS + "HX-MASTER/a2/bootstrap-security.json",
                 "286576c7c595185f050cfb22f32743ce9d632189f671fefcf508cd7a252595ca"),
    "abi": (PACKETS + "HX-MASTER/a2/abi-projection.json",
            "967fdac2658aae92823eeab21444e2f5b6688d8ccf46fd145b2ea5b040792f71"),
}
# Owner approval: disposable offline guests only (2026-12-15).
APPROVAL = (PACKETS + "W14-GUEST/a1/approval.md",
            "d0b54a7f0e02b528966589aeb57e0894e89ed3412fded00941d3d29e4477b07e")
FW_CFG = "opt/hexgenie/challenge"     # proposed; must be proven in a real guest
KERNEL_ARG = "hexgenie.challenge"     # proposed; must be proven in a real guest


def require(condition, why="invalid product trial"):
    if not condition:
        raise ValueError(why)


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def closed(action):
    """Any surprise, including a missing file or wrong type, is a rejection."""
    def run(*args, **kw):
        try:
            return action(*args, **kw)
        except (OSError, TypeError, KeyError, IndexError, AttributeError) as error:
            raise ValueError("%s: %r" % (action.__name__, error)) from None
    run.__name__ = action.__name__
    return run


@closed
def read(root, rel, pin, limit=1 << 20):
    path = Path(root) / rel
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size <= limit, "file kind or size " + rel)
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(data).hexdigest() == pin, "pin " + rel)
    return data


def guard(root=ROOT):
    """Fail closed on STOP files and on a changed owner approval. No other authority is assumed."""
    for stop in ("STOP", "ledger/overseer/STOP", PACKETS + "W14-GUEST/a1/STOP", PACKETS + "W14-DUAL/a1/STOP"):
        require(not os.path.lexists(Path(root) / stop), "STOP")
    read(root, *APPROVAL)


# ---- stock assertions, reused from guest_probe.py and the W14 controller ------------------------------

@closed
def stock(root=ROOT):
    """Return (guest_probe namespace, W14 controller module, stock record fields)."""
    source = Path(root) / "os-image/tests/guest_probe.py"
    verified = read(root, "os-image/tests/guest_probe.py",
                    "f28a58b1c00c9133bf149b47a44dda19961f1f9542e8d100c99d7c0505b6f4e0")
    ns = dict(__name__="guest_probe", __file__=str(source))
    exec(compile(verified, str(source), "exec"), ns)
    path = Path(root) / "os-image/tests/test_comparison_fixture.py"
    code = path.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(code).hexdigest() == ns["CONTROLLER"], "controller")
    w14 = ModuleType("w14")
    exec(compile(code, str(path), "exec"), w14.__dict__)
    require(w14.digest(w14.wire(w14.EXPECTED)) == w14.ORACLE, "oracle")
    # The stock record literals live inside guest_probe.check; read them from its source, never copy.
    fields = {}
    for node in ast.walk(ast.parse(verified)):
        if isinstance(node, ast.FunctionDef) and node.name == "check":
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "dict":
                    for kw in call.keywords:
                        try:
                            fields[kw.arg] = ast.literal_eval(kw.value)
                        except ValueError:
                            pass
    keys = {"os", "machine", "python", "sqlite", "uid", "gid", "network", "fresh_marker"}
    require(keys <= fields.keys() and fields["os"] == "fedora:44", "stock fields")
    return ns, w14, {k: fields[k] for k in keys}


# ---- evidence driven profiles --------------------------------------------------------------------------

def load_evidence(root=ROOT):
    return {name: json.loads(read(root, *pin)) for name, pin in EVIDENCE.items()}


def one(items, why):
    items = list(items)
    require(len(items) == 1, why)
    return items[0]


@closed
def profiles(ev, base):
    """Build both profiles from W14 locks. Cross-checks every shared identity; any gap rejects."""
    # Fedora: the signed Cloud Base backing is the *stock* media. Python/SQLite come from the stock probe.
    name, disk = one(((n, d) for n, d in ev["disks"]["disks"].items()
                      if d.get("backing") is None), "one Fedora backing")
    release = re.fullmatch(r".*/(Fedora-Cloud-Base-Generic-(\d+)-[0-9.]+\.x86_64\.qcow2)", name)
    require(release, "Fedora media name")
    backing = ev["inputs"]["backing"]
    require(re.fullmatch(HEX64, disk["sha256"]) and disk["sha256"] == backing["sha256"]
            and disk["size"] == backing["bytes"] and disk["capacity"] > disk["size"], "Fedora media lock")
    fedora = dict(id="fedora44", os="fedora:" + release[2], media=dict(
        role="stock-backing", name=release[1], sha256=disk["sha256"], bytes=disk["size"]),
        valid_until=None, python=base["python"], sqlite=base["sqlite"], machine=base["machine"])
    require(fedora["os"] == base["os"], "Fedora identity differs from stock")
    # Debian: signed trixie release + live-build, no prebuilt guest media exists. Locks expire.
    sec, signed = ev["security"], ev["debian"]
    trixie = sec["inputs"]["trixie"]
    index = trixie["files"]["main/binary-amd64/Packages.xz"][0]
    lock = dict(inrelease=signed["inrelease"]["document_sha256"], index=signed["index"],
                live_build=signed["binary"]["SHA256"])
    require(lock["inrelease"] == trixie["release"] and lock["index"] == index
            and all(re.fullmatch(HEX64, v) for v in lock.values()), "Debian lock mismatch")
    require(not signed["inrelease"]["errors"] and signed["inrelease"]["exit"] == 0, "Debian signature")
    src = one((m for m in (re.fullmatch(r"sqlite3=(\d+\.\d+\.\d+)-\S+\+deb(\d+)u\d+", k)
                           for k in sec["sources"]) if m), "one sqlite source")
    py = re.search(r"CPython (3\.\d+\.\d+)", ev["abi"]["platform"])
    require(py and "Linux x86_64" in ev["abi"]["platform"], "Debian ABI")
    until = [parsedate_to_datetime(v["until"]) for v in sec["inputs"].values() if v["until"]]
    require(until and all(u.tzinfo for u in until), "Debian expiry")
    debian = dict(id="debian13", os="debian:" + src[2], media=dict(role="release-lock", **lock),
                  valid_until=min(until).astimezone(timezone.utc).isoformat(), python=py[1],
                  sqlite=src[1], machine="x86_64")
    return {"fedora44": fedora, "debian13": debian}


def stock_hashes(profile):
    return {v for v in profile["media"].values() if isinstance(v, str) and re.fullmatch(HEX64, v)}


# ---- product inventory ---------------------------------------------------------------------------------

@closed
def inventory(root=ROOT):
    """Exact payload the product must ship: reuse os-image/hive/stage.py destinations and pins."""
    stage = "os-image/hive/stage.py"
    mod = dict(__name__="stage", __file__=str(Path(root) / stage))
    code = read(root, stage, "cebb91d59004dd96b0a4899e1d3b52c5fcc6fc5cebb2fbac300e46c7084759da")
    exec(compile(code, mod["__file__"], "exec"), mod)
    raw = read(root, "os-image/hive/payload.json", "409aaf96383232fa67215e4328c38790ad0585ee3278850230254ff1f2f06d10")
    manifest, app, dest = json.loads(raw), mod["APP"], mod["DEST"]
    files = {(app / "os-image/hive/payload.json").as_posix(): sha256(raw).hexdigest()}
    for group in ("project", "cmp"):
        for key, pin in manifest[group].items():
            p = Path(key)
            out = (dest[p.suffix] / p.name if p.suffix in dest else app / p).as_posix()
            require(out not in files and re.fullmatch(HEX64, pin), "payload entry " + key)
            files[out] = pin
    require(len(files) > 50, "payload too small")
    return files


def payload_digest(files):
    return sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ---- challenge issue ---------------------------------------------------------------------------------

def stamp(moment):
    require(moment.tzinfo is not None and moment.utcoffset() == timedelta(0), "UTC time required")
    return moment.isoformat()


def when(text):
    moment = datetime.fromisoformat(text)
    require(stamp(moment) == text, "time form")
    return moment


def live(profile, now):
    require(profile["valid_until"] is None or now < when(profile["valid_until"]), "locks expired")


@closed
def issue(pid, now, *, root=ROOT, ev=None, rng=secrets.token_bytes, ttl=900):
    guard(root)
    require(pid in PROFILES and type(ttl) is int and 0 < ttl <= TTL_MAX, "profile or ttl")
    _, _, base = stock(root)
    profile = profiles(ev or load_evidence(root), base)[pid]
    live(profile, now)
    raw = rng(16)
    require(type(raw) is bytes and len(raw) == 16 and len(set(raw)) > 1, "challenge entropy")
    token = raw.hex()
    return {"challenge": token, "profile": pid, "issued_utc": stamp(now),
            "expires_utc": stamp(now + timedelta(seconds=ttl)),
            "delivery": {"fw_cfg": {"name": FW_CFG, "string": token}, "kernel_arg": f"{KERNEL_ARG}={token}"}}


# ---- verification ------------------------------------------------------------------------------------

def want(profile, issued, expected, boot_id, files, w14, base):
    """The one record a correct product guest emits. Stock fields reuse the stock expectations."""
    return dict(base, profile=profile["id"], challenge=issued["challenge"], boot_id=boot_id,
                os=profile["os"], python=profile["python"], sqlite=profile["sqlite"], archive=w14.ARCHIVE,
                result=dict(trial=issued["challenge"], files=w14.FILES, observed=w14.EXPECTED),
                image_id=expected["image_id"], inventory=files, payload_sha256=payload_digest(files))


@closed
def verify(issued, expected, console, now, seen=None, *, root=ROOT, ev=None):
    """Return the verified record or raise ValueError. `seen` holds earlier boot ids and challenges."""
    guard(root)
    seen = seen if seen is not None else set()
    require(type(issued) is dict and set(issued) == {"challenge", "profile", "issued_utc", "expires_utc",
                                                      "delivery"}, "issued fields")
    token, pid = issued["challenge"], issued["profile"]
    require(type(token) is str and re.fullmatch(HEX32, token) and pid in PROFILES, "issued values")
    require(issued["delivery"] == {"fw_cfg": {"name": FW_CFG, "string": token},
                                   "kernel_arg": f"{KERNEL_ARG}={token}"}, "challenge delivery mismatch")
    start, end = when(issued["issued_utc"]), when(issued["expires_utc"])
    require(start <= now < end and end - start <= timedelta(seconds=TTL_MAX), "stale or future challenge")
    require(token not in seen, "challenge reused")
    _, w14, base = stock(root)
    profile = profiles(ev or load_evidence(root), base)[pid]
    live(profile, now)
    require(type(expected) is dict and set(expected) == {"image_id", "media_sha256"}, "expected fields")
    require(type(expected["image_id"]) is str and re.fullmatch(r"[A-Za-z0-9._:+-]{1,128}",
                                                                expected["image_id"]), "image id")
    media = expected["media_sha256"]
    require(type(media) is str and re.fullmatch(HEX64, media) and media not in stock_hashes(profile),
            "product media must differ from the stock lock")
    require(type(console) is bytes and len(console) <= 4 * 1024 * 1024, "console")
    require(STOCK_MARK not in console, "stock probe output is not product proof")
    require(console.count(b"HIVE_PRODUCT_") == 1, "product line count")
    match = re.search(rb"^" + PREFIX + rb"([A-Za-z0-9+/=]{4,%d})\r?\n" % LINE_LIMIT, console, re.M)
    require(match, "product line")
    raw = base64.b64decode(match[1], validate=True)
    require(base64.b64encode(raw) == match[1], "base64 form")
    record = json.loads(raw)
    require(type(record) is dict, "record kind")
    boot = record.get("boot_id")
    require(type(boot) is str and str(uuid.UUID(boot)) == boot and uuid.UUID(boot).version == 4,
            "boot id")
    require(boot not in seen, "boot id reused")
    files = inventory(root)
    reference = want(profile, issued, expected, boot, files, w14, base)
    for field in reference:
        require(field in record, "missing " + field)
    require(record.keys() == reference.keys(), "unexpected field")
    for field, value in reference.items():
        require(record[field] == value, "mismatch " + field)
    require(raw == wire(reference), "non-canonical record")
    guard(root)
    return reference


# ---- command line --------------------------------------------------------------------------------------

def utcnow():
    return datetime.now(timezone.utc)


if __name__ == "__main__":
    try:
        if sys.argv[1] == "issue" and len(sys.argv) == 3:
            answer = issue(sys.argv[2], utcnow())
        elif sys.argv[1] == "verify" and len(sys.argv) == 5:
            issued, expected, ledger = (Path(p) for p in sys.argv[2:])
            used = set(json.loads(ledger.read_text()) if ledger.exists() else [])
            answer = verify(json.loads(issued.read_text()), json.loads(expected.read_text()),
                            sys.stdin.buffer.read(4 * 1024 * 1024 + 1), utcnow(), used)
            ledger.write_text(json.dumps(sorted(used | {answer["boot_id"], answer["challenge"]})))
        else:
            raise ValueError("usage")
        print(json.dumps(answer, separators=(",", ":"), sort_keys=True))
    except Exception:
        sys.exit("product probe rejected")
