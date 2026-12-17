"""Fixed, anonymous acquisition of the three locked CPython 3.13 Linux wheels.

Only stage() uses the network. Verification consumes the frozen manifests and
inert files. No third-party modules, package commands or wheel imports.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HIVE = Path("D:/hive-work" if os.name == "nt" else "/mnt/d/hive-work")
WORK = HIVE / "genesis-checks-1217/wheels13"
WSL_CACHE = Path("/home/hexgenie/s0-06/wheels")
PACKETS = ROOT / "ledger/overseer/packets"
A2 = PACKETS / "HX-MASTER/a2"
DUAL = PACKETS / "W14-DUAL/a1"
LOCK = "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1"
PINS = "99662a1760e057ca8d574213dcc67e9155423685c5e0babfa01454dc6d9a65b6"
PROJECTION = "967fdac2658aae92823eeab21444e2f5b6688d8ccf46fd145b2ea5b040792f71"
MARKERS = "3013e9158a8ecc054b0886a9d6c0b389f55dcbf4dbcb323010b5b9ff169c2b5b"
TAGS = "46de08611d933fd09e26f28fd3988cea7dcfba37da747ab3cc27b5869a21eb76"
DEBIAN = "08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59"
VERSIONS = {"greenlet": "3.5.6", "psycopg-binary": "3.3.10", "pyyaml": "6.0.4"}
LICENSES = {"greenlet": "MIT AND PSF-2.0", "psycopg-binary": "LGPL-3.0-only", "pyyaml": "MIT"}
MAX_WHEEL = 8 << 20
MAX_JSON = 2 << 20
ARTIFACTS = {
    "greenlet": (623779, "f98e8215e172f567ce80eeaed9107fb4d32b6c44f26983d9b8334658136a205a",
                 "85cbab0c123c514ed4e94c0dc9ee2e86362633e6b998cfc05de7fc9ac2eb9690"),
    "psycopg-binary": (3921090, "af0800674809826be11e4889307d910e8a668debbcf0fbbb5e27d815e2ad1595",
                        "7e4956885ae7a1596d3de285da9857058a5213d53b4bc2a68f7f162d48c07de6"),
    "pyyaml": (838459, "50588147ab2c6a59b5f990a4905db80899a6c2bd197e046a6201f1e67587e794",
               "70f2f280d52f22f6d9853517d02495c02fbf4c80214fae8ca498efa8605013da"),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def guard():
    require(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize, "use python -IB -S")
    for base in (ROOT, ROOT / "ledger/overseer", HERE, DUAL, A2, WORK.parent, WORK):
        require(base.resolve() == base and not os.path.lexists(base / "STOP"), "STOP or path redirection")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(path, maximum, expected=None):
    require(path.is_file() and not path.is_symlink() and path.resolve(strict=True) == path
            and 0 < path.stat().st_size <= maximum, "input path or bounds " + path.name)
    with path.open("rb") as f:
        data = f.read(maximum + 1)
    require(0 < len(data) <= maximum and (expected is None or digest(data) == expected), "input hash " + path.name)
    return data


def unique(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, "duplicate JSON key")
        out[k] = v
    return out


def parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def versions(raw):
    require(digest(raw) == LOCK, "requirements.lock pin")
    records = {}
    active = None
    for line in raw.decode("utf-8").splitlines():
        found = re.match(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", line)
        if found:
            active = normalize(found[1]), found[2]
            require(active not in records, "duplicate locked version")
            records[active] = set()
        elif "--hash=sha256:" in line:
            h = line.split("sha256:")[1].split()[0].rstrip("\\")
            require(active and re.fullmatch("[a-f0-9]{64}", h), "lock digest format")
            records[active].add(h)
    return records


def context():
    guard()
    lock = versions(read(ROOT / "requirements.lock", 1 << 20, LOCK))
    raw = read(ROOT / "pins.yaml", 1 << 20).replace(b"\r\n", b"\n")
    require(digest(raw) == PINS, "pins.yaml")
    pins = parse(raw)
    require(pins["python_lock"]["sha256"] == LOCK and pins["python_lock"]["path"] == "requirements.lock",
            "python lock link")
    tools = {normalize(k): v for k, v in pins["tools"].items()}
    plan = parse(read(A2 / "abi-projection.json", 32768, PROJECTION))
    tags = parse(read(A2 / "wheel-tags.json", 32768, TAGS))
    markers = parse(read(A2 / "wheel-markers.json", 32768, MARKERS))
    packages = parse(read(DUAL / "meta1/locks2.json", 1 << 20, DEBIAN))["packages"]
    require(plan["source"]["sha256"] == MARKERS and markers["sources"] == TAGS
            and plan["need_compatible_artifacts"] == VERSIONS and plan["root"] == "dbos==3.7.0"
            and plan["platform"] == "Linux x86_64 CPython 3.13.5" and len(plan["edges"]) == 13
            and plan["projects"] == 11 and len(plan["universal_candidates"]) == 8, "projection")
    for name, expected in tags["sources"].items():
        read(ROOT / name, 1 << 20, expected)
    for name, version in (("python3", "3.13.5-1"), ("python3.13", "3.13.5-2+deb13u5"),
                          ("libc6", "2.41-12+deb13u6")):
        require(packages[name]["Architecture"] == "amd64" and packages[name]["Version"] == version, "target")
    files = {}
    for filename, item in tags["files"].items():
        name, version = filename.split("-")[:2]
        name = normalize(name)
        require(item["sha256"] in lock[name, version] and tools[name]["version"] == version,
                "missing original lock member")
        if name in VERSIONS:
            require(version == VERSIONS[name] and name not in files and "-cp312-cp312-" in filename
                    and tools[name]["license"] == LICENSES[name], "incompatible projection")
            files[name] = filename.replace("-cp312-cp312-", "-cp313-cp313-")
        elif filename in plan["universal_candidates"]:
            require(item["target"] == "universal tag only" and filename.endswith("-none-any.whl"),
                    "universal selection")
            files[name] = filename
    require(set(files) == set(plan["extras"]) and len(files) == 11, "project set")
    return dict(files=files, lock=lock, tools=tools, plan=plan, markers=markers["files"], tags=tags["files"])


def release_path(name):
    return f"/pypi/{name}/{VERSIONS[name]}/json"


def metadata_file(name):
    return WORK / f"{name}-{VERSIONS[name]}.json"


def candidate(name, metadata, ctx):
    version, filename = VERSIONS[name], ctx["files"][name]
    info = metadata["info"]
    require(normalize(info["name"]) == name and info["version"] == version and info["yanked"] is False,
            "wrong or yanked release")
    matches = [entry for entry in metadata["urls"] if entry["filename"] == filename]
    require(len(matches) == 1, "exactly one expected wheel " + filename)
    item = matches[0]
    require(item["packagetype"] == "bdist_wheel" and item["python_version"] == "cp313"
            and item["yanked"] is False and item["requires_python"] == info["requires_python"] == ">=3.10"
            and type(item["size"]) is int and 0 < item["size"] <= MAX_WHEEL, "wheel attributes")
    sha = item["digests"]["sha256"]
    require(sha in ctx["lock"][name, version], "wheel absent from locked release")
    content = item["digests"]["blake2b_256"]
    require((item["size"], sha, content) == ARTIFACTS[name], "supplement artifact pin")
    path = f"/packages/{content[:2]}/{content[2:4]}/{content[4:]}/{filename}"
    require(item["url"] == "https://files.pythonhosted.org" + path, "artifact URL")
    pin = ctx["tools"][name]
    if name == "pyyaml":
        require(dict(filename=filename, url=item["url"], sha256=sha) in pin["artifacts"], "PyYAML pin")
    else:
        require(pin["sha256_manifest"] == "requirements.lock" and pin["sha256_manifest_digest"] == LOCK,
                "transitive pin")
    return dict(name=name, version=version, filename=filename, url=item["url"], sha256=sha,
                blake2b_256=content, size=item["size"], python=item["requires_python"])


def verify_blob(item, data):
    require(len(data) == item["size"] and digest(data) == item["sha256"]
            and hashlib.blake2b(data, digest_size=32).hexdigest() == item["blake2b_256"], "wheel bytes")


def fetch(host, path, limit, exact=None):
    guard()
    allowed_api = host == "pypi.org" and path in {release_path(n) for n in VERSIONS}
    allowed_file = host == "files.pythonhosted.org" and re.fullmatch(
        r"/packages/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}/[a-z0-9_.+-]+-cp313-cp313-manylinux[a-z0-9_.]+\.whl",
        path)
    require(allowed_api and limit == MAX_JSON and exact is None or
            allowed_file and limit == MAX_WHEEL and type(exact) is int and 0 < exact <= limit, "fetch scope")
    if allowed_file:
        files = context()["files"]
        approved = {f"/packages/{h[:2]}/{h[2:4]}/{h[4:]}/{files[n]}": size
                    for n, (size, _, h) in ARTIFACTS.items()}
        require(approved.get(path) == exact, "unapproved artifact")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_default_certs()
    connection = http.client.HTTPSConnection(host, timeout=20, context=tls)
    try:
        connection.request("GET", path, headers={"User-Agent": "hexgenie-static-wheel-check/1",
                                               "Accept-Encoding": "identity", "Connection": "close"})
        response = connection.getresponse()
        require(response.status == 200 and response.getheader("Content-Encoding", "identity") == "identity"
                and not response.getheader("Transfer-Encoding"), "HTTP status or encoding")
        size = int(response.getheader("Content-Length", "-1"))
        require(0 < size <= limit and (exact is None or size == exact), "HTTP length")
        buf, deadline = bytearray(), time.monotonic() + 75
        while len(buf) < size:
            guard()
            require(time.monotonic() < deadline, "download limit")
            block = response.read(min(65536, size - len(buf)))
            require(block, "truncated download")
            buf.extend(block)
        return bytes(buf)
    finally:
        connection.close()


def save(path, data):
    guard()
    require(path.parent == WORK and WORK.is_dir() and not os.path.lexists(path), "create-only stage")
    with path.open("xb") as f:
        require(f.write(data) == len(data), "short write")
    read(path, len(data), digest(data))


def stage():
    ctx = context()
    require(os.name == "nt" and ROOT == HIVE / "genesis-1217" and WORK.parent.is_dir(), "staging location")
    WORK.mkdir(exist_ok=True)
    for name in VERSIONS:
        path = metadata_file(name)
        raw = read(path, MAX_JSON) if path.exists() else fetch("pypi.org", release_path(name), MAX_JSON)
        item = candidate(name, parse(raw), ctx)
        if not path.exists():
            save(path, raw)
        wheel = WORK / item["filename"]
        data = read(wheel, MAX_WHEEL) if wheel.exists() else fetch(
            "files.pythonhosted.org", item["url"].removeprefix("https://files.pythonhosted.org"),
            MAX_WHEEL, item["size"])
        verify_blob(item, data)
        if not wheel.exists():
            save(wheel, data)
        verify_blob(item, read(wheel, MAX_WHEEL))
        print(item["filename"], item["size"], item["sha256"])


if __name__ == "__main__":
    require(sys.argv[1:] == ["--stage-locked-three"], "explicit fixed staging command required")
    stage()
