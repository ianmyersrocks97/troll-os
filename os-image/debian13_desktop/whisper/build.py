"""Build troll-listen (whisper.cpp, CPU only) offline from pinned source with the image's own pinned Debian 13 compiler.

  python3 build.py OUT_DIR     run in WSL as the normal user, no sudo. OUT_DIR gets troll-listen and LICENSE

No virtual PC: the compiler runs in a throwaway Debian 13 folder (the base system plus the packages of gpu-builder.lock.json) inside
its own user, mount and network namespace, so it has no network and changes nothing here. Nothing of it goes into the image.
The result must have the SHA-256 in pins.yaml ("whisper_linux"), so building it again proves the file in the image.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from common import BUILDER8, DEBS, RUNTIME, need, sha256_file

PIN = json.loads((HERE.parents[2] / "pins.yaml").read_bytes())["whisper_linux"]
LOCK = json.loads((HERE.parent / "gpu-builder.lock.json").read_bytes())
SKIP = ("linux-", "libssl-dev", "libelf-dev", "pahole", "libbpf1", "flex", "bison", "bc", "m4")   # only kernel modules need these
BASE = ("ggml.c", "ggml-alloc.c", "ggml-quants.c", "ggml.cpp", "ggml-backend.cpp", "ggml-backend-meta.cpp", "ggml-backend-reg.cpp",
        "ggml-backend-dl.cpp", "ggml-opt.cpp", "ggml-threading.cpp", "gguf.cpp")
CPU = ("ggml-cpu.c", "ggml-cpu.cpp", "quants.c", "repack.cpp", "hbm.cpp", "traits.cpp", "amx/amx.cpp", "amx/mmq.cpp", "tiled/tiled.cpp",
       "tiled/tiled-kernel.cpp", "binary-ops.cpp", "unary-ops.cpp", "vec.cpp", "ops.cpp", "llamafile/sgemm.cpp", "arch/x86/quants.c",
       "arch/x86/repack.cpp")
# x86-64-v3 (AVX2, FMA, F16C): PCs from about 2013 on. whisper_local.py looks before it starts it, and says so on an older one.
FLAGS = ("-O3 -DNDEBUG -march=x86-64-v3 -mtune=generic -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fPIE -pthread -D_GNU_SOURCE "
         "-DGGML_USE_CPU -DGGML_USE_CPU_REPACK -DGGML_USE_LLAMAFILE -DGGML_SCHED_MAX_COPIES=4 -ffile-prefix-map=/work=. "
         "-include ../gen/version.h -I../gen -Iinclude -Iggml/include -Iggml/src -Iggml/src/ggml-cpu").split()


def makefile():
    names = [f"ggml/src/{n}" for n in BASE] + [f"ggml/src/ggml-cpu/{n}" for n in CPU] + ["src/whisper.cpp", "src/aneforge/whisper-aneforge.cpp", "../troll-listen.cpp"]
    rules, objects = [], []
    for n in names:
        objects.append("../o/" + n.strip("./").replace("/", "_") + ".o")
        tool, std = ("gcc-14", "gnu11") if n.endswith(".c") else ("g++-14", "gnu++17")
        rules.append(f"{objects[-1]}: {n}\n\t{tool} -std={std} {' '.join(FLAGS)} -c $< -o $@\n")
    return (f"../troll-listen: {' '.join(objects)}\n\tg++-14 -pie -pthread -Wl,-z,relro,-z,now,--build-id=none -s -o $@ $^ -ldl -lm\n\n"
            + "\n".join(rules))


def base_system(root):
    """The files, folders and links of the pinned Debian 13 base. Devices are left out: a normal user cannot make them."""
    data, at = gzip.decompress((BUILDER8 / "root.cpio.gz").read_bytes()), 0
    need(sha256_file(BUILDER8 / "root.cpio.gz") == LOCK["pins"]["initramfs"], "the base system is not the pinned one")
    while True:
        need(data[at:at + 6] == b"070701", "unreadable base system")
        f = [int(data[at + 6 + 8 * i:at + 14 + 8 * i], 16) for i in range(13)]
        mode, size, length = f[1], f[6], f[11]
        name = data[at + 110:at + 109 + length].decode()
        start = at + 110 + length + (-(110 + length) % 4)
        body, at, path = data[start:start + size], start + size + (-size % 4), root / name
        if name == "TRAILER!!!":
            return
        need(not name.startswith("/") and ".." not in name.split("/"), "unsafe name in the base system")
        if stat.S_ISDIR(mode):
            path.mkdir(parents=True, exist_ok=True)
        elif stat.S_ISLNK(mode):
            path.symlink_to(body.decode())
        elif stat.S_ISREG(mode):
            path.write_bytes(body); path.chmod(mode & 0o777)


def build(out):
    need(os.getuid() != 0, "run this as the normal user")
    source = RUNTIME / "build" / PIN["archive"] if not os.environ.get("HX_WHISPER_SOURCE") else Path(os.environ["HX_WHISPER_SOURCE"])
    need(source.is_file() and source.stat().st_size == PIN["bytes"] and sha256_file(source) == PIN["sha256"], "whisper.cpp source is not the pinned one")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hx-whisper-", dir=Path.home()) as folder:
        root = Path(folder) / "root"
        (root / "work/o").mkdir(parents=True)
        base_system(root)
        for p in LOCK["tools"]:
            if p["name"].startswith(SKIP) and p["name"] != "linux-libc-dev":
                continue
            deb = next((d for d in (DEBS / Path(p["filename"]).name, RUNTIME / "build" / Path(p["filename"]).name) if d.is_file()), None)
            need(deb and sha256_file(deb) == p["sha256"], "missing or changed compiler package " + p["name"])
            subprocess.run(["dpkg-deb", "-x", str(deb), str(root)], check=True)
        with tarfile.open(source) as tar:
            tar.extractall(root / "work", filter="data", members=[m for m in tar if m.name.split("/", 1)[-1].startswith(
                ("include/", "ggml/include/", "ggml/src/gg", "ggml/CMakeLists.txt", "src/", "LICENSE"))])
        (root / "work" / PIN["archive"].removesuffix(".tar.gz")).rename(root / "work/src")
        shutil.copyfile(HERE / "troll-listen.cpp", root / "work/troll-listen.cpp")
        cmake = (root / "work/src/ggml/CMakeLists.txt").read_text("utf-8")
        version = ".".join(cmake.split(f"set(GGML_VERSION_{k} ")[1].split(")")[0] for k in ("MAJOR", "MINOR", "PATCH"))
        (root / "work/gen").mkdir()
        header = (root / "work/src/ggml/src/ggml-version.h.in").read_text("utf-8")
        header = header.replace("@GGML_VERSION@", version).replace("@GGML_BUILD_COMMIT@", PIN["revision"][:7])
        need("@" not in header, "the source has a version setting this build does not know")
        (root / "work/gen/ggml-version.h").write_text(header, "utf-8")
        (root / "work/gen/version.h").write_text(f'#define WHISPER_VERSION "{PIN["version"]}"\n', "utf-8")
        (root / "work/src/build.mk").write_text(makefile(), "utf-8")
        subprocess.run(["unshare", "--user", "--map-root-user", "--mount", "--net", "--pid", "--fork", "sh", "-c",
                        'touch "$0/dev/null" && mount --bind /dev/null "$0/dev/null" && exec chroot "$0" "$@"', str(root), "/usr/bin/env", "-i",
                        "PATH=/usr/bin:/bin", "LC_ALL=C", "SOURCE_DATE_EPOCH=1797292800", "TMPDIR=/work",
                        "make", "-C", "/work/src", "-f", "build.mk", "-j8", "--no-print-directory", "-s"], check=True, timeout=1800)
        shutil.copyfile(root / "work/troll-listen", out / "troll-listen")
        shutil.copyfile(root / "work/src/LICENSE", out / "LICENSE")
    got = {n: sha256_file(out / n) for n in ("troll-listen", "LICENSE")}
    print(json.dumps({"files": got, "bytes": (out / "troll-listen").stat().st_size, "as_pinned": all(PIN["files"].get(n) == d for n, d in got.items())}, indent=1))
    return 0 if all(PIN["files"].get(n) == d for n, d in got.items()) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(build(Path(sys.argv[1]).resolve()))
