"""Static material for the Debian HIVE and DBOS import profiles.

No import, extraction or execution of payload or distribution code.
Only the explicit fetch operation uses HTTPS, for one exact locked object.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import ssl
import sys
import time
import tomllib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HIVE = Path("D:/hive-work" if os.name == "nt" else "/mnt/d/hive-work")
CMP = Path("C:/hive-work/cmp" if os.name == "nt" else "/mnt/c/hive-work/cmp")
WORK = HIVE / "genesis-checks-1217/runtime13"
CHECKS = HERE.parent / "wheels13"
CACHED = HIVE.parent / "Plans/hexGenieOS/evidence/s0-02/upstream/pyyaml-pypi.json"
INDEX_HASH = "f5bce2e76717d2d7220960ac0e9455c69ae97df369205854352df4ce4693dd58"
PAYLOAD = "409aaf96383232fa67215e4328c38790ad0585ee3278850230254ff1f2f06d10"
PYPROJECT = "82255c5451419b8c60d6ecad6e0165d22989e3908e07ffbc542a062529da1f41"
PAYLOAD_PATH = "os-image/hive/payload.json"
APP = "usr/lib/hexgenie/"
RUNTIME = "usr/lib/hexgenie-runtime13/"
WHEEL = "pyyaml-6.0.3-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"
WHEEL_SHA = "0f29edc409a6392443abf94b9cf89ce99889a1dd5376d94316ae5145dfedd5d6"
METADATA_SHA = "03c3b415ed38d09faedc49360e930769b40c58f68585e6de00e2e4916a858d34"
CONTENT = "7427e5b8f34d02d9995b80abcef563ea1f8b56d20134d8f4e5e81733b1feceb2"
BYTES = 801626
HOST = "files.pythonhosted.org"
PATH = "/packages/74/27/e5b8f34d02d9995b80abcef563ea1f8b56d20134d8f4e5e81733b1feceb2/" + WHEEL
URL = "https://" + HOST + PATH
SOURCE_PINS = {
    "sources.py": "24056a2e0e491da50f281c4e205c9e9301724c9156bccef30f5bc935eefa8693",
    "verify.py": "07104c6994e89ddecd3e04b0c035cbf92af55cbfb037de8ea3d6feba84088194",
    "elf.py": "2ae670bb17d855bed7e6d1bcb0263384d9fdbb60f745c58b2fe97fe5d5f4c267",
    "dbos-cp313.lock": "d329e88ee01985b1b8a7aa26b81e3d7afda341cccfe325755d50e36c46439872",
    "supplement.lock.json": "9259536f14db6925c685241cd2cc709b9ea1c9c1d80504b98947529703399bc8",
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"


def guard():
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and not sys.flags.optimize
         and ROOT == HIVE / "genesis-1217" and Path.cwd() == ROOT, "use the exact checkout with -IB -S")
    for base in (HERE, ROOT, ROOT / "ledger/overseer", CHECKS, WORK, WORK.parent, CMP,
                 WORK.parent / "wheels13", ROOT / "ledger/overseer/packets/W14-DUAL/a1"):
        need(base.resolve() == base and not os.path.lexists(base / "STOP"), "STOP or path redirection")


def read(file, maximum, expected=None, lf=False):
    need(file.resolve(strict=True) == file and file.is_file() and file.stat().st_nlink == 1
         and 0 < file.stat().st_size <= maximum, "linked or oversized source " + file.name)
    with file.open("rb") as f:
        data = f.read(maximum + 1)
    need(0 < len(data) <= maximum, "read bounds")
    if lf:
        data = data.replace(b"\r\n", b"\n")
    need(expected is None or sha(data) == expected, "input digest " + file.name)
    return data


def reference():
    guard()
    manifest = json.loads(read(ROOT / PAYLOAD_PATH, 32768, PAYLOAD, lf=True))
    need(manifest["cmp"]["pyproject.toml"] == PYPROJECT, "CMP manifest")
    pyproject = tomllib.loads(read(CMP / "pyproject.toml", 4096, PYPROJECT).decode())
    need(pyproject["project"]["dependencies"] == ["PyYAML==6.0.3"], "HIVE dependency")
    index = json.loads(read(CACHED, 1 << 20, INDEX_HASH))
    selected = [r for r in index["releases"]["6.0.3"] if r["filename"] == WHEEL]
    need(len(selected) == 1 and index["info"]["name"].lower() == "pyyaml", "PyYAML reference")
    item = selected[0]
    need(item["packagetype"] == "bdist_wheel" and item["python_version"] == "cp313"
         and item["requires_python"] == ">=3.8" and item["yanked"] is False
         and item["size"] == BYTES and item["url"] == URL and item["digests"]["sha256"] == WHEEL_SHA
         and item["digests"]["blake2b_256"] == CONTENT and item["core-metadata"]["sha256"] == METADATA_SHA,
         "PyYAML pin")
    return manifest


def verify_bytes(data):
    need(len(data) == BYTES and sha(data) == WHEEL_SHA
         and hashlib.blake2b(data, digest_size=32).hexdigest() == CONTENT, "PyYAML archive digest")


def retrieve():
    reference()
    need(os.name == "nt", "fetch only from Windows")
    WORK.mkdir(exist_ok=True)
    dest = WORK / WHEEL
    if os.path.lexists(dest):
        verify_bytes(read(dest, BYTES, WHEEL_SHA))
        return
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_default_certs()
    connection = http.client.HTTPSConnection(HOST, timeout=15, context=tls)
    try:
        connection.request("GET", PATH, headers={"Accept-Encoding": "identity", "Connection": "close",
                                                "User-Agent": "hexgenie-static-wheel-check/1"})
        response = connection.getresponse()
        need(response.status == 200 and response.getheader("Content-Length") == str(BYTES)
             and response.getheader("Content-Encoding", "identity") == "identity"
             and not response.getheader("Transfer-Encoding"), "HTTP response")
        data = bytearray()
        deadline = time.monotonic() + 60
        while len(data) < BYTES:
            guard()
            block = response.read(min(65536, BYTES - len(data)))
            need(block and time.monotonic() < deadline, "short or slow response")
            data.extend(block)
    finally:
        connection.close()
    verify_bytes(data)
    guard()
    with dest.open("xb") as out:
        need(out.write(data) == BYTES, "short write")
    verify_bytes(read(dest, BYTES, WHEEL_SHA))


def payload():
    manifest = reference()
    read(ROOT / "os-image/hive/stage.py", 8192,
         "cebb91d59004dd96b0a4899e1d3b52c5fcc6fc5cebb2fbac300e46c7084759da", lf=True)
    files = {APP + PAYLOAD_PATH: read(ROOT / PAYLOAD_PATH, 32768, PAYLOAD, lf=True)}
    mapping = {".service": "usr/lib/systemd/user/", ".desktop": "usr/share/applications/"}
    for group, base in (("cmp", CMP), ("project", ROOT)):
        guard()
        for rel, pin in manifest[group].items():
            dest = mapping[Path(rel).suffix] + Path(rel).name if Path(rel).suffix in mapping else APP + rel
            need(dest not in files and not Path(rel).is_absolute() and ".." not in Path(rel).parts,
                 "payload collision")
            files[dest] = read(base / rel, 1 << 20, pin, lf=group == "project")
    need(len(files) == 89 and sum(map(len, files.values())) <= 16 << 20, "payload limits")
    return files


def checkers():
    """Reuse only our pinned static inspectors. No application imports."""
    guard()
    for name, pin in SOURCE_PINS.items():
        read(CHECKS / name, 65536, pin, lf=name.endswith(".py"))
    sys.path.insert(0, str(CHECKS))
    import verify
    import sources
    import elf
    for module in (verify, sources, elf):
        need(Path(module.__file__) == CHECKS / (module.__name__ + ".py"), "unexpected checker")
    return verify, sources, elf


if __name__ == "__main__":
    need(sys.argv[1:] == ["--fetch-pyyaml-603"], "explicit fixed acquisition only")
    retrieve()
    print(WHEEL, BYTES, WHEEL_SHA)
