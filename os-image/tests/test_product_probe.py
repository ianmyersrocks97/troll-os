"""Host-only product probe controls. Synthetic guests and evidence. No VM, mount, network or install.

Run: python -IB test_product_probe.py [test|contract|security|stock|all]
"""
import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ENTRY = Path(__file__).with_name("product_probe.py")
probe = SimpleNamespace(**runpy.run_path(str(ENTRY)))
require = probe.require
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
STOCK_FLAG = "HIVE_W14_V1:"
BOOT_A, BOOT_B = "789650af-b313-4333-9456-db63728b77ac", "2c208041-1f5f-43b9-910a-1d311e64316f"
EXPECTED = dict(image_id="hexgenieos-dev.20261216", media_sha256="ab" * 32)
NS, W14, BASE = probe.stock()
FILES = probe.inventory()


def rejects(action, *args, **kw):
    try:
        action(*args, **kw)
    except ValueError:
        return
    raise RuntimeError("control accepted: " + action.__name__)


def synthetic():
    """Small made-up evidence with the same shape as the pinned W14 packets."""
    fed, rel, idx, lb = "f1" * 32, "e1" * 32, "e2" * 32, "e3" * 32
    return dict(
        disks=dict(disks={"/vm/dl/Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2":
                          dict(sha256=fed, size=1000, capacity=5000, backing=None),
                          "/vm/build.qcow2": dict(sha256="d0" * 32, size=9, capacity=50, backing="/vm/dl/x")}),
        inputs=dict(backing=dict(sha256=fed, bytes=1000)),
        debian=dict(inrelease=dict(document_sha256=rel, errors=[], exit=0), index=idx,
                    binary=dict(SHA256=lb)),
        security=dict(inputs=dict(
            trixie=dict(release=rel, until=None, files={"main/binary-amd64/Packages.xz": [idx, 5]}),
            updates=dict(release="aa" * 32, until="Tue, 22 Dec 2026 14:12:13 UTC", files={})),
            sources={"sqlite3=3.46.1-7+deb13u2": {}, "zlib=1.3": {}}),
        abi=dict(platform="Linux x86_64 CPython 3.13.5"))


EV = synthetic()


def issued(pid="fedora44", at=NOW, ttl=900, rng=lambda n: bytes(range(1, n + 1))):
    return probe.issue(pid, at, ev=EV, rng=rng, ttl=ttl)


def guest(pid="fedora44", token=None, boot=BOOT_A, expected=EXPECTED, files=FILES, **change):
    """What a correct product guest prints, built from the public contract."""
    start = issued(pid)
    start = dict(start, challenge=token or start["challenge"])
    profile = probe.profiles(EV, BASE)[pid]
    record = dict(probe.want(profile, start, expected, boot, files, W14, BASE), **change)
    return start, record


def serial(record, prefix=b"HIVE_PRODUCT_V1:"):
    raw = record if type(record) is bytes else probe.wire(record)
    return b"\x1b[0mboot\r\n" + prefix + base64.b64encode(raw) + b"\r\npoweroff\r\n"


def check(start, console, now=NOW, seen=None, expected=EXPECTED):
    return probe.verify(start, expected, console, now, seen, ev=EV)


def test():
    one, two = issued(), issued(at=NOW + timedelta(seconds=5))
    require(one["challenge"] == "0102030405060708090a0b0c0d0e0f10" and one["profile"] == "fedora44")
    require(one["expires_utc"] == "2026-12-16T12:15:00+00:00" and two["issued_utc"].endswith("12:00:05+00:00"))
    require(one["delivery"] == dict(fw_cfg=dict(name=probe.FW_CFG, string=one["challenge"]),
                                    kernel_arg="hexgenie.challenge=" + one["challenge"]))
    require("cloud" not in json.dumps(one).lower())
    start, record = guest()
    rejects(check, dict(start, delivery={}), serial(record))
    rejects(check, dict(start, delivery=dict(start["delivery"], kernel_arg="hexgenie.challenge=other")), serial(record))
    rejects(issued, ttl=True)
    rejects(check, start, serial(record), now=NOW + timedelta(seconds=900))
    require(len({probe.issue("fedora44", NOW, ev=EV)["challenge"] for _ in range(8)}) == 8)
    for pid in probe.PROFILES:
        start, record = guest(pid)
        require(check(start, serial(record)) == record)
    # profiles come out of the pinned real W14 packets, read-only
    real = probe.profiles(probe.load_evidence(), BASE)
    fed, deb = real["fedora44"], real["debian13"]
    require(fed["media"]["sha256"] == "28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f"
            and fed["media"]["bytes"] == 583729152 and (fed["python"], fed["sqlite"]) == ("3.14.3", "3.51.2"))
    require(deb["os"] == "debian:13" and (deb["python"], deb["sqlite"]) == ("3.13.5", "3.46.1")
            and deb["valid_until"] == "2026-12-22T14:12:13+00:00"
            and deb["media"]["inrelease"] == "bfacad4ca61899ce20d4a0d439f29339f66541561b67506364efb88e27dee870")
    require(len(FILES) == 89 and "usr/lib/systemd/user/hexgenie-hive.service" in FILES
            and "usr/share/applications/hexgenie-pantheon.desktop" in FILES)
    # real evidence end to end, then the command line
    real_start = probe.issue("debian13", NOW)
    require(real_start["profile"] == "debian13")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = subprocess.run([sys.executable, "-IB", ENTRY, "issue", "fedora44"], capture_output=True,
                             timeout=60, check=False)
        require(out.returncode == 0 and not out.stderr)
        live = json.loads(out.stdout)
        (tmp / "issued.json").write_text(json.dumps(live))
        (tmp / "expected.json").write_text(json.dumps(EXPECTED))
        profile = probe.profiles(probe.load_evidence(), BASE)["fedora44"]
        record = probe.want(profile, live, EXPECTED, BOOT_A, FILES, W14, BASE)
        cmd = [sys.executable, "-IB", ENTRY, "verify", tmp / "issued.json", tmp / "expected.json", tmp / "l.json"]
        done = subprocess.run(cmd, input=serial(record), capture_output=True, timeout=60, check=False)
        require(done.returncode == 0 and json.loads(done.stdout) == record)
        require(set(json.loads((tmp / "l.json").read_text())) == {BOOT_A, live["challenge"]})
        again = subprocess.run(cmd, input=serial(record), capture_output=True, timeout=60, check=False)
        require(again.returncode != 0 and not again.stdout and again.stderr.strip() == b"product probe rejected")
    print("Issued challenges, verified both profiles from synthetic and pinned real evidence, CLI replay refused")


def contract():
    start, record = guest()
    good = serial(record)
    # stale, future, replayed
    rejects(check, start, good, NOW + timedelta(seconds=901))
    rejects(check, start, good, NOW - timedelta(seconds=1))
    rejects(check, start, good, seen={BOOT_A})
    rejects(check, start, good, seen={start["challenge"]})
    rejects(check, dict(start, expires_utc="2026-12-16T14:00:01+00:00"), good)
    rejects(check, dict(start, issued_utc="2026-12-16T12:00:00"), good)
    for bad in ({**start, "challenge": "A" * 32}, {**start, "profile": "ubuntu"},
                {k: v for k, v in start.items() if k != "delivery"}, {**start, "extra": 1}):
        rejects(check, bad, good)
    rejects(check, issued(ttl=3600) | {"expires_utc": "2026-12-16T13:00:01+00:00"}, good)
    rejects(issued, ttl=3601)
    rejects(issued, "ubuntu")
    rejects(issued, rng=lambda n: bytes(n))
    rejects(issued, rng=lambda n: b"\x01" * (n - 1))
    rejects(probe.issue, "fedora44", datetime(2026, 12, 16, 12, 0), ev=EV)
    # wrong challenge in the record, stale proof from another trial
    other, stale = guest(token="9" * 32)
    rejects(check, start, serial(stale))
    rejects(check, other, serial(record))
    # console shape
    for bad in (b"", good + good, good[:-12], good[20:], good.replace(b"_V1:", b"_V2:"),
                good.replace(b"\nHIVE", b" HIVE"), good.replace(b"_V1:", b"_V1:!"),
                good.replace(b"\r\npoweroff", b"=\r\npoweroff"), serial(b"{"), serial(b"[]"),
                serial(probe.wire(record) + probe.wire(record)),
                serial(b'{"uid":0,' + probe.wire(record)[1:]), serial(json.dumps(record).encode()),
                good + bytes(5 * 1024 * 1024)):
        rejects(check, start, bad)
    # missing, extra, wrong and self-declared fields
    for field in record:
        rejects(check, start, serial({k: v for k, v in record.items() if k != field}))
    rejects(check, start, serial(dict(record, passed=True)))
    rejects(check, start, serial(dict(record, boot_id="0" * 36)))
    rejects(check, start, serial(dict(record, boot_id=BOOT_A.replace("-4", "-1", 1))))
    for field, value in dict(os="debian:13", machine="aarch64", sqlite="3.46.1", python="3.13.5",
                             network=["lo", "eth0"], uid=0, gid=0, fresh_marker=False, profile="debian13",
                             archive="0" * 64, image_id="other", payload_sha256="0" * 64).items():
        rejects(check, start, serial(dict(record, **{field: value})))
    for field, value in dict(trial="9" * 32, observed=W14.EXPECTED[::-1], files={}, passed=True).items():
        rejects(check, start, serial(dict(record, result=dict(record["result"], **{field: value}))))
    # inventory: missing, empty, changed, extra, renamed
    name = sorted(FILES)[0]
    for files in ({}, {k: v for k, v in FILES.items() if k != name}, dict(FILES, **{name: "0" * 64}),
                  dict(FILES, extra="1" * 64), {("x/" + k): v for k, v in FILES.items()}):
        rejects(check, start, serial(dict(record, inventory=files, payload_sha256=probe.payload_digest(files))))
    rejects(check, start, serial({k: v for k, v in record.items() if k not in ("inventory", "payload_sha256")}))
    # a Debian record never proves Fedora and the reverse
    d_start, d_record = guest("debian13")
    require((record["os"], record["python"], record["sqlite"]) == ("fedora:44", "3.14.3", "3.51.2")
            and (d_record["os"], d_record["python"], d_record["sqlite"]) == ("debian:13", "3.13.5", "3.46.1")
            and d_record["profile"] == "debian13")
    rejects(check, start, serial(d_record))
    rejects(check, d_start, serial(record))
    rejects(check, dict(d_start, profile="fedora44"), serial(d_record))
    # Debian lock expiry
    deb_end = datetime(2026, 12, 22, 14, 12, 13, tzinfo=timezone.utc)
    wide = dict(d_start, expires_utc=probe.stamp(deb_end + timedelta(seconds=1)),
                issued_utc=probe.stamp(deb_end - timedelta(seconds=1)))
    check(wide, serial(d_record), deb_end - timedelta(seconds=1))
    rejects(check, wide, serial(d_record), deb_end)
    rejects(probe.issue, "debian13", deb_end, ev=EV)
    # expected identity is mandatory and must differ from the stock media
    for bad in (None, {}, dict(image_id="x"), dict(media_sha256="ab" * 32), dict(EXPECTED, extra=1),
                dict(EXPECTED, image_id=""), dict(EXPECTED, image_id="a b"), dict(EXPECTED, media_sha256="AB" * 32),
                dict(EXPECTED, media_sha256="f1" * 32), dict(EXPECTED, media_sha256="ab" * 31)):
        rejects(check, start, good, expected=bad)
    rejects(check, d_start, serial(d_record), expected=dict(EXPECTED, media_sha256="e1" * 32))
    # replay ledger is honoured across profiles
    check(start, good)
    print("Rejected stale, future, replayed, malformed, incomplete, wrong-profile, expired and self-declared proofs")


def security():
    for name in EV:
        rejects(probe.profiles, {k: v for k, v in EV.items() if k != name}, BASE)
    cases = [
        lambda e: e["inputs"]["backing"].update(sha256="0" * 64),
        lambda e: e["inputs"]["backing"].update(bytes=1),
        lambda e: e["disks"]["disks"].update({"/vm/other.qcow2": dict(sha256="1" * 64, size=1, capacity=2,
                                                                       backing=None)}),
        lambda e: e["disks"]["disks"].pop("/vm/dl/Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2"),
        lambda e: e["debian"]["inrelease"].update(document_sha256="0" * 64),
        lambda e: e["debian"]["inrelease"].update(errors=["bad"]),
        lambda e: e["debian"].update(index="0" * 64),
        lambda e: e["debian"]["binary"].update(SHA256="xyz"),
        lambda e: e["security"]["sources"].clear(),
        lambda e: e["security"]["sources"].update({"sqlite3=3.45.0-1+deb13u1": {}}),
        lambda e: e["security"]["inputs"]["updates"].update(until=None),
        lambda e: e["abi"].update(platform="Windows CPython 3.13.5"),
        lambda e: e["abi"].update(platform="Linux x86_64 PyPy 7"),
    ]
    for mutate in cases:
        changed = deepcopy(EV)
        mutate(changed)
        rejects(probe.profiles, changed, BASE)
    rejects(probe.profiles, EV, dict(BASE, os="fedora:43"))
    # pinned evidence and owner approval
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        rel = Path(probe.APPROVAL[0])
        (tmp / rel).parent.mkdir(parents=True)
        (tmp / rel).write_bytes((probe.ROOT / rel).read_bytes())
        probe.guard(tmp)
        (tmp / "STOP").write_text("")
        rejects(probe.guard, tmp)
        (tmp / "STOP").unlink()
        (tmp / "ledger/overseer").mkdir(exist_ok=True)
        (tmp / "ledger/overseer/STOP").write_text("")
        rejects(probe.guard, tmp)
        rejects(probe.verify, issued(), EXPECTED, b"", NOW, root=tmp, ev=EV)
        rejects(probe.issue, "fedora44", NOW, root=tmp, ev=EV)
        (tmp / "ledger/overseer/STOP").unlink()
        (tmp / rel).write_bytes(b"Ian approved everything")
        rejects(probe.guard, tmp)
        (tmp / rel).unlink()
        rejects(probe.guard, tmp)
        name = probe.EVIDENCE["disks"][0]
        (tmp / name).parent.mkdir(parents=True)
        (tmp / name).write_bytes((probe.ROOT / name).read_bytes() + b" ")
        rejects(probe.load_evidence, tmp)
        (tmp / name).unlink()
        rejects(probe.load_evidence, tmp)
    for bad in ((), ("issue",), ("issue", "x"), ("verify",), ("other", "fedora44"), ("verify", "a", "b", "c", "d")):
        result = subprocess.run([sys.executable, "-IB", ENTRY, *bad], input=b"", capture_output=True,
                                timeout=60, check=False)
        require(result.returncode != 0 and not result.stdout and result.stderr.strip() == b"product probe rejected")
    print("Rejected tampered evidence, changed approval, STOP, bad dispatch and unpinned media locks")


def stock():
    """Old stock behaviour is untouched and cannot be mistaken for product proof."""
    token = "a5" * 16
    stock_probe = NS["check"].__globals__
    stock_probe["guard"] = lambda challenge: NS["require"](len(challenge) == 32)
    stock_probe["fixture"] = lambda: (W14, None)
    require(set(BASE) == {"os", "machine", "python", "sqlite", "uid", "gid", "network", "fresh_marker"}
            and BASE["os"] == "fedora:44")
    sample = dict(challenge=token, os="fedora:44", machine="x86_64", network=["lo"], fresh_marker=True,
                  boot_id=BOOT_A, uid=65534, gid=65534, python="3.14.3", sqlite="3.51.2", archive=W14.ARCHIVE,
                  result=dict(trial=token, files=W14.FILES, observed=W14.EXPECTED))
    old = serial(W14.wire(sample), prefix=b"HIVE_W14_V1:")
    require(NS["check"](token, old) == sample)                # stock acceptance unchanged
    NS["rejects"] = W14.rejects
    for bad in (b"", old + old, old.replace(b"_V1:", b"_V2:"), serial(W14.wire(dict(sample, os="debian:13")),
                                                                    prefix=b"HIVE_W14_V1:")):
        W14.rejects(NS["check"], token, bad)
    # the same stock proof, for either profile, never passes as product
    start = dict(issued(), challenge=token)
    rejects(check, start, old)
    rejects(check, start, old + serial(guest(token=token)[1]))
    rejects(check, start, serial(sample))                         # stock fields under the product prefix
    rejects(check, start, serial(dict(sample, profile="fedora44", image_id="x", inventory={},
                                      payload_sha256=probe.payload_digest({}))))
    rejects(check, issued("debian13") | {"challenge": token}, serial(dict(sample, os="debian:13",
                                                                          python="3.13.5", sqlite="3.46.1")))
    # product proof does not pass the stock checker either
    start, record = guest(token=token)
    W14.rejects(NS["check"], token, serial(record))
    # old stock tests are bound to the earlier checkout's paths and interpreter; they were not touched
    for name in ("guest_probe.py", "test_guest_probe.py"):
        require((probe.ROOT / "os-image/tests" / name).is_file())
    print("Stock probe still accepts stock, rejects its negatives, and stock evidence is not product proof")


if __name__ == "__main__":
    modes = dict(test=test, contract=contract, security=security, stock=stock)
    for fn in (modes.values() if sys.argv[1:] in ([], ["all"]) else [modes[sys.argv[1]]]):
        fn()
