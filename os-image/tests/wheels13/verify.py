"""Read-only static checks for the Debian DBOS wheel supplement."""
import base64
import csv
from email.parser import BytesParser
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sources as s
from sources import digest, normalize, require
from elf import inspect_elf, linkage, read_debian

LICENSE_TEXT = {
    "greenlet": {"LICENSE": "769831d6e5dfaf2c20802faccff1fafb4c2025dd8f6253dfa47fcad59d4d0979",
                 "LICENSE.PSF": "e5ff3c23c110e494cd7d736c10fd96d462457bafeca310840db6527298c7d46b"},
    "psycopg-binary": {"LICENSE.txt": "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118"},
    "pyyaml": {"LICENSE": "8d3928f9dc4490fd635707cb88eb26bd764102a7282954307d3e5167a577e8a4"},
}
NATIVE = {
    "greenlet": ("greenlet/_greenlet", "greenlet/tests/_test_extension", "greenlet/tests/_test_extension_cpp"),
    "psycopg-binary": ("psycopg_binary/_psycopg", "psycopg_binary/pq"),
    "pyyaml": ("yaml/_yaml",),
}
EXT = ".cpython-313-x86_64-linux-gnu.so"
# Upstream includes these inert Windows build inputs in the locked Linux wheel.
# They have no executable bit, live outside any scripts scheme and are never run.
DATA_ONLY = {
    "greenlet/platform/setup_switch_x64_masm.cmd": "6690a5509794d2e8c43d24d63527a93f45b67fd5e2610280f10292a15a2ef045",
    "greenlet/platform/switch_arm64_masm.obj": "0e62e7201fe2728107033d676ae7bfa493d366047d12533bf8d9b3b6bfa8f7f5",
    "greenlet/platform/switch_x64_masm.obj": "18db5337161da3b89d15462c42ffa6ad75a0c93e4427ddfef6af7494deacbed4",
}


def member(info):
    name = info.filename
    mode = info.external_attr >> 16
    kind = stat.S_IFMT(mode)
    require(0 < len(name) <= 224 and info.orig_filename == name
            and all(re.fullmatch("[A-Za-z0-9_][A-Za-z0-9_.+~-]*", segment)
                    and not segment.endswith(".") for segment in name.removesuffix("/").split("/")),
            "archive path")
    require(kind in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
            and not mode & 0o7002 and info.flag_bits & ~0x800 == 0
            and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            and 0 <= info.file_size <= 8 << 20 and (not info.is_dir() or info.file_size == 0)
            and info.file_size <= 64 * max(info.compress_size, 1), "archive member bounds or type")
    if name in DATA_ONLY:
        require(mode == 0o100644, "non-executable resource")
        return
    require(not name.lower().endswith((".pth", ".pyc", ".pyd", ".exe", ".dll", ".bat", ".cmd", ".obj"))
            and name.lower() not in ("sitecustomize.py", "usercustomize.py"), "unexpected startup file")


def records(raw, names, self_name):
    require(len(raw) <= 256 << 10, "RECORD bounds")
    result = {}
    for line in csv.reader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True):
        require(len(line) == 3 and line[0] in names and line[0] not in result, "RECORD member")
        name, h, size = line
        if name == self_name:
            require(h == size == "", "RECORD self")
        else:
            require(re.fullmatch("sha256=[a-zA-Z0-9_-]{43}", h) and re.fullmatch("0|[1-9][0-9]{0,7}", size),
                    "RECORD digest")
        result[name] = h, size
    require(set(result) == names and self_name in result, "RECORD coverage")
    return result


def header(raw):
    require(0 < len(raw) <= 512 << 10, "metadata size")
    msg = BytesParser().parsebytes(raw)
    require(not msg.defects, "metadata syntax")
    for key in ("Name", "Version", "Requires-Python", "License", "License-Expression",
                "Root-Is-Purelib", "Wheel-Version"):
        require(len(msg.get_all(key, [])) <= 1, "duplicate metadata field")
    return msg


def tags(filename, wheel, native):
    stub, python, abi, platform = filename.removesuffix(".whl").rsplit("-", 3)
    require(wheel.get("Wheel-Version") == "1.0" and wheel.get("Root-Is-Purelib") == str(not native).lower(),
            "wheel format")
    if native:
        require(python == abi == "cp313", "Python ABI")
        for value in platform.split("."):
            require(value == "manylinux2014_x86_64" or
                    re.fullmatch(r"manylinux_2_(17|24|28)_x86_64", value), "platform tag")
    else:
        require(python in ("py3", "py2.py3") and abi == "none" and platform == "any", "universal tag")
    expected = sorted(f"{p}-{abi}-{a}" for p in python.split(".") for a in platform.split("."))
    require(sorted(wheel.get_all("Tag", [])) == expected, "WHEEL/filename mismatch")
    return stub, expected


def abi_floor(declared, objects):
    floors = [17 if tag.endswith("-manylinux2014_x86_64") else
              int(re.fullmatch(r"cp313-cp313-manylinux_2_(\d+)_x86_64", tag)[1]) for tag in declared]
    for obj in objects.values():
        for requirements in obj["versions"].values():
            for version in requirements:
                if version.startswith("GLIBC_"):
                    require(re.fullmatch(r"GLIBC_2\.\d+(?:\.\d+)?", version)
                            and release_number(version[6:]) <= release_number("2." + str(min(floors))),
                            "GLIBC above declared floor")


def release_info(name, public, msg, license_id):
    info = public["info"]
    require((info.get("license_expression") or info.get("license")) == license_id == s.LICENSES[name]
            and sorted(info["license_files"]) == sorted(msg.get_all("License-File", []))
            and sorted(info.get("requires_dist") or []) == sorted(msg.get_all("Requires-Dist", []))
            and msg.get("Requires-Python") == info["requires_python"], "release metadata differs")
    require(not public.get("vulnerabilities"), "release vulnerability entry")


def verify_archive(raw, name, filename, ctx, owner, public=None):
    native = name in s.VERSIONS
    stub = "-".join(filename.split("-")[:2])
    dist = stub + ".dist-info/"
    self_name = dist + "RECORD"
    expected = ctx["markers"][filename.replace("-cp313-cp313-", "-cp312-cp312-")]
    tools = ctx["tools"][name]
    require(raw.startswith(b"PK\x03\x04") and len(raw) <= s.MAX_WHEEL, "wheel container")
    objects, notices, sbom = {}, {}, []
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        items = archive.infolist()
        require(0 < len(items) <= 512 and not archive.comment
                and sum(i.file_size for i in items) <= 32 << 20, "archive total")
        paths, files = set(), {}
        for info in items:
            member(info)
            path = info.filename
            folded = path.removesuffix("/").casefold()
            require(folded not in paths, "duplicate archive path")
            paths.add(folded)
            top = path.split("/")[0]
            require(not top.endswith(".dist-info") or top + "/" == dist, "alien dist-info")
            if top.endswith(".data"):
                require(name == "greenlet" and top == stub + ".data" and (info.is_dir() or
                        path == top + "/headers/greenlet.h"), "unexpected wheel scheme")
            if not info.is_dir():
                require(folded not in owner and not any(prior.startswith(folded + "/") for prior in owner),
                        "file overlap")
                owner.add(folded)
                files[path] = info
        names = set(files)
        require({self_name, dist + "WHEEL", dist + "METADATA"} <= names, "wheel structure")
        for p in paths:
            parts = p.split("/")
            require(all("/".join(parts[:i]) not in owner for i in range(1, len(parts))), "file-as-directory")
        index = records(archive.read(self_name), names, self_name)
        for path, info in files.items():
            if path == self_name:
                continue
            content = archive.read(info)
            if path in DATA_ONLY:
                require(name == "greenlet" and digest(content) == DATA_ONLY[path], "inert resource pin")
            h = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode("ascii").rstrip("=")
            require(index[path] == ("sha256=" + h, str(len(content))), "RECORD bytes")
            if content.startswith(b"\x7fELF") or re.search(r"\.so(?:\.[0-9.]+)?$", path):
                require(native and (path in [stem + EXT for stem in NATIVE[name]]
                        or name == "psycopg-binary" and path.startswith("psycopg_binary.libs/")),
                        "unexpected native code")
                objects[path] = inspect_elf(content)
            if path.startswith(dist) and Path(path).name.startswith(("LICENSE", "COPYING")):
                notices[Path(path).name] = digest(content)
            if path == dist + "sboms/auditwheel.cdx.json":
                document = s.parse(content)
                require(document["bomFormat"] == "CycloneDX" and
                        document["metadata"]["component"]["version"] == tools["version"], "SBOM identity")
                sbom = sorted(f"{component['name']}@{component['version']}" for component in document["components"])
        wheel = header(archive.read(dist + "WHEEL"))
        _, declared = tags(filename, wheel, native)
        metadata = archive.read(dist + "METADATA")
        msg = header(metadata)
        license_id = msg.get("License-Expression") or msg.get("License")
        require(normalize(msg["Name"]) == name and msg["Version"] == tools["version"]
                and license_id == tools["license"] and notices, "wheel identity or license")
        require(digest(metadata) == expected["metadata_sha256"] and msg["Requires-Python"] == expected["python"]
                and msg.get_all("Requires-Dist", []) == expected["requirements"], "dependency snapshot")
        if native:
            require(notices == LICENSE_TEXT[name] and sorted(msg.get_all("License-File", [])) == sorted(notices),
                    "license material")
            require(all(stem + EXT in objects for stem in NATIVE[name]), "native module missing")
            abi_floor(declared, objects)
            release_info(name, public, msg, license_id)
    return dict(filename=filename, size=len(raw), sha256=digest(raw), tags=declared, regular_files=len(files),
                metadata_sha256=digest(metadata), license=license_id, license_files=notices,
                requires_python=expected["python"], requires_dist=expected["requirements"], sbom=sbom), objects


def release_number(version):
    match = re.fullmatch(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.post(\d+))?", version)
    require(match, "release format")
    return tuple(int(v) if v else (0 if i < 3 else -1) for i, v in enumerate(match.groups()))


def applies(marker, extras):
    if not marker:
        return True
    marker = marker.removeprefix('implementation_name != "pypy" and ')
    extra = re.fullmatch(r'extra == "([a-z0-9_-]+)"', marker)
    if extra:
        return extra[1] in extras
    if marker.startswith("platform_machine"):
        require(not re.sub(r'platform_machine == "[^"]+"| or |[()]', "", marker), "machine marker")
        return 'platform_machine == "x86_64"' in marker
    require(marker in ('python_version < "3.8"', 'python_version < "3.13"', 'sys_platform == "win32"'),
            "unknown marker")
    return False


def closure(wheels, plan):
    """Re-evaluate the specific marker grammar in the 11 locked distributions."""
    versions = {n: w["filename"].split("-")[1] for n, w in wheels.items()}
    for wheel in wheels.values():
        for token in wheel["requires_python"].replace(" ", "").split(","):
            if token not in ("!=3.0.*", "!=3.1.*", "!=3.2.*"):
                require(token.startswith(">=") and release_number("3.13.5") >= release_number(token[2:]),
                        "Python version")
    extras = {"dbos": set()}
    while True:
        before = {k: v.copy() for k, v in extras.items()}
        edges = []
        for parent, chosen in before.items():
            for req in wheels[parent]["requires_dist"]:
                spec, _, marker = req.partition("; ")
                if not applies(marker, chosen):
                    continue
                matched = re.fullmatch(r"([a-z0-9-]+)(?:\[([a-z]+)\])? *(?:(>=|==)([\d.post]+))?", spec)
                require(matched, "unsupported requirement")
                dep, extra, op, minimum = matched.groups()
                require(dep in versions, "unknown dependency")
                if op:
                    require(versions[dep] == minimum if op == "==" else
                            release_number(versions[dep]) >= release_number(minimum), "dependency bounds")
                extras.setdefault(dep, set()).update([extra] if extra else [])
                edges.append(dict(parent=parent, child=dep, requires=req, found=versions[dep]))
        if extras == before:
            break
    require({k: sorted(v) for k, v in extras.items()} == plan["extras"] and len(wheels) == 11
            and edges == plan["edges"], "closure changed")
    return edges


def verify(all_wheels):
    ctx = s.context()
    if all_wheels:
        require(sys.platform == "linux" and os.geteuid() == 1000 and Path.home() == Path("/home/hexgenie")
                and s.ROOT == s.HIVE / "genesis-1217" and s.WSL_CACHE.resolve() == s.WSL_CACHE
                and not os.path.lexists(s.WSL_CACHE / "STOP"), "dedicated WSL cache required")
    wheels, objects, owner = {}, {}, set()
    for name, filename in sorted(ctx["files"].items()):
        s.guard()
        if name in s.VERSIONS:
            meta = s.read(s.metadata_file(name), s.MAX_JSON)
            public = s.parse(meta)
            item = s.candidate(name, public, ctx)
            raw = s.read(s.WORK / filename, s.MAX_WHEEL, item["sha256"])
            s.verify_blob(item, raw)
            row, native = verify_archive(raw, name, filename, ctx, owner, public)
            row.update(url=item["url"], blake2b_256=item["blake2b_256"],
                       release="https://pypi.org" + s.release_path(name), release_sha256=digest(meta))
            objects.update(native)
        elif all_wheels:
            raw = s.read(s.WSL_CACHE / filename, s.MAX_WHEEL, ctx["tags"][filename]["sha256"])
            row, _ = verify_archive(raw, name, filename, ctx, owner)
        else:
            prior = ctx["markers"][filename]
            row = dict(filename=filename, sha256=ctx["tags"][filename]["sha256"],
                       requires_python=prior["python"], requires_dist=prior["requirements"])
        wheels[name] = row
    edges = closure(wheels, ctx["plan"])
    providers = read_debian()
    links = linkage(objects, providers)
    s.guard()
    return dict(wheels=wheels, objects=objects, linkage=links, providers=providers, edges=edges,
                actual_wheels=11 if all_wheels else 3)


def lock_text(report):
    lines = ["# Proposed Debian amd64 CPython 3.13.5 DBOS closure. Static verification only.",
             "# Source requirements.lock SHA-256 " + s.LOCK]
    for name, row in sorted(report["wheels"].items()):
        lines.append(name + "==" + row["filename"].split("-")[1] + " --hash=sha256:" + row["sha256"])
    return ("\n".join(lines) + "\n").encode("ascii")


def json_bytes(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("ascii")


def supplement(report):
    return dict(schema="debian-cp313-wheel-supplement-v1", scope="static-proposal", runtime="NOT_RUN",
                target="Debian trixie amd64 CPython 3.13.5 glibc 2.41", root="dbos==3.7.0",
                sources=dict(pins_lf=s.PINS, requirements=s.LOCK, projection=s.PROJECTION, markers=s.MARKERS,
                             tags=s.TAGS, debian=s.DEBIAN), closure_sha256=digest(lock_text(report)),
                project_count=11, resolved_edges=len(report["edges"]), linkage=report["linkage"],
                inert_windows_resources=DATA_ONLY,
                wheels={n: report["wheels"][n] for n in s.VERSIONS},
                libraries={p: dict(sha256=v["sha256"], needed=v["needed"], paths=v["paths"])
                           for p, v in report["objects"].items()},
                providers={n: {k: v[k] for k in ("package", "version", "archive_sha256", "sha256")}
                           for n, v in report["providers"].items()})


def summary(report):
    readback = report["actual_wheels"]
    selected = [row for name, row in report["wheels"].items() if readback == 11 or name in s.VERSIONS]
    return dict(static="PASS", runtime="NOT_RUN", admission="NOT_RUN", wheel_files_read=readback,
                compressed_bytes=sum(r["size"] for r in selected),
                regular_files=sum(r["regular_files"] for r in selected), marker_edges=len(report["edges"]),
                system_libraries=len(report["providers"]), bundled_libraries=len(report["linkage"]["bundled"]),
                version_namespace_checks=report["linkage"]["version_checks"],
                closure_sha256=digest(lock_text(report)), supplement_sha256=digest(json_bytes(supplement(report))))


def main():
    require(sys.argv[1:] in (["--three"], ["--all"]), "use --three or --all")
    report = verify(sys.argv[1] == "--all")
    require(s.read(s.HERE / "supplement.lock.json", 65536) == json_bytes(supplement(report))
            and s.read(s.HERE / "dbos-cp313.lock", 4096) == lock_text(report), "candidate lock differs")
    print(json_bytes(summary(report)).decode("ascii"), end="")


if __name__ == "__main__":
    main()
