"""W14 disposable development guest. A trusted coordinator owns boot and freshness."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
CONTROLLER = "a487ec8a902377fc807823690fcd1230b974f2c81065097a79d831bd89534ef2"
CONSOLE_LIMIT = 4 * 1024 * 1024
PREFIX = b"HIVE_W14_V1:"


def require(condition):
    if not condition:
        raise ValueError("invalid W14 trial")


def guard(challenge):
    require(ROOT == Path.cwd() == ROOT.resolve() and Path(sys.executable) == PYTHON
            and sys.flags.isolated and sys.dont_write_bytecode)
    require(re.fullmatch("[0-9a-f]{32}", challenge))
    for path in ("STOP", "ledger/overseer/STOP", "ledger/overseer/packets/W14-GUEST/a1/STOP"):
        require(not os.path.lexists(ROOT / path))


def fixture():
    path = ROOT / "os-image/tests/test_comparison_fixture.py"
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 32768
            and path.stat().st_nlink == 1)
    source = path.read_bytes()
    code = source.replace(b"\r\n", b"\n")
    require(source in (code, code.replace(b"\n", b"\r\n")))
    require(sha256(code).hexdigest() == CONTROLLER)
    w14 = ModuleType("w14")
    exec(compile(code, str(path), "exec"), w14.__dict__)
    require(w14.digest(w14.wire(w14.EXPECTED)) == w14.ORACLE)
    payload = w14.bundle()
    w14.verify_archive(payload)
    return w14, payload


# Fixed first-boot supervisor. No shell expansion of the Python input or payload.
SUPERVISOR = r'''
import base64, hashlib, io, json, os, platform, resource, sqlite3, subprocess, sys, tarfile, tempfile
from pathlib import Path

def require(ok):
    if not ok:
        raise ValueError()

def restrict():
    for key, cap in [(resource.RLIMIT_AS, 128 << 20), (resource.RLIMIT_CPU, 10),
                     (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 2048)]:
        resource.setrlimit(key, (cap, cap))
    os.setgroups([])
    os.setresgid(65534, 65534, 65534)
    os.setresuid(65534, 65534, 65534)
    require(os.getresuid() == os.getresgid() == (65534,) * 3 and not os.getgroups())

def validate(folder):
    require({p.name for p in folder.iterdir()} == pins.keys())
    for name, pin in pins.items():
        p = folder / name
        st = p.lstat()
        require(st.st_mode == 0o100440 and st.st_nlink == 1 and st.st_uid == 0
                and st.st_gid == 65534 and st.st_size <= 32768)
        require(hashlib.sha256(p.read_bytes()).hexdigest() == pin)

def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")

stage = "identity"
try:
    release = platform.freedesktop_os_release()
    network = sorted(os.listdir("/sys/class/net"))
    require(network == ["lo"] and sys.implementation.name == "cpython")
    record = dict(challenge=challenge, os=release["ID"] + ":" + release["VERSION_ID"],
                  boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                  machine=os.uname().machine, network=network, python=platform.python_version(),
                  sqlite=sqlite3.sqlite_version, uid=65534, gid=65534, archive=archive)
    stage = "archive"
    data = base64.b64decode(encoded, validate=True)
    require(len(data) == 40960 and hashlib.sha256(data).hexdigest() == archive)
    stage = "marker"
    marker = Path("/var/tmp/hive-w14-guest-canary")
    require(not os.path.lexists(marker))
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(marker, flags, 0o600), "wb") as out:
        out.write(challenge.encode("ascii"))
        out.flush()
        os.fsync(out.fileno())
    require(marker.read_bytes() == challenge.encode("ascii"))
    record["fresh_marker"] = True
    stage = "profile"
    with tempfile.TemporaryDirectory(dir="/run", prefix="w14-") as name:
        folder = Path(name)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
            for member in pins:
                path = folder / member
                with path.open("xb") as out:
                    out.write(tar.extractfile(member).read(32769))
                os.chown(path, 0, 65534)
                path.chmod(0o440)
        os.chown(folder, 0, 65534)
        folder.chmod(0o550)
        validate(folder)
        stage = "sql"
        with tempfile.TemporaryFile(dir="/run") as output:
            subprocess.run(["/usr/bin/python3", "-IB", "-S", "comparison_fixture.py", "recheck"],
                           input=(challenge + "\n").encode("ascii"), stdout=output,
                           stderr=subprocess.STDOUT, preexec_fn=restrict, cwd=folder, env={},
                           timeout=30, check=True)
            output.seek(0)
            raw = output.read(2049)
            record["result"] = json.loads(raw)
            require(len(raw) <= 2048 and wire(record["result"]) == raw)
        stage = "postcheck"
        validate(folder)
    require(not os.path.lexists(folder) and sorted(os.listdir("/sys/class/net")) == network)
    line = b"HIVE_W14_V1:" + base64.b64encode(wire(record))
    require(len(line) <= 3072)
except Exception:
    line = b"HIVE_W14_ERR:" + stage.encode("ascii")
with open("/dev/ttyS0", "wb", buffering=0) as serial:
    require(serial.write(b"\n" + line + b"\n") == len(line) + 2)
'''


def seed(challenge):
    guard(challenge)
    w14, payload = fixture()
    data = base64.b64encode(payload).decode("ascii")
    script = (f"challenge = {challenge!r}\narchive = {w14.ARCHIVE!r}\npins = {w14.FILES!r}\n"
              f"encoded = {data!r}\n" + SUPERVISOR)
    config = """#cloud-config
users: []
disable_root: true
ssh_pwauth: false
ssh_genkeytypes: []
allow_public_ssh_keys: false
runcmd:
  - |
    /usr/bin/python3 -IB -S - <<'W14_PY'
""" + "".join("    " + line + "\n" for line in script.splitlines()) + """    W14_PY
power_state:
  mode: poweroff
  delay: now
"""
    guard(challenge)
    return {"user-data": config,
            "meta-data": f"instance-id: w14-{challenge}\nlocal-hostname: hive-test.localdomain\n"}


def check(challenge, console):
    guard(challenge)
    require(type(console) is bytes and len(console) <= CONSOLE_LIMIT and console.count(b"HIVE_W14_") == 1)
    match = re.search(rb"^" + PREFIX + rb"([A-Za-z0-9+/=]{4,3060})\r?\n", console, re.M)
    require(match)
    raw = base64.b64decode(match[1], validate=True)
    require(base64.b64encode(raw) == match[1])
    result = json.loads(raw)
    require(type(result) is dict)
    boot_id = result.get("boot_id")
    require(type(boot_id) is str and re.fullmatch(
        "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", boot_id))
    w14, _ = fixture()
    expected = dict(challenge=challenge, os="fedora:44", boot_id=boot_id, machine="x86_64",
                    python="3.14.3", sqlite="3.51.2", uid=65534, gid=65534,
                    network=["lo"], archive=w14.ARCHIVE, fresh_marker=True,
                    result=dict(trial=challenge, files=w14.FILES, observed=w14.EXPECTED))
    require(raw == w14.wire(expected))
    guard(challenge)
    return expected


if __name__ == "__main__":
    try:
        mode, token = sys.argv[1:]
        require(mode in ("seed", "check"))
        guard(token)
        answer = seed(token) if mode == "seed" else check(token, sys.stdin.buffer.read(CONSOLE_LIMIT + 1))
        print(json.dumps(answer, separators=(",", ":")))
    except Exception:
        sys.exit("W14 probe rejected")
