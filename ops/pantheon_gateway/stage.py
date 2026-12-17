"""Stage the admitted W14 gateway as inert OCI bytes. Offline verification by default.

No image runtime, extraction, process launch, credentials or mutable references.
Only the fixed anonymous GHCR pull scope is used during explicit acquisition.
"""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import urllib.error

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os-image/scripts"))
from a2_builder_inputs import response, require

OUT = ROOT / "artifacts/pantheon-gateway"
LAYOUT = OUT / "oci"
BLOBS = LAYOUT / "blobs/sha256"
PACKET = Path("ledger/overseer/packets/W14-DUAL/a1/oci1")
SAVED = Path("D:/hive-work/hx-resume-20261213/integration") / PACKET
ALTERNATE = ROOT.parent / "14/artifacts/bootc-inputs"
INDEX = "64fa7b0363586fbf7bb4498d602cc41fe1b9419d2dda0851a3ff269ff11a3dbb"
CHILD = "4b66cbe1d985c24698dce63ddb1bd713b474918b6803a4e4ecf25a9ae91c1c99"
CONFIG = "76c3e45c6bb23e570e8f5125f1d062fd417e7495bdb9f413e66fe811d2ab6330"
REPOSITORY = "ghcr.io/berriai/litellm"
LAYER_BYTES = 838073312


def guard(deadline):
    require(time.monotonic() < deadline, "deadline expired")
    for base in (ROOT, ROOT.parent / "14", ROOT.parent / "integration", SAVED):
        for name in ("STOP", "ledger/overseer/STOP", "guests/STOP", "ledger/overseer/packets/W14-GUEST/a1/STOP"):
            require(not os.path.lexists(base / name), "STOP")
    require(shutil.disk_usage("C:/").free >= 50_000_000_000 and
            shutil.disk_usage("D:/").free >= 157_000_000_000 + LAYER_BYTES, "disk floor")


def regular(path, size, digest):
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1,
            "unexpected file binding")
    require(path.stat().st_size == size, "size mismatch")
    with path.open("rb") as stream:
        import hashlib
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, "digest mismatch")


def checked(path, digest, size):
    regular(path, size, digest)
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, "metadata changed")
    return data


def stage_stream(target, stream, size, digest, deadline):
    require(target.parent.resolve(strict=True) == target.parent, "unexpected directory")
    total = 0
    hash_state = sha256()
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".part") as output:
            temp = Path(output.name)
            while True:
                guard(deadline)
                data = stream.read(min((4 << 20), size + 1 - total))
                if not data:
                    break
                total += len(data)
                require(total <= size, "blob too large")
                output.write(data)
                hash_state.update(data)
            require(total == size and hash_state.hexdigest() == digest, "blob identity mismatch")
            output.flush()
            os.fsync(output.fileno())
        guard(deadline)
        require(not os.path.lexists(target), "refusing overwrite")
        temp.rename(target)
        regular(target, size, digest)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def fixed(target, data, acquire, deadline):
    expected = sha256(data).hexdigest()
    if acquire and not os.path.lexists(target):
        stage_stream(target, BytesIO(data), len(data), expected, deadline)
    regular(target, len(data), expected)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def public_bearer():
    with response("https://ghcr.io/token?service=ghcr.io&scope=repository:berriai/litellm:pull") as source:
        require(source.status == 200, "anonymous token unavailable")
        data = source.read(16385)
        require(0 < len(data) <= 16384, "anonymous response limit")
        token = json.loads(data)["token"]
        require(type(token) is str and re.fullmatch(r"[A-Za-z0-9._~+/=-]{8,16384}", token), "bad token")
        return token


def verify(acquire=False):
    deadline = time.monotonic() + 480
    guard(deadline)
    gateway = json.loads((ROOT / "pins.yaml").read_bytes())["gateway"]
    require(gateway["status"] == "ADMITTED" and gateway["version"] == "1.113.3"
            and gateway["image"] == REPOSITORY + "@sha256:" + INDEX
            and gateway["signature"]["status"] == "VERIFIED", "gateway binding")
    if acquire:
        for folder in (ROOT / "artifacts", OUT, LAYOUT, LAYOUT / "blobs", BLOBS):
            folder.mkdir(exist_ok=True)
            require(folder.resolve() == folder and folder.is_dir(), "unexpected directory")
    index = checked(SAVED / "gateway-manifest.json" if acquire else OUT / "upstream-index.json", INDEX, 1611)
    child, = [r for r in json.loads(index)["manifests"]
              if r["platform"]["os"] == "linux" and r["platform"]["architecture"] == "amd64"]
    require(child["digest"] == "sha256:" + CHILD and child["size"] == 6007, "child binding")
    manifest = checked(SAVED / "gateway-amd64.json" if acquire else BLOBS / CHILD, CHILD, child["size"])
    data = json.loads(manifest)
    require(data["config"]["digest"] == "sha256:" + CONFIG and data["config"]["size"] == 11298, "config binding")
    config = checked(SAVED / "gateway-config.json" if acquire else BLOBS / CONFIG, CONFIG, data["config"]["size"])
    meta = json.loads(config)
    layers = data["layers"]
    require(meta["os"] == "linux" and meta["architecture"] == "amd64" and
            len(meta["rootfs"]["diff_ids"]) == len(layers) == len({x["digest"] for x in layers}) == 30
            and sum(x["size"] for x in layers) == LAYER_BYTES, "layer inventory")
    fixed(OUT / "upstream-index.json", index, acquire, deadline)
    fixed(BLOBS / CHILD, manifest, acquire, deadline)
    fixed(BLOBS / CONFIG, config, acquire, deadline)
    token = None
    for i, row in enumerate(layers):
        guard(deadline)
        require(re.fullmatch("sha256:[0-9a-f]{64}", row["digest"]) and
                row["mediaType"] == "application/vnd.oci.image.layer.v1.tar+gzip" and
                0 < row["size"] <= LAYER_BYTES, "invalid layer")
        key, size = row["digest"][7:], row["size"]
        target = BLOBS / key
        if acquire and not os.path.lexists(target):
            if os.path.lexists(ALTERNATE / key):
                regular(ALTERNATE / key, size, key)
                source = (ALTERNATE / key).open("rb")
            else:
                token = token or public_bearer()
                url = "https://ghcr.io/v2/berriai/litellm/blobs/sha256:" + key
                source = response(url, {"Authorization": "Bearer " + token}, blob=True)
                require(source.status == 200, "non-200 blob")
            with closing(source):
                stage_stream(target, source, size, key, deadline)
        regular(target, size, key)
        if acquire:
            print("verified", i + 1, size, file=sys.stderr, flush=True)
    require({p.name for p in BLOBS.iterdir()} == {CHILD, CONFIG, *(r["digest"][7:] for r in layers)},
            "unexpected blob")
    fixed(LAYOUT / "oci-layout", encode({"imageLayoutVersion": "1.0.0"}), acquire, deadline)
    fixed(LAYOUT / "index.json", encode(dict(schemaVersion=2, mediaType="application/vnd.oci.image.index.v1+json",
                                             manifests=[child])), acquire, deadline)
    return dict(scope="inert compressed OCI graph", repository=REPOSITORY, upstream_index_sha256=INDEX,
                amd64_manifest_sha256=CHILD, config_sha256=CONFIG, layers=30, layer_bytes=LAYER_BYTES,
                layout_bytes=sum(p.stat().st_size for p in LAYOUT.rglob("*") if p.is_file()),
                extracted=False, started=False, signature_reverified=False, gateway_call=False)


if __name__ == "__main__":
    try:
        require(sys.argv[1:] in ([], ["--acquire"]), "argument")
        print(json.dumps(verify(bool(sys.argv[1:])), indent=2))
    except urllib.error.HTTPError as e:
        raise SystemExit("HTTP " + str(e.code)) from None
    except Exception as e:
        raise SystemExit(type(e).__name__ + (" " + str(e) if type(e) is ValueError else "")) from None
