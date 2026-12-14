"""A-03. Offline evidence for nine Ruflo 3.88.0 findings, never a runtime gate pass."""
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tarfile

REF = Path(__file__).absolute().parents[1] / (
    "ledger/overseer/packets/HX-NEXT-06/a1/ruflo-3.88-reconciliation-s8.json")
REF_SHA = "d01e9fd68631f7341b2e899577efebbadef85b6165512a47512723e7f651abb7"
NPM = Path("D:/Caches/npm")
ROOT = NPM / "_npx/2ed56890c96f58f7/node_modules"
CACHE = NPM / "_prebuilds/4d2ad7-better-sqlite3-v12.11.1-node-v137-win32-x64.tar.gz"
SQL = "better-sqlite3"
INNER = "agentic-flow/node_modules/" + SQL
HNSW = "hnswlib-node"
CLI = "@claude-flow/cli/node_modules/@claude-flow/"
MANIFESTS = {  # package path relative to ROOT -> version, package.json SHA-256
    INNER: ("11.10.0", "58e81504576abccfacbfd08dc9432dc3a00d0fc0454685cb7a76aaf976cf25a9"),
    SQL: ("12.11.1", "4665126292eff5dffe6c0ffabf98c4de18e479aa0b53edd775028eb567b3ecc1"),
    HNSW: ("3.0.0", "2ec256b1481fb1cc5fa2bff4ac43cc1f56b4e7c0eb197ff82b2cb8144bf31621"),
    CLI + "mcp": ("3.1.9", "06b4015791547c48b65bc09ee0acb829282d83d425cfd2342aef676651c1231a"),
    CLI + "security": ("3.0.8", "ddbc37bc0073fae48e34fc1eba9395bc6c6cb42334cee73a32a9e7b1f2fba030"),
    "@claude-flow/memory": ("3.4.3", "31f9d6dbf44863b8d01df954fcb38b05fc98677160aca5d7a78335b632b693f2"),
    "@claude-flow/security": ("3.0.8", "5535b89e0e0b72ee72c58d17caecd37e95e5550c350277b863f0c3b111738635"),
    "@claude-flow/shared": ("3.0.11", "5f45398e13c19224311c5e53500d992d6dda9e53ebd5d249bba16931bf79e045"),
}
SECURITY = (335, "37d544df7626c7cd3770d30cb5e7d69a03ae3e9f55dc634ad551689d39418fc0")
TERMS = {  # line of the MIT label in README.md
    CLI + "mcp": (467, "97e68068d018acee50aaf87550c0b0676c2f1eb613fcc024334f50dc4c9e87dc"),
    CLI + "security": SECURITY,
    "@claude-flow/memory": (898, "690b2b7bf74b6d7d741e0c468ed36e816034b5396b37ef93ea2ccae86214e55c"),
    "@claude-flow/security": SECURITY,
    "@claude-flow/shared": (356, "709f215c295a2ccb89dd9fe5d0f13d12ecd14f0e8c031beae632e7d8ba916ed1"),
}
NATIVE = {  # adjacent generated .vcxproj SHA-256, or None for the cache comparison
    (INNER, "better_sqlite3"): "dedb0003879096b69b2ce5024473e57584849bd5fb90c37828f0526a6800d2a6",
    (INNER, "test_extension"): "c7a70260a4f2d2b5fdb096b844640e01d6f0be277bf81d97a481f72c95eee494",
    (SQL, "better_sqlite3"): None,
    (HNSW, "addon"): "386e7ec2a2bde0baefa46ef3b9628633fcd6beb56c080e13064bc6d63de4c74d",
}
CONFIG = "296e5966fd5ea1313dec2de972fcd730b1899790078c1d31dbd9294cf2b67b9b"
MIT = "09856b52897c91ab67e7456ef43067019f31dfd3b87fda72e655736b1ebdee55"
APACHE = "a6cba85bc92e0cff7a450b1d873c0eaa2e9fc96bf472df0247a26bec77bf3ff9"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(data, digest, path):
    require(hashlib.sha256(data).hexdigest() == digest, f"digest: {path}")
    return data


def pinned(path, digest):
    # Only literal paths and local constants reach this function. Check from the drive down.
    require(path.is_absolute(), "absolute Windows evidence path required")
    for part in (*reversed(path.parents), path):
        meta = part.lstat()
        require(not (getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                and not stat.S_ISLNK(meta.st_mode), f"redirect: {part}")
    require(stat.S_ISREG(meta.st_mode) and meta.st_size <= 2_000_000, f"file type/size: {path}")
    with path.open("rb") as stream:
        data = stream.read(2_000_001)
    return verify(data, digest, path)


def coverage(ref, lock):
    packages = lock["packages"]
    require(lock["lockfileVersion"] == 3 and len(packages) == ref["locked_paths"] == 621
            and packages["node_modules/ruflo"]["version"] == "3.88.0"
            and packages["node_modules/@claude-flow/cli"]["version"] == "3.88.0"
            and ref["runtime"] == "NOT_RUN", "scope")
    require(sorted(ref["bundled"]) == sorted(k for k, v in packages.items() if v.get("inBundle")),
            "bundle paths")
    require(sorted(ref["no_terms"]) == sorted("node_modules/" + p for p in TERMS)
            == sorted(k for k, v in packages.items() if not v.get("license")), "terms paths")
    outputs = {(r["key"], r["file"]): r["sha256"] for r in ref["native"]}
    require(len(ref["native"]) == 4 and set(outputs) == {
        ("node_modules/" + p, f"build/Release/{target}.node") for p, target in NATIVE},
        "native paths")
    return outputs


def confirm_pe(data):
    off = int.from_bytes(data[60:64], "little")
    require(data[:2] == b"MZ" and off >= 64 and data[off:off + 6] == b"PE\0\0\x64\x86"
            and data[off + 24:off + 26] == b"\x0b\x02", "expected PE32+ AMD64")


def compare_prebuild(archive, binary):
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        member = tar.next()
        require(member and member.isfile() and member.name == "build/Release/better_sqlite3.node"
                and member.size == len(binary), "prebuild member")
        require(tar.extractfile(member).read(member.size) == binary and tar.next() is None,
                "prebuild mismatch")


def audit():
    ref = json.loads(pinned(REF, REF_SHA))
    lock = json.loads(pinned(ROOT / ".package-lock.json", ref["lock_sha256"]))
    outputs = coverage(ref, lock)
    cache = ref["local_prebuild"]
    require(cache["name"] == CACHE.name, "cache filename")
    archive = pinned(CACHE, cache["sha256"])
    rows = []
    for path, (version, digest) in MANIFESTS.items():
        key, name = "node_modules/" + path, path.split("/node_modules/")[-1]
        entry = lock["packages"][key]
        base = ROOT / path
        manifest = json.loads(pinned(base / "package.json", digest))
        bundle = path.startswith(CLI)
        require(entry["version"] == manifest["version"] == version and manifest["name"] == name
                and entry.get("inBundle", False) is bundle
                and bool(entry.get("integrity")) != bundle, key)
        row = dict(key=key, name=name, version=version, inBundle=bundle, manifest_sha256=digest)
        if path in TERMS:
            line, sha = TERMS[path]
            text = pinned(base / "README.md", sha).splitlines()
            require(not {"license", "licenses"} & manifest.keys()
                    and text[line-3:line] == [b"## License", b"", b"MIT"], key)
            rows.append(dict(row, readme_sha256=sha, line=line, label="MIT", terms="unresolved"))
            continue
        lic, filename, sha = (("Apache-2.0", "LICENSE.txt", APACHE) if path == HNSW
                              else ("MIT", "LICENSE", MIT))
        pinned(base / filename, sha)
        require(entry["license"] == manifest["license"] == lic and entry["hasInstallScript"], key)
        row.update(package_label=lic, license_file=filename, license_sha256=sha)
        for (owner, target), project in NATIVE.items():
            if owner != path:
                continue
            file = f"build/Release/{target}.node"
            binary = pinned(base / file, outputs[key, file])
            confirm_pe(binary)
            item = dict(row, file=file, sha256=outputs[key, file], architecture="PE32+ AMD64")
            if project:
                config = pinned(base / "build/config.gypi", CONFIG)
                cfg = json.loads(config.split(b"\n", 1)[1])
                proj = pinned(base / f"build/{target}.vcxproj", project)
                require(cfg["variables"]["target_arch"] == "x64"
                        and cfg["variables"]["node_module_version"] == 137
                        and cfg["target_defaults"]["default_configuration"] == "Release"
                        and b'Release|x64' in proj and b"<PlatformToolset>v143</PlatformToolset>" in proj
                        and b"<TargetExt>.node</TargetExt>" in proj, file)
                item.update(origin="unverified local build", config_sha256=CONFIG, project_sha256=project)
            else:
                require(cache["matches"] == outputs[key, file], "cache reference")
                compare_prebuild(archive, binary)
                item.update(origin="local cache match only", archive_sha256=cache["sha256"])
            rows.append(item)
    return ref, lock, rows, archive


def rejects(reason, check, *args):
    try:
        check(*args)
    except ValueError as exc:
        require(str(exc) == reason, f"unexpected failure: {exc}")
        return
    raise ValueError(f"accepted invalid control: {reason}")


def main(mode):
    ref, lock, rows, archive = audit()
    counts = [sum(field in row for row in rows)
              for field in ("file", "archive_sha256", "project_sha256", "readme_sha256")]
    require(len(rows) == 9 and counts == [4, 1, 3, 5], "findings")
    result = dict(mode=mode, reconciliation_sha256=REF_SHA, lock_sha256=ref["lock_sha256"],
                  native=counts[0], local_cache_matches=counts[1],
                  unverified_builds=counts[2], unresolved_terms=counts[3],
                  runtime="NOT_RUN", admission="WITHHELD")
    if mode == "contract":
        result.update(records=rows)
    elif mode == "test":
        native, terms = ref["native"], ref["no_terms"]
        for bad in (native[:-1], native[:-1] + [native[0]], native + [native[0]]):
            rejects("native paths", coverage, dict(ref, native=bad), lock)
        rejects("terms paths", coverage, dict(ref, no_terms=terms[:-1]), lock)
        # Same package version, different security paths.
        swapped = [terms[3] if k == terms[1] else k for k in terms]
        rejects("terms paths", coverage, dict(ref, no_terms=swapped), lock)
        packages = lock["packages"].copy()
        packages[terms[1]] = dict(packages[terms[1]], inBundle=False)
        rejects("bundle paths", coverage, ref, dict(lock, packages=packages))
        rejects("scope", coverage, dict(ref, runtime="PASS"), lock)
        result.update(rejected=["missing output", "duplicate output", "extra output",
                                "missing terms path", "collapsed security", "bundle change", "runtime"])
    else:
        native = ref["native"]
        changed = [dict(native[0], file="../other.node"), *native[1:]]
        rejects("native paths", coverage, dict(ref, native=changed), lock)
        binary = pinned(ROOT / SQL / "build/Release/better_sqlite3.node", ref["local_prebuild"]["matches"])
        altered = bytearray(binary)
        altered[int.from_bytes(binary[60:64], "little") + 4] ^= 1
        rejects("expected PE32+ AMD64", confirm_pe, altered)
        rejects("prebuild mismatch", compare_prebuild, archive, altered)
        rejects("digest: .node", verify, altered, ref["local_prebuild"]["matches"], ".node")
        rejects("digest: cache", verify, archive[:-1], ref["local_prebuild"]["sha256"], "cache")
        rejects("digest: lock", verify, b"{}", ref["lock_sha256"], "lock")
        security = "@claude-flow/security"
        manifest = pinned(ROOT / security / "package.json", MANIFESTS[security][1])
        rejects("digest: bundled", verify, manifest, MANIFESTS[CLI + "security"][1], "bundled")
        result.update(rejected=["path traversal", "PE machine", "changed member bytes",
                                "binary digest", "truncated cache", "empty lock", "swapped manifest"])
    print(json.dumps(dict(result, static="PASS"), sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1:] not in (["test"], ["contract"], ["security"]):
        sys.exit("usage: python -IB tools/audit_ruflo_outputs.py test|contract|security")
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        sys.exit(f"static audit FAIL: {exc}")
