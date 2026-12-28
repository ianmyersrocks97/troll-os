"""Hash-pinned CPython 3.13 Linux wheels for scaffold hard imports that Debian 13 does not package.

Every wheel must be (a) listed with its exact version in a repo uv lock (requirements*.lock, generated
with --generate-hashes) and (b) match one of that lock's SHA-256 hashes. Wheels come only from
files.pythonhosted.org; no build, no installer: payload_packager.py unzips them into /usr/lib/hexgenie/vendor.

  python3 vendor_wheels.py lock    # resolve wheel URLs via PyPI JSON, write vendor-wheels.lock.json
  python3 vendor_wheels.py fetch   # download + verify into RUNTIME/wheels
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import HERE, RUNTIME, UNIFIED, canonical, need, sha256_bytes, sha256_file

WHEELS = RUNTIME / "wheels"
VLOCK = HERE / "vendor-wheels.lock.json"
LOCKS = ["requirements-focus5.lock", "requirements-focus4.lock", "requirements-focus3.lock", "requirements.lock",
         "requirements-abilities.lock"]
# Missing from trixie or required at a different version for the locked DBOS runtime.
NAMES = ["duckdb", "librosa", "cedarpy", "manifold3d", "mcp", "mcp-types", "httpx2", "opentelemetry-api",
         "typing-inspection", "pydantic", "pydantic-core", "sse-starlette", "annotated-types", "importlib-metadata",
         "zipp", "typing-extensions", "sqlite-vec",
         "dbos", "croniter", "psycopg", "psycopg-binary", "sqlalchemy", "python-dateutil", "greenlet", "pyyaml",
         # The 100 abilities (HIVE-621 to 720). numpy stays Debian's own, which scipy and numba there were built with.
         "fonttools", "ml-dtypes", "networkx", "onnx", "opencv-python-headless", "protobuf", "shapely",
         # The Model Scout tests a downloaded text model with this. Without it no such model could ever be tried.
         "tokenizers"]
HOSTS = {"pypi.org", "files.pythonhosted.org"}


def lock_hashes(names=NAMES):
    found = {}
    for lf in LOCKS:
        text = (UNIFIED / lf).read_text("utf-8")
        for m in re.finditer(r"(?m)^([A-Za-z0-9_.-]+)==([^ \\\n]+)((?:\s*\\\n\s+--hash=sha256:[0-9a-f]{64})+)", text):
            name = m.group(1).lower().replace("_", "-")
            if name in names and name not in found:
                found[name] = dict(version=m.group(2), lock=lf,
                                   hashes=sorted(set(re.findall(r"sha256:([0-9a-f]{64})", m.group(3)))))
    return found


def compatible(fn: str) -> bool:
    if fn.endswith("-py3-none-any.whl") or fn.endswith("-py2.py3-none-any.whl"):
        return True
    if re.search(r"-py3-none-(?:manylinux[_0-9a-z]*x86_64\.?)+\.whl$", fn):
        return True
    m = re.search(r"-(cp3\d+)-(cp313|abi3)-((?:manylinux[_0-9a-z]*x86_64\.?)+)\.whl$", fn)
    if not m:
        return False
    if m.group(2) == "abi3" and int(m.group(1)[3:]) > 13:
        return False
    if m.group(2) == "cp313" and m.group(1) != "cp313":
        return False
    globs = [tuple(map(int, g)) for g in re.findall(r"manylinux_(\d+)_(\d+)_x86_64", fn)]
    return (not globs) or min(globs) <= (2, 41) or "manylinux2014" in fn


def opener():
    class Same(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            need(newurl.startswith("https://") and urllib.parse.urlsplit(newurl).netloc in HOSTS,
                 "off-host or non-https redirect " + newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), Same)


def build_lock():
    pins = lock_hashes()
    need(set(pins) == set(NAMES), f"not in repo locks: {sorted(set(NAMES) - set(pins))}")
    op, rows = opener(), []
    for name in NAMES:
        pin = pins[name]
        meta = json.load(op.open(f"https://pypi.org/pypi/{name}/{pin['version']}/json", timeout=60))
        files = [u for u in meta["urls"] if u["packagetype"] == "bdist_wheel" and compatible(u["filename"])
                 and u["digests"]["sha256"] in pin["hashes"]]
        need(files, f"no hash-pinned cp313 linux wheel for {name} {pin['version']}")
        f = sorted(files, key=lambda u: ("none-any" not in u["filename"], u["filename"]))[0]
        need(urllib.parse.urlsplit(f["url"]).netloc == "files.pythonhosted.org", "bad url " + f["url"])
        rows.append(dict(name=name, version=pin["version"], filename=f["filename"], url=f["url"], size=f["size"],
                         sha256=f["digests"]["sha256"], source_lock=pin["lock"],
                         license=(meta["info"].get("license_expression") or meta["info"].get("license") or "")[:120]))
    body = dict(schema="hexgenie.focus6.vendor-wheels.v1", python="cpython-3.13 linux x86_64 glibc 2.41",
                count=len(rows), total_bytes=sum(r["size"] for r in rows), wheels=rows)
    body["lock_sha256"] = sha256_bytes(canonical(body))
    return body


def check(lock):
    body = {k: v for k, v in lock.items() if k != "lock_sha256"}
    need(sha256_bytes(canonical(body)) == lock["lock_sha256"], "vendor lock self-hash")
    pins = lock_hashes([w["name"] for w in lock["wheels"]])
    for w in lock["wheels"]:
        need(w["sha256"] in pins[w["name"]]["hashes"] and w["version"] == pins[w["name"]]["version"],
             "wheel not pinned by repo lock: " + w["name"])


def fetch(lock):
    check(lock)
    WHEELS.mkdir(parents=True, exist_ok=True)
    op = opener()
    for w in lock["wheels"]:
        out = WHEELS / w["filename"]
        if out.exists() and sha256_file(out) == w["sha256"]:
            continue
        blob = op.open(w["url"], timeout=300).read()
        need(sha256_bytes(blob) == w["sha256"] and len(blob) == w["size"], "hash mismatch " + w["filename"])
        out.write_bytes(blob)
    return dict(count=lock["count"], bytes=lock["total_bytes"])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if cmd == "lock":
        lk = build_lock()
        VLOCK.write_text(json.dumps(lk, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"count": lk["count"], "bytes": lk["total_bytes"], "lock_sha256": lk["lock_sha256"]}))
    else:
        print(json.dumps(fetch(json.loads(VLOCK.read_text("utf-8")))))
