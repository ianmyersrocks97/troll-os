"""Reproducible inert runtime media. No install, application imports or boot."""
import ast
import base64
from contextlib import ExitStack, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inputs as inp
from inputs import need, sha, canonical
import trace13
import readback

MAX = 48 << 20
TARGETS = {"a": inp.WORK / "runtime-a.tar", "b": inp.WORK / "runtime-b.tar"}


def safe(name):
    need(type(name) is str and name.startswith(("image/usr/", "wheels/hive/", "wheels/dbos/", "proof/"))
         and len(name) <= 235 and all(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_+.~-]*", p)
                                      and not p.endswith(".") for p in name.split("/")), "unsafe media name")


def block(name, size):
    safe(name)
    need(type(size) is int and 0 <= size <= 8 << 20, "member size")
    item = tarfile.TarInfo(name)
    item.size, item.mode, item.uid, item.gid, item.mtime = size, 0o444, 0, 0, 0
    raw = item.tobuf(tarfile.USTAR_FORMAT, encoding="ascii", errors="strict")
    need(len(raw) == 512, "USTAR bounds")
    return raw


class Plan:
    def __init__(self):
        self.entries = {}
        self.paths = set()
        self.bytes = 0

    def add(self, name, data, readback=None):
        safe(name)
        path = name.casefold()
        need(path not in self.paths and len(data) <= 8 << 20 and len(self.paths) < 1024, "duplicate or oversized file")
        parts = path.split("/")
        need(not any(other.startswith(path + "/") for other in self.paths)
             and all("/".join(parts[:i]) not in self.paths for i in range(1, len(parts))), "path collision")
        self.bytes += len(data)
        need(self.bytes <= MAX, "media total")
        self.paths.add(path)
        self.entries[name] = (len(data), sha(data), readback if readback else lambda: data)

    def inventory(self):
        return {name: dict(size=row[0], sha256=row[1]) for name, row in sorted(self.entries.items())}


def projection(plan, profile, archive, filename, v):
    """Reflect the exact archive bodies in the tar only. No package tree on the host."""
    dist = "-".join(filename.split("-")[:2]) + ".dist-info/"
    record = dist + "RECORD"
    items = archive.infolist()
    need(len(items) <= 512 and not archive.comment and sum(i.file_size for i in items) <= 32 << 20,
         "zip bounds")
    files, seen = {}, set()
    for item in items:
        v.member(item)
        name = item.filename
        folded = name.rstrip("/").casefold()
        need(folded not in seen, "zip duplicate")
        seen.add(folded)
        if not item.is_dir():
            files[name] = item
    required = {record, dist + "METADATA", dist + "WHEEL"}
    need(required <= files.keys(), "ZIP metadata missing")
    rows = v.records(archive.read(record), set(files), record)
    for name, info in files.items():
        data = archive.read(info)
        if name != record:
            h = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode("ascii").rstrip("=")
            need(rows[name] == ("sha256=" + h, str(len(data))), "record mismatch")
        if ".data/" in name:
            need(name == "greenlet-3.5.6.data/headers/greenlet.h", "unapproved wheel scheme")
        if name in v.DATA_ONLY:
            need(sha(data) == v.DATA_ONLY[name], "inert resource")
        target = "image/" + inp.RUNTIME + profile + "/site/" + name
        plan.add(target, data, lambda z=archive, i=info: z.read(i))
    return len(files)


def hive_yaml(archive, v, elf, providers):
    dist = "pyyaml-6.0.3.dist-info/"
    metadata = archive.read(dist + "METADATA")
    need(sha(metadata) == inp.METADATA_SHA, "6.0.3 core metadata")
    message = v.header(metadata)
    need(message["Name"] == "PyYAML" and message["Version"] == "6.0.3"
         and message["Requires-Python"] == ">=3.8" and not message.get_all("Requires-Dist", [])
         and message.get("License") == "MIT" and message.get_all("License-File") == ["LICENSE"]
         and sha(archive.read(dist + "licenses/LICENSE")) == v.LICENSE_TEXT["pyyaml"]["LICENSE"],
         "6.0.3 identity or license")
    _, declared = v.tags(inp.WHEEL, v.header(archive.read(dist + "WHEEL")), True)
    native = "yaml/_yaml" + v.EXT
    need([n for n in archive.namelist() if ".so" in n] == [native], "6.0.3 extension")
    module = elf.inspect_elf(archive.read(native))
    need(module["needed"] == ["libc.so.6", "libpthread.so.0"] and not module["paths"]
         and not module["soname"] and all(set(required) <= set(providers[lib]["exports"])
         for lib, required in module["versions"].items()), "6.0.3 Debian linkage")
    v.abi_floor(declared, {native: module})
    return dict(version="6.0.3", sha256=inp.WHEEL_SHA, size=inp.BYTES, url=inp.URL, index=inp.INDEX_HASH,
                metadata=inp.METADATA_SHA, license="MIT", tags=declared, extension=module)


def descriptor(plan, app, profiles):
    record = dict(schema="runtime13-v1", profiles=profiles,
                  app={p.removeprefix(inp.APP): sha(data) for p, data in app.items() if p.startswith(inp.APP)},
                  desktop={p: sha(data) for p, data in app.items() if not p.startswith(inp.APP)},
                  files={name.removeprefix("image/" + inp.RUNTIME): row[1] for name, row in plan.entries.items()
                         if name.startswith("image/" + inp.RUNTIME)})
    need(len(record["app"]) == 87 and len(record["desktop"]) == 2 and len(record["files"]) == 667,
         "projection count")
    body = canonical(record)
    source = inp.read(inp.HERE / "guest_entry.py", 16384,
                      "a7328ad183f1a8caaf81946384625482b40542086ee7f3212c50d96523e737d8", lf=True)
    need(source.count(b"@INVENTORY_SHA256@") == 1, "probe anchor")
    probe = source.replace(b"@INVENTORY_SHA256@", sha(body).encode("ascii"))
    ast.parse(probe)
    plan.add("image/" + inp.RUNTIME + "inventory.json", body)
    plan.add("image/" + inp.RUNTIME + "probe.py", probe)
    return dict(inventory_sha256=sha(body), probe_sha256=sha(probe))


@contextmanager
def material():
    inp.guard()
    need(sys.platform == "linux" and os.getuid() == os.geteuid() == 1000
         and Path.home() == Path("/home/hexgenie"), "dedicated offline WSL cache")
    app = inp.payload()
    trace = trace13.hive_trace(app)
    v, s, elf = inp.checkers()
    checked = v.verify(True)
    need(sha(v.lock_text(checked)) == inp.SOURCE_PINS["dbos-cp313.lock"]
         and sha(v.json_bytes(v.supplement(checked))) == inp.SOURCE_PINS["supplement.lock.json"],
         "DBOS supplement")
    plan = Plan()
    for name, data in app.items():
        plan.add("image/" + name, data)
    profiles = {"hive": dict(versions={"PyYAML": "6.0.3"}, imports=["yaml"]),
                "dbos": dict(versions={}, imports=list(trace13.RUNTIME_MODULES))}
    with ExitStack() as stack:
        def add_archive(profile, name, data):
            plan.add(f"wheels/{profile}/{name}", data)
            z = stack.enter_context(zipfile.ZipFile(io.BytesIO(data)))
            return z, projection(plan, profile, z, name, v)

        yml = inp.read(inp.WORK / inp.WHEEL, inp.BYTES, inp.WHEEL_SHA)
        inp.verify_bytes(yml)
        archive, hive_count = add_archive("hive", inp.WHEEL, yml)
        yaml_proof = hive_yaml(archive, v, elf, checked["providers"])
        dbos_count, archives = 0, []
        for key, row in sorted(checked["wheels"].items()):
            name = row["filename"]
            path = (s.WORK if key in s.VERSIONS else s.WSL_CACHE) / name
            data = s.read(path, s.MAX_WHEEL, row["sha256"])
            archive, count = add_archive("dbos", name, data)
            need(count == row["regular_files"], "DBOS RECORD count")
            archives.append(archive)
            dbos_count += count
            profiles["dbos"]["versions"][key] = name.split("-")[1]
        need(hive_count == 24 and dbos_count == 643 and profiles["dbos"]["versions"]["pyyaml"] == "6.0.4",
             "version separation")
        dbos_trace = trace13.dbos_trace(archives)
        sealed = descriptor(plan, app, profiles)
        proof = dict(hive=trace, dbos=dbos_trace, hive_yaml=yaml_proof,
                     dbos_readback=v.summary(checked), profiles=profiles)
        plan.add("proof/dependencies.json", canonical(proof))
        plan.add("proof/dbos-cp313.lock", v.lock_text(checked))
        plan.add("proof/supplement.lock.json", v.json_bytes(v.supplement(checked)))
        inp.guard()
        yield plan, dict(**sealed, payload_sha256=trace13.INVENTORY, payload_count=len(app),
                         hive_site=hive_count, dbos_site=dbos_count, wheels=12,
                         dependency_report_sha256=sha(canonical(proof)),
                         static="PASS", installation="NOT_RUN", imports="NOT_RUN", workflow="NOT_RUN")


def transfer(stream, plan, writing):
    """Check headers, body, canonical padding and exact EOF without extraction."""
    total, digest = 0, hashlib.sha256()
    def emit(data):
        nonlocal total
        total += len(data)
        need(total <= MAX, "media size")
        if writing:
            need(stream.write(data) == len(data), "short write")
        else:
            need(stream.read(len(data)) == data, "noncanonical media bytes")
        digest.update(data)

    for index, (name, (length, expected, source)) in enumerate(sorted(plan.entries.items())):
        if index % 128 == 0:
            inp.guard()
        emit(block(name, length))
        data = source()
        need(len(data) == length and sha(data) == expected, "source changed")
        emit(data)
        emit(bytes(-length % 512))
    emit(bytes(1024))
    emit(bytes(-total % tarfile.RECORDSIZE))
    if not writing:
        need(stream.read(1) == b"", "trailing data")
    return dict(media_sha256=digest.hexdigest(), media_bytes=total, entries=len(plan.entries),
                roster_sha256=sha(canonical(plan.inventory())))


def process(path, write):
    inp.guard()
    need(path in TARGETS.values() and path.resolve() == path and inp.WORK.is_dir(), "media path")
    if write:
        need(not os.path.lexists(path), "create-only media")
    pinned = readback.lock()
    with material() as (plan, details):
        need(all(pinned[key] == value for key, value in details.items())
             and sha(canonical(plan.inventory())) == pinned["roster_sha256"], "unreviewed input set")
        if write:
            with path.open("xb") as output:
                expected = transfer(output, plan, True)
                output.flush()
                os.fsync(output.fileno())
        inp.guard()
        need(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
             and 0 < path.stat().st_size <= MAX, "media file")
        with path.open("rb") as raw:
            observed = transfer(raw, plan, False)
        if write:
            need(expected == observed, "media readback")
        result = dict(**observed, **details)
        need(result == pinned, "media lock differs")
        inp.guard()
        return result


if __name__ == "__main__":
    need(len(sys.argv) == 3 and sys.argv[1] in ("--build", "--verify") and sys.argv[2] in TARGETS,
         "use --build or --verify followed by a or b")
    print(json.dumps(process(TARGETS[sys.argv[2]], sys.argv[1] == "--build"), sort_keys=True, indent=2))
