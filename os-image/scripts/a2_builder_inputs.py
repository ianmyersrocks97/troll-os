"""Audit immutable OCI signature subjects and a historical RPM exclusion proposal.

Read-only. No installation, trust policy change, image execution or boot.
The publisher key pin still needs independent review. A verified signature and
Rekor signed entry timestamp do not prove inclusion, layer safety or admission.
"""
import argparse
import gzip
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import shutil
import tempfile
import time
import base64
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

PACKETS = Path.cwd() / "ledger/overseer/packets"
TRUST = {
    "publisher": ("https://raw.githubusercontent.com/ublue-os/main/main/cosign.pub",
                  "af78ecfda6eb21c35195af3739341715e9cfc3f2f5911dd9c10b0670547bf6e8"),
    "rekor": ("https://rekor.sigstore.dev/api/v1/log/publicKey",
              "dce5ef715502ec9f3cdfd11f8cc384b31a6141023d3e7595e9908a81cb6241bd"),
}
LOG_ID = "c0d23d6ad406973f9559f3ba2d1ca01f84147d8ffc5b8445c224f98b9591801d"
ACCEPT = "application/vnd.oci.image.manifest.v1+json, application/vnd.oci.image.index.v1+json"


def require(cond, reason):
    if not cond:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bound(data, pin):
    require(digest(data) == pin, "unexpected digest")
    return data


def excluding(rows, blocked):
    """Static reverse closure over reported RPM requirements and file paths."""
    provides = defaultdict(set)
    for row in rows:
        meta = row["metadata"]
        for item in meta["provides"] + [x["path"] for x in meta.get("files", [])]:
            provides[item].add(row["name"])
    removed = set(blocked)
    require(removed <= {x["name"] for x in rows}, "absent seed")
    rounds = []
    while True:
        affected = {}
        for row in rows:
            if row["name"] not in removed:
                lost = sorted(s for s in row["metadata"].get("requires", [])
                              if provides.get(s) and provides[s] <= removed)
                if lost:
                    affected[row["name"]] = lost
        if not affected:
            return dict(seed=sorted(blocked), rounds=rounds, proposed_exclusions=sorted(removed),
                        verified_transaction=False)
        rounds.append(affected)
        removed.update(affected)


def history():
    evidence = json.loads(bound((PACKETS / "S0-09/a1/s9-gates.json").read_bytes(),
                                "6fdd7a049c639476700d23aab83dea41223d37748baff96178e2cd8e71c275fe"))
    path = Path("D:/Plans/hexGenieOS/evidence/s0-09-cycle2-parent-closeout-20261213/sbom-os-v1.json")
    sbom = json.loads(bound(path.read_bytes(), evidence["files"][0]["sha256"]))
    rows = [r for r in sbom["artifacts"] if r["type"] == "rpm" and r["metadataType"] == "rpm-db-entry"]
    return excluding(rows, evidence["gates"]["os"]["agpl_packages"])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def response(url, headers=None, blob=False):
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        result = client.open(urllib.request.Request(url, headers=headers or {}), timeout=12)
    except urllib.error.HTTPError as err:
        if not blob or err.code != 307:
            raise
        location = err.headers["Location"]
        parts = urllib.parse.urlsplit(location)
        require(parts.scheme == "https" and parts.netloc == "pkg-containers.githubusercontent.com",
                "unapproved blob host")
        # Never forward GHCR's anonymous pull bearer to its blob host.
        result = client.open(location, timeout=90)
    return result


def get(url, headers=None, blob=False):
    with response(url, headers, blob) as result:
        body = result.read(4_000_001)
        require(len(body) <= 4_000_000 and result.status == 200, "response")
        return body


def unpack(value):
    return base64.b64decode(value, validate=True)


def subject(raw, image, ref):
    claims = json.loads(raw)["critical"]
    identity = claims["identity"]["docker-reference"]
    require(claims["type"] == "cosign container image signature" and
            (identity == image or identity.startswith(image + ":")) and
            claims["image"]["docker-manifest-digest"] == ref, "wrong signature subject")
    return identity


def der(key):
    return key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def verify(raw, annotations, keys):
    sig = unpack(annotations["dev.cosignproject.cosign/signature"])
    keys["publisher"].verify(sig, raw, ec.ECDSA(hashes.SHA256()))
    entry = json.loads(annotations["dev.sigstore.cosign/bundle"])
    payload = entry["Payload"]
    require(payload["logID"] == digest(der(keys["rekor"])) == LOG_ID, "log identity")
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    keys["rekor"].verify(unpack(entry["SignedEntryTimestamp"]), encoded, ec.ECDSA(hashes.SHA256()))
    record = json.loads(unpack(payload["body"]))
    spec = record["spec"]
    require(record["kind"] == "hashedrekord" and
            spec["data"]["hash"] == {"algorithm": "sha256", "value": digest(raw)}
            and unpack(spec["signature"]["content"]) == sig
            and der(serialization.load_pem_public_key(unpack(spec["signature"]["publicKey"]["content"])))
            == der(keys["publisher"]), "unbound signing timestamp")
    return payload["logIndex"]


CACHE = Path.cwd() / "artifacts/bootc-inputs"
CHUNK = 1024 * 1024


def guard(deadline):
    require(time.monotonic() < deadline, "acquisition deadline")
    require(not any((tree / flag).exists() for tree in (Path.cwd(), Path.cwd().parent / "integration")
                    for flag in ("STOP", "ledger/overseer/STOP")), "stop")
    require(shutil.disk_usage(CACHE).free > 155_000_000_000, "space")


def source(layer, prefix, headers, deadline):
    name = layer["digest"]
    require(re.fullmatch("sha256:[0-9a-f]{64}", name) and 0 < layer["size"] <= 900_000_000, "layer")
    dst = CACHE / name[7:]
    require(dst.resolve() == dst, "indirect layer")
    guard(deadline)
    if not dst.exists():
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as out:
            scratch = Path(out.name)
            try:
                h = hashlib.sha256()
                n = 0
                with response(prefix + "/blobs/" + name, headers, True) as stream:
                    while True:
                        guard(deadline)
                        chunk = stream.read(min(CHUNK, layer["size"] - n + 1))
                        if not chunk:
                            break
                        n += len(chunk)
                        require(n <= layer["size"], "layer overflow")
                        out.write(chunk)
                        h.update(chunk)
                require(n == layer["size"] and h.hexdigest() == dst.name, "layer mismatch")
                out.close()
                scratch.rename(dst)
            finally:
                out.close()
                scratch.unlink(missing_ok=True)
    require(dst.stat().st_size == layer["size"], "layer length")
    with dst.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == dst.name, "layer readback")
    return layer["size"]


def keep(raw):
    dest = CACHE / digest(raw)
    require(dest.resolve() == dest, "indirect metadata")
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(raw)
    require(dest.read_bytes() == raw, "metadata readback")


def collect(item, prefix, ref, headers, top, deadline):
    guard(deadline)
    keep(top)
    if "amd64" in item:
        child = [m for m in json.loads(top)["manifests"] if m["platform"].get("os") == "linux"
                 and m["platform"].get("architecture") == "amd64"]
        require(len(child) == 1 and child[0]["digest"] == "sha256:" + item["amd64"], "architecture")
        top = bound(get(prefix + "/manifests/" + child[0]["digest"], headers), item["amd64"])
        require(len(top) == child[0]["size"], "child size")
        keep(top)
    manifest = json.loads(top)
    cfg = manifest["config"]
    require(cfg["digest"] == "sha256:" + item["config"], "config")
    raw = bound(get(prefix + "/blobs/" + cfg["digest"], headers, True), item["config"])
    config = json.loads(raw)
    require(len(raw) == cfg["size"] and config["architecture"] == "amd64" and config["os"] == "linux"
            and config["rootfs"]["diff_ids"] == item["uncompressed_layer_ids"], "config claims")
    keep(raw)
    layers = manifest["layers"]
    require(len(layers) == item["layers"] and sum(x["size"] for x in layers) == item["compressed_bytes"]
            and all(x["mediaType"] == "application/vnd.oci.image.layer.v1.tar+gzip" for x in layers), "layers")
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(source, x, prefix, headers, deadline) for x in layers]
        try:
            sizes = [f.result() for f in as_completed(pending)]
        except BaseException:
            for f in pending:
                f.cancel()
            raise
    return dict(compressed_bytes=sum(sizes), verified=len(sizes), extracted=False)


SIGPINS = {"base": "5c15a8e5eefa7876b954aa56cda114d029226786496321a3225f4170c2a16d84",
           "akmods": "0a54da1313348711e1ee6f8b8f9c4432698cf0a6bea7f7dfc4b4b79564156a7c"}

def cached(pin):
    require(re.fullmatch("[a-f0-9]{64}", pin), "invalid cache key")
    path = CACHE / pin
    require(path.resolve() == path and path.stat().st_size <= 4_000_000, "metadata path")
    return bound(path.read_bytes(), pin)


def expanded(layer, diff_id, remaining, deadline):
    name = layer["digest"]
    require(re.fullmatch("sha256:[a-f0-9]{64}", name), "invalid layer ID")
    src = CACHE / name[7:]
    require(src.resolve() == src and src.stat().st_size == layer["size"], "layer path")
    h = hashlib.sha256()
    n = 0
    with src.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == src.name, "compressed digest")
        f.seek(0)
        with gzip.GzipFile(fileobj=f, mode="rb") as stream:
            while True:
                if n % (16 * CHUNK) == 0:
                    guard(deadline)
                data = stream.read(min(CHUNK, remaining - n + 1))
                if not data:
                    break
                n += len(data)
                require(n <= remaining, "expansion limit")
                h.update(data)
    require("sha256:" + h.hexdigest() == diff_id, "uncompressed digest")
    return n


def offline(images):
    require(CACHE.resolve() == CACHE, "cache path")
    keys = {k: serialization.load_pem_public_key(cached(pin)) for k, (_, pin) in TRUST.items()}
    result = {}
    for name, sigpin in SIGPINS.items():
        deadline = time.monotonic() + 480
        item = images[name]
        image, ref = item["ref"].split("@")
        signatures = []
        for layer in json.loads(cached(sigpin))["layers"]:
            raw = cached(layer["digest"].removeprefix("sha256:"))
            require(len(raw) == layer["size"], "payload size")
            signatures.append(dict(identity=subject(raw, image, ref),
                                   signed_log_index=verify(raw, layer["annotations"], keys)))
        require(signatures, "no signatures")
        manifest = json.loads(cached(ref.removeprefix("sha256:")))
        if "amd64" in item:
            children = [d for d in manifest["manifests"] if d["digest"] == "sha256:" + item["amd64"]]
            require(len(children) == 1, "missing signed child")
            manifest = json.loads(cached(item["amd64"]))
        require(manifest["config"]["digest"] == "sha256:" + item["config"], "wrong configuration")
        config = json.loads(cached(item["config"]))
        ids = config["rootfs"]["diff_ids"]
        require(config["os"] == "linux" and config["architecture"] == "amd64"
                and ids == item["uncompressed_layer_ids"] and len(ids) == item["layers"], "closure")
        total = 0
        for layer, diff_id in zip(manifest["layers"], ids, strict=True):
            require(layer["mediaType"] == "application/vnd.oci.image.layer.v1.tar+gzip", "encoding")
            total += expanded(layer, diff_id, 30_000_000_000 - total, deadline)
        result[name] = dict(ref=item["ref"], signatures=signatures, layers=len(ids),
                            tar_bytes=total, compressed_bytes=sum(d["size"] for d in manifest["layers"]),
                            extracted=False, executed=False)
    return result


def fetch_signatures(item, keys, download, sigpin):
    deadline = time.monotonic() + 480
    image, ref = item["ref"].split("@")
    repo = image.split("/", 1)[1]
    require(image in ("ghcr.io/ublue-os/base-main", "ghcr.io/ublue-os/akmods-nvidia-open"), "repo")
    token = json.loads(get("https://ghcr.io/token?service=ghcr.io&scope=repository:" + repo + ":pull"))["token"]
    headers = {"Authorization": "Bearer " + token, "Accept": ACCEPT}
    prefix = "https://ghcr.io/v2/" + repo
    top = bound(get(prefix + "/manifests/" + ref, headers), ref.removeprefix("sha256:"))
    manifest = get(prefix + "/manifests/" + ref.replace(":", "-") + ".sig", headers)
    bound(manifest, sigpin)
    signatures = []
    for layer in json.loads(manifest)["layers"]:
        require(layer["mediaType"] == "application/vnd.dev.cosign.simplesigning.v1+json", "media type")
        raw = get(prefix + "/blobs/" + layer["digest"], headers, blob=True)
        require("sha256:" + digest(raw) == layer["digest"] and len(raw) == layer["size"], "payload")
        if download:
            keep(raw)
        signatures.append(dict(identity=subject(raw, image, ref), payload=digest(raw),
                               signed_log_index=verify(raw, layer["annotations"], keys)))
    require(signatures, "unsigned")
    acquisition = None
    if download:
        keep(manifest)
        acquisition = collect(item, prefix, ref, headers, top, deadline)
    return dict(acquisition=acquisition, ref=item["ref"], signature_manifest=digest(manifest), signatures=signatures)


def registry(download=False, replay=False):
    if download:
        require(CACHE.resolve() == CACHE and Path.cwd() == Path("D:/hive-work/hexgenie-tasks/a2/14"), "wrong target")
        CACHE.mkdir(exist_ok=True)
    pinned = json.loads(bound((PACKETS / "W14-DUAL/a1/oci1/result.json").read_bytes(),
                              "01c25a271718759618c4536ce4e75390eef92d0dcd344191403d7813c4e6539b"))
    if replay:
        return offline(pinned["images"])
    keys = {}
    for k, (url, pin) in TRUST.items():
        raw = bound(get(url), pin)
        if download:
            keep(raw)
        keys[k] = serialization.load_pem_public_key(raw)
    return {k: fetch_signatures(pinned["images"][k], keys, download, SIGPINS[k]) for k in ("base", "akmods")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", action="store_true", help="verify pinned GHCR subjects online")
    parser.add_argument("--layers", action="store_true")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    require(not (args.offline and args.registry), "ambiguous mode")
    require(not args.layers or args.registry, "registry access required")
    print(json.dumps(dict(historical_rpms=history(), signatures=registry(args.layers, args.offline) if args.registry or args.offline else None,
                          release=False, approved=False), indent=2))

