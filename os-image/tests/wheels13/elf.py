"""Static bounded readback of little-endian AMD64 ELF shared-object dependencies."""
import io
import re
import struct
import tarfile

from sources import DEBIAN, DUAL, WORK, digest, parse, read, require


def inspect_elf(data):
    require(len(data) >= 64 and data[:7] == b"\x7fELF\x02\x01\x01", "ELF64 little-endian")
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    require(header[1:4] == (3, 62, 1) and header[8:10] == (64, 56)
            and 0 < header[10] <= 128, "shared x86-64")
    ph, segments, dynamic = header[5], [], []
    for i in range(header[10]):
        kind, _, off, va, _, size, _, _ = struct.unpack_from("<IIQQQQQQ", data, ph + i * 56)
        require(off + size <= len(data), "ELF segment")
        if kind == 1:
            segments.append((off, va, size))
        if kind == 2:
            dynamic.append((off, size))
    require(len(dynamic) == 1 and dynamic[0][1] <= 65536, "ELF dynamic table")
    off, size = dynamic[0]
    fields = {}
    for pos in range(off, off + size, 16):
        key, val = struct.unpack_from("<qQ", data, pos)
        if not key:
            break
        fields.setdefault(key, []).append(val)
    else:
        raise ValueError("ELF terminator")

    def pointer(addr, length):
        hits = [off + addr - va for off, va, size in segments if va <= addr and addr + length <= va + size]
        require(len(hits) == 1, "ELF pointer")
        return hits[0]

    def number(key):
        require(len(fields.get(key, [])) == 1, "ELF dynamic field")
        return fields[key][0]

    length = number(10)
    table = pointer(number(5), length)

    def symbol(idx):
        require(0 <= idx < length, "ELF name offset")
        end = data.find(b"\0", table + idx, min(table + length, table + idx + 512))
        require(end > table + idx, "ELF name")
        return data[table + idx:end].decode("ascii")

    needed = sorted(symbol(i) for i in fields.get(1, ()))
    require(len(needed) == len(set(needed)) <= 64
            and all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", n) for n in needed), "DT_NEEDED")
    paths = [symbol(i) for key in (15, 29) for i in fields.get(key, ())]
    versions = {}
    if 0x6ffffffe in fields or 0x6fffffff in fields:
        addr, total = number(0x6ffffffe), number(0x6fffffff)
        require(0 < total <= 64, "ELF version table")
        for i in range(total):
            ver, count, filename, aux, nxt = struct.unpack_from("<HHIII", data, pointer(addr, 16))
            lib = symbol(filename)
            require(ver == 1 and 0 < count <= 256 and lib in needed and lib not in versions, "version library")
            items = []
            for j in range(count):
                _, _, _, name, step = struct.unpack_from("<IHHII", data, pointer(addr + aux, 16))
                items.append(symbol(name))
                require((j == count - 1) == (step == 0), "ELF auxiliary count")
                aux += step
            versions[lib] = sorted(items)
            require((i == total - 1) == (nxt == 0), "ELF version count")
            addr += nxt
    exports = []
    if 0x6ffffffc in fields or 0x6ffffffd in fields:
        addr, total = number(0x6ffffffc), number(0x6ffffffd)
        require(0 < total <= 512, "ELF version definitions")
        for i in range(total):
            ver, _, _, count, _, aux, nxt = struct.unpack_from("<HHHHIII", data, pointer(addr, 20))
            require(ver == 1 and 0 < count <= 256 and (i == total - 1) == (nxt == 0), "version definition")
            name, _ = struct.unpack_from("<II", data, pointer(addr + aux, 8))
            exports.append(symbol(name))
            addr += nxt
    return dict(sha256=digest(data), needed=needed, paths=paths, versions=versions, exports=exports,
                soname=symbol(number(14)) if 14 in fields else None)


PROVIDERS = {"libc6": ["ld-linux-x86-64.so.2", "libc.so.6", "libdl.so.2", "libm.so.6",
                       "libpthread.so.0", "libresolv.so.2"],
             "libgcc-s1": ["libgcc_s.so.1"], "libstdc++6": ["libstdc++.so.6"], "zlib1g": ["libz.so.1"]}


def read_debian():
    """Read just four authenticated W14 packages. No extraction or tool invocation."""
    locked = parse(read(DUAL / "meta1/locks2.json", 1 << 20, DEBIAN))
    installed = set(locked["plans"]["guest"]["packages"]) & set(locked["plans"]["pantheon"]["packages"])
    require(set(PROVIDERS) <= installed, "missing Debian provider")
    providers = {}
    for name, libraries in PROVIDERS.items():
        item = locked["packages"][name]
        group = "debian-security" if item["suite"] == "trixie-security" else "debian"
        path = WORK.parent / "mirror/full-a/mirror" / group / item["Filename"]
        data = read(path, 4 << 20, item["SHA256"])
        require(data.startswith(b"!<arch>\n") and len(data) == int(item["Size"])
                and item["Architecture"] == "amd64", "Debian package")
        ar = io.BytesIO(data[8:])
        aliases, files = {}, {}
        while header := ar.read(60):
            size = int(header[48:58])
            require(header.endswith(b"\x60\n") and 0 < size <= len(data), "ar bounds")
            blob = ar.read(size)
            ar.read(size % 2)
            if header[:16].strip() != b"data.tar.xz":
                continue
            with tarfile.open(mode="r|xz", fileobj=io.BytesIO(blob)) as archive:
                for member in archive:
                    filename = member.name.removeprefix("./usr/lib/x86_64-linux-gnu/")
                    if "/" in filename or not any(filename == lib or filename.startswith(lib + ".")
                                                   for lib in libraries):
                        continue
                    if member.issym():
                        require("/" not in member.linkname, "Debian alias")
                        aliases[filename] = member.linkname
                    elif member.isreg():
                        require(0 < member.size <= 4 << 20, "library bounds")
                        files[filename] = inspect_elf(archive.extractfile(member).read())
        for basename in libraries:
            lib = files[aliases.get(basename, basename)]
            require(lib["soname"] == basename, "Debian SONAME")
            providers[basename] = dict(lib, package=name, version=item["Version"], archive_sha256=item["SHA256"])
    return providers


def linkage(objects, debian):
    """Match DT_NEEDED and version namespaces to actual target bytes."""
    bundled = {e["soname"]: e for e in objects.values() if e["soname"]}
    require(len(bundled) == 14 and not bundled.keys() & debian.keys(), "bundled libraries")
    providers = dict(debian, **bundled)
    used, checks = set(), 0
    for path, obj in objects.items():
        if path.startswith("psycopg_binary.libs/"):
            require(obj["soname"] == path.split("/")[-1], "bundled filename")
            routes = ["$ORIGIN"]
        else:
            require(path.endswith(".cpython-313-x86_64-linux-gnu.so") and not obj["soname"],
                    "extension ABI")
            routes = ["$ORIGIN/../psycopg_binary.libs"]
        local = set(obj["needed"]) & bundled.keys()
        require(obj["paths"] == (routes if local else []), "dynamic search path")
        for library in obj["needed"]:
            require(library in providers, "unresolved dependency")
            versions = set(obj["versions"].get(library, ()))
            require(versions <= set(providers[library]["exports"]), "unresolved version namespace")
            checks += len(versions)
            used.add(library)
    require(used == set(providers), "unreferenced provider")
    return dict(version_checks=checks, extensions=len(objects) - len(bundled),
                bundled=sorted(bundled), system=sorted(debian))
