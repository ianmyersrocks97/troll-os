"""W14 controller. Two fixed development hosts, no VM or route authority."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
import tarfile
import time
import types

WIN = Path("D:/hive-work/hx-resume-20261213/integration")
LINUX = "/mnt/d/hive-work/hx-resume-20261213/integration"
ROOT = WIN if os.name == "nt" else Path(LINUX)
PACKETS = ROOT / "ledger/overseer/packets"
SCRATCH = PACKETS / "W14-FIXTURE/a1"
ENTRY = "os-image/tests/test_comparison_fixture.py"
PYTHON = r"C:\Users\ianmy\AppData\Local\Programs\Python\Python311\python.exe"
WSL = [r"C:\Windows\System32\wsl.exe", "--distribution", "hexgenie", "--user", "hexgenie",
       "--cd", LINUX, "--exec", "/usr/bin/python3", "-IB", "-S", ENTRY, "child"]
TOOLS = {"windows": ["win32", "3.11.9", "3.45.1"], "hexgenie": ["linux", "3.12.3", "3.45.1"]}
PUBLIC = ROOT / "evals/hive_sql"
DRIVER = "comparison_fixture.py"
FILES = {
    DRIVER: "2c45773a531ecee1f61fcfd6a9c345fb10ea7c7714976b0cccb4ba236088cfd0",
    "cases.json": "3de9d461156ee49a183318752bd03fadbd602b541e4d5f803a9cb90d31a96ec5",
    "sqlcheck.py": "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac",
    "shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
}
ARCHIVE = "4b8cc3d638745bc469d55ec0888e70815ebf8dadd5c4aafb2ac97f4417f443df"
CASES = [
    ["SELECT COUNT(*) FROM customers", [[40]], False],
    ["SELECT COUNT(1) FROM customers", [[40]], False],
    ["SELECT COUNT(*) - 1 FROM customers", [[40]], False],
    ["SELECT id FROM customers ORDER BY id LIMIT 2", [[1], [2]], True],
    ["SELECT id FROM customers ORDER BY id DESC LIMIT 2", [[1], [2]], True],
    ["DELETE FROM customers", None, False],
]
ORACLE = "16020698eac74ba0f043671ad47776882c394dbf58d36167680a73e4e013b9c8"
MATCH = "result matches"
DIFF = "result differs"
EXPECTED = [
    [sql, rows, reason, reason == MATCH]
    for (sql, _, _), (rows, reason) in zip(CASES, [
        ([[40]], MATCH), ([[40]], MATCH), ([[39]], DIFF),
        ([[1], [2]], MATCH), ([[40], [39]], DIFF), (None, "not a SELECT/WITH statement"),
    ], strict=True)
]


def require(condition, why):
    if not condition:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def wire(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")


def guard():
    require(ROOT == Path.cwd() == ROOT.resolve() and Path(__file__) == ROOT / ENTRY, "root")
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.implementation.name == "cpython",
            "isolation")
    if os.name == "nt":
        host = "windows"
        require(Path(sys.executable) == Path(PYTHON), "interpreter")
    else:
        host = "hexgenie"
        require(sys.executable == "/usr/bin/python3" and os.getuid() == os.geteuid() == 1000
                and os.uname().machine == "x86_64", "distro")
    require([sys.platform, sys.version.split()[0], sqlite3.sqlite_version] == TOOLS[host], "tools")
    directory(SCRATCH)
    for path in [ROOT, PACKETS.parent, SCRATCH]:
        require(not os.path.lexists(path / "STOP"), "STOP")
    return host


def directory(folder):
    require(folder.is_relative_to(ROOT) and ".." not in folder.parts, "location")
    part = ROOT
    for segment in folder.relative_to(ROOT).parts:
        part /= segment
        s = part.lstat()
        require(stat.S_ISDIR(s.st_mode) and not getattr(s, "st_file_attributes", 0) & 1024,
                "directory link")


def read(path, pin, source=False):
    directory(path.parent)
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size <= 32768
            and not getattr(s, "st_file_attributes", 0) & 1024, "file kind or size")
    with path.open("rb") as fp:
        require(os.path.samestat(s, os.fstat(fp.fileno())), "replacement")
        data = fp.read(32769)
    require(len(data) == s.st_size, "size")
    if source and b"\r" in data:
        lf = data.replace(b"\r\n", b"\n")
        require(b"\r" not in lf and lf.replace(b"\n", b"\r\n") == data, "mixed EOL")
        data = lf
    require(digest(data) == pin, "pin " + path.name)
    return data


def references():
    require(digest(wire(EXPECTED)) == ORACLE, "acceptance policy")
    print("host oracle", ORACLE)
    tools = read(PACKETS / "W14/a1/s9-local-tools.json",
                 "0722e6d7f261e79b3d38e1ac6ee1d5eb2aee7a652beb90b289a8d50177cc8305")
    pins = read(PACKETS / "W14/a1/s9-comparison-pins.json",
                "43fc5420fe98e0f10be553b649d864bb634da26b75876ac6f37c53a23b4bf413")
    gates = read(PACKETS / "S0-09/a1/s9-gates.json",
                 "6fdd7a049c639476700d23aab83dea41223d37748baff96178e2cd8e71c275fe")
    refs = json.loads(pins)
    require(json.loads(tools)["history"]["receipt_sha256"] == refs["historical_receipt_sha256"]
            == json.loads(gates)["sha256"], "history")
    for name in ("reports/W00_BASELINE.md", "reports/W01_OWNERSHIP.md"):
        read(ROOT / name, refs["host_and_fixture"][name])
    for arm in ("debian", "bootc"):
        print("reference", arm, digest(wire(refs[arm])))


def public():
    db = PUBLIC / "data/shop.sqlite"
    directory(db.parent)
    for suffix in ("-wal", "-shm", "-journal"):
        require(not os.path.lexists(str(db) + suffix), "sidecar")
    return (read(PUBLIC / "sqlcheck.py", FILES["sqlcheck.py"], source=True),
            read(db, FILES["shop.sqlite"]))


def pack(parts):
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in parts:
            entry = tarfile.TarInfo(name)
            entry.mode = 0o444
            entry.size = len(data)
            tar.addfile(entry, BytesIO(data))
    return output.getvalue()


def bundle():
    checker, db = public()
    driver = read(ROOT / "os-image/scripts" / DRIVER, FILES[DRIVER], source=True)
    return pack([(DRIVER, driver), ("cases.json", wire(CASES)),
                 ("sqlcheck.py", checker), ("shop.sqlite", db)])


def verify_archive(data):
    require(type(data) is bytes and len(data) == 40960 and digest(data) == ARCHIVE, "archive")
    # Never extract. Compare each header before reading its bounded content.
    result = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r:") as tar:
        for name, entry in zip(FILES, tar, strict=True):
            require((entry.name, entry.type, entry.mode, entry.uid, entry.gid, entry.mtime,
                     entry.uname, entry.gname, entry.linkname) ==
                    (name, tarfile.REGTYPE, 0o444, 0, 0, 0, "", "", "")
                    and 0 < entry.size <= 32768, "member")
            member = tar.extractfile(entry).read(32769)
            require(digest(member) == FILES[name], "member digest")
            result[name] = member
    return result


def profile(folder):
    require(folder.parent == SCRATCH and re.fullmatch("trial-[0-9a-f]{32}", folder.name), "profile")
    directory(folder)
    require(folder.resolve(strict=True).as_posix() == folder.as_posix(), "alias")
    seen = set()
    for p in folder.iterdir():
        require(p.name in FILES and p.name not in seen, "unexpected file")
        seen.add(p.name)
    require(seen == FILES.keys(), "missing file")
    return {name: read(folder / name, pin) for name, pin in FILES.items()}


@contextmanager
def stage(trial, payload):
    guard()
    require(re.fullmatch("[0-9a-f]{32}", trial), "challenge")
    parts = verify_archive(payload)
    folder = SCRATCH / ("trial-" + trial)
    folder.mkdir(mode=0o700)
    owned = []
    try:
        for name, data in parts.items():
            with (folder / name).open("xb") as f:
                owned.append((folder / name, os.fstat(f.fileno())))
                f.write(data)
        require(profile(folder) == parts, "scratch")
        yield folder
    finally:
        directory(folder)
        for path, identity in owned:
            require(os.path.samestat(identity, path.lstat()), "cleanup identity")
            path.unlink()
        folder.rmdir()
        require(not os.path.lexists(folder), "cleanup")


def load_fixed(data, name):
    require(name in (DRIVER, "sqlcheck.py") and digest(data) == FILES[name], "module identity")
    module = types.ModuleType(name[:-3])
    sys.modules[module.__name__] = module
    exec(compile(data, name, "exec"), module.__dict__)
    return module


def fallback():
    # Direct replay using only the public owners. No guest or archive dependency.
    checker, before = public()
    owner = load_fixed(checker, "sqlcheck.py")
    rows = []
    for query, expected, ordered in CASES:
        result = owner.check(PUBLIC / "data/shop.sqlite", query, expected, ordered, False)
        rows.append([result.sql, result.rows, result.reason, result.passed])
    require(public() == (checker, before) and wire(rows) == wire(EXPECTED), "fallback")
    return rows


def child(host, mode):
    require(sys.flags.no_site and mode in ("child", "fallback"), "child")

    def offline(event, args):
        if event.startswith(("socket.", "subprocess.", "os.system", "os.exec", "os.spawn",
                             "os.fork", "os.startfile", "_winapi.CreateProcess")):
            raise PermissionError(event)

    sys.addaudithook(offline)
    line = sys.stdin.buffer.read(34)
    require(re.fullmatch(b"[0-9a-f]{32}\n", line), "challenge")
    trial = line[:-1].decode("ascii")
    if mode == "fallback":
        require(host == "windows", "host")
        observation = {"trial": trial, "observed": fallback()}
    else:
        folder = SCRATCH / ("trial-" + trial)
        parts = profile(folder)
        # Rebuild independently against the archive pin on each host.
        require(verify_archive(pack(parts.items())) == parts, "rebuild")
        driver = load_fixed(parts[DRIVER], DRIVER)
        observation = driver.run(folder, trial)
        require(profile(folder) == parts, "drift")
    guard()
    output = wire([host, TOOLS[host], mode, observation])
    require(len(output) <= 2048, "output")
    sys.stdout.buffer.write(output)


def consume(pending, trial, raw):
    require(trial in pending, "absent or duplicate trial")
    host, mode, started = pending.pop(trial)
    require(0 <= time.monotonic() - started <= 30, "stale")
    expected = {"trial": trial, "observed": EXPECTED}
    if mode == "child":
        expected["files"] = FILES
    # Compare the entire wire image. No producer-controlled parsing or flags.
    require(type(raw) is bytes and raw == wire([host, TOOLS[host], mode, expected]), "evidence")
    return digest(raw)


def launch(host, mode, trial):
    import subprocess
    require(guard() == "windows" and (host, mode) in
            {("windows", "child"), ("windows", "fallback"), ("hexgenie", "child")}, "dispatch")
    require(re.fullmatch("[0-9a-f]{32}", trial), "trial")
    command = WSL if host == "hexgenie" else [PYTHON, "-IB", "-S", ENTRY, mode]
    pending = {trial: (host, mode, time.monotonic())}
    result = subprocess.run(command, input=trial.encode() + b"\n", capture_output=True,
                            env={"SystemRoot": r"C:\Windows"}, cwd=ROOT, timeout=25, check=False)
    guard()
    require(result.returncode == 0 and not result.stderr, "child failed " + host)
    identity = consume(pending, trial, result.stdout)
    print(host, *TOOLS[host], mode, "result", identity)


def compare(payload):
    for host in ("windows", "hexgenie"):
        trial = secrets.token_hex(16)
        with stage(trial, payload) as folder:
            launch(host, "child", trial)
            require(profile(folder) == verify_archive(payload), "postcheck")
    launch("windows", "fallback", secrets.token_hex(16))
    print("Confirmed 40 twice, rejected 39, wrong ID pair and write. Cleaned both profiles.")


def rejects(action, *args, error=ValueError):
    try:
        action(*args)
    except error:
        return
    raise RuntimeError("control accepted: " + action.__name__)


def contract(payload):
    require(bundle() == payload, "repeat build")
    parts = list(verify_archive(payload).items())
    for altered in (parts[::-1], parts + [parts[0]], parts[1:], parts + [("extra", b"")],
                    [("../driver", parts[0][1])] + parts[1:]):
        rejects(verify_archive, pack(altered))
    for kind in (tarfile.DIRTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE):
        fake = tarfile.TarInfo(DRIVER)
        fake.type, fake.linkname = kind, "sqlcheck.py"
        rejects(verify_archive, fake.tobuf() + payload[512:])
    rejects(verify_archive, payload[:-1] + b"X")
    rejects(verify_archive, payload + b"\0")
    print("Rejected archive replacement, traversal, order, kind, duplicate, missing and extra")

    trial = "a" * 32
    observation = {"trial": trial, "observed": EXPECTED, "files": FILES}
    original = ["windows", TOOLS["windows"], "child", observation]
    raw = wire(original)
    now = time.monotonic()
    live = ("windows", "child", now)
    pending = {trial: live}
    consume(pending, trial, raw)
    rejects(consume, pending, trial, raw)
    rejects(consume, {trial: ("windows", "child", now - 31)}, trial, raw)
    for altered in (
        b"", raw + raw, raw.replace(b"3.11.9", b"3.11.8"),
        raw.replace(b"win32", b"linux"), raw.replace(b"3.45.1", b"3.45.0"),
        raw.replace(b'"child"', b'"fallback"'), raw.replace(b"[[39]]", b"[[40]]"),
        raw.replace(b"[[40],[39]]", b"[[1],[2]]"), raw.replace(b"false", b"true"),
        raw.replace(trial.encode(), b"b" * 32),
        raw.replace(FILES[DRIVER].encode(), b"0" * 64),
        wire(original[:3] + [dict(observation, observed=EXPECTED[::-1])]),
        wire(original[:3] + [dict(observation, passed=True, boot=True, route="cpu")]),
    ):
        pending = {trial: live}
        rejects(consume, pending, trial, altered)
        require(not pending, "attempt reused")
    print("Rejected missing, stale, duplicate, substituted and self-declared trial evidence")
    launch("windows", "fallback", secrets.token_hex(16))


def security(payload):
    from unittest.mock import patch
    parts = verify_archive(payload)
    guest = load_fixed(parts[DRIVER], DRIVER)
    trial = secrets.token_hex(16)
    with stage(trial, payload) as folder:
        with patch("os.path.lexists", return_value=True):
            rejects(guard)
            rejects(public)
        rejects(profile, folder / "..")
        rejects(profile, SCRATCH / "TRIAL")
        rejects(launch, "other", "child", trial)
        rejects(launch, "hexgenie", "fallback", trial)
        rejects(launch, "windows", "child", "../")
        for name in FILES:
            path = folder / name
            path.write_bytes(b"damaged")
            rejects(profile, folder)
            if name != DRIVER:
                rejects(guest.inspect_profile, folder)
            if name in (DRIVER, "sqlcheck.py"):
                rejects(load_fixed, b"damaged", name)
            path.write_bytes(parts[name])
        for name in ("shop.sqlite-wal", "shop.sqlite-shm", "shop.sqlite-journal",
                     "__pycache__", ".extra", "sqlcheck.pyc"):
            extra = folder / name
            with extra.open("xb"):
                pass
            rejects(profile, folder)
            rejects(guest.inspect_profile, folder)
            extra.unlink()
        checker = folder / "sqlcheck.py"
        alias = folder / "alias.py"
        os.link(checker, alias)
        try:
            rejects(read, checker, FILES["sqlcheck.py"])
        finally:
            alias.unlink()
        rejects(read, folder, FILES["sqlcheck.py"])
        crlf = parts["sqlcheck.py"].replace(b"\n", b"\r\n")
        checker.write_bytes(crlf)
        require(read(checker, FILES["sqlcheck.py"], True) == parts["sqlcheck.py"], "CRLF")
        rejects(profile, folder)
        checker.write_bytes(crlf.replace(b"\r\n", b"\n", 1))
        rejects(read, checker, FILES["sqlcheck.py"], True)
        checker.write_bytes(parts["sqlcheck.py"])
        require(profile(folder) == parts, "restore")
    print("Rejected STOP, aliases, bad dispatch, sidecars, changed bytes and mixed EOL")

    def interrupt():
        with stage(trial, payload):
            raise TimeoutError()

    rejects(interrupt, error=TimeoutError)
    require(not os.path.lexists(folder), "failed cleanup")
    sys.addaudithook(guest.deny)
    for event in ("socket.connect", "subprocess.Popen", "os.system", "sqlite3.load_extension"):
        rejects(sys.audit, event, error=PermissionError)
    rejects(sys.audit, "open", None, "w", os.O_WRONLY, error=PermissionError)
    print("Verified cleanup on injected timeout and audit denials without dispatch")


def main():
    host = guard()
    require(len(sys.argv) == 2, "arguments")
    mode = sys.argv[1]
    if mode in ("child", "fallback"):
        return child(host, mode)
    require(host == "windows" and mode in ("test", "contract", "security"), "mode")
    references()
    payload = bundle()
    verify_archive(payload)
    print("ustar", len(payload), digest(payload), "cases", FILES["cases.json"])
    if mode == "test":
        compare(payload)
    elif mode == "contract":
        contract(payload)
    else:
        security(payload)
    guard()
    print(mode, "complete")


if __name__ == "__main__":
    main()
