"""Build the optional, unsigned NVIDIA open kernel modules in an offline QEMU guest.

Run as the unprivileged hexgenie user. The compiler has two file-backed drives and no NIC,
GPU passthrough, host mounts or hardware targets. No system driver or kernel is installed.
"""
from __future__ import annotations

import gzip
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import disk_builder as disk
import trixie_pins as apt
from common import (APT_LISTS, BUILDER8, DEBS, KERNEL, KEYRING, RUNTIME, WORK,
                    canonical, need, sha256_bytes, sha256_file)
from packages import DUAL

HERE = Path(__file__).resolve().parent
CACHE = RUNTIME
SECURITY = DUAL / "meta1"
LOCK = HERE / "gpu-builder.lock.json"
BUILD_ROOT = WORK.parent / "hx-focus19-compiler"
VERSION = "620.70.10"
SIGNER = "02182E60104FCDC26EAE1B8597A5D4CB8793F200"
NVIDIA = "https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/"
NAMES = ("nvidia", "nvidia-modeset", "nvidia-drm", "nvidia-uvm", "nvidia-peermem")
TOOLS = ["linux-headers-6.12.121+deb13-amd64","libelf-dev","libssl-dev","bc","flex","bison","xz-utils","pahole","diffutils","kmod","pkgconf","python3","make","gcc-14","g++-14","libc6-dev"]
SECURITY_NAMES = ["linux-headers-6.12.121+deb13-amd64","linux-headers-6.12.121+deb13-common","linux-kbuild-6.12.121+deb13","libc6-dev","libc-dev-bin","libssl-dev","libzstd-dev"]
PINS = {
    "Debian keyring": (KEYRING, "506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017"),
    "kernel": (BUILDER8 / "vmlinuz", "1d041a799fbe403db42d6f7f5b446bf8f8ae61266b7884690fab0d84dcb144b0"),
    "initramfs": (BUILDER8 / "root.cpio.gz", "9dd0a1e9154ecd0e943992a86ca0931289581fdc25a62b5101def028c3c66bce"),
    "trixie-security": (SECURITY / "trixie-security.InRelease", "1d3346b5c374be3f433e7f37d0723ee2972eae960b24ca051c7d34f8dcbf124d"),
    "trixie": (APT_LISTS / "InRelease", "bfacad4ca61899ce20d4a0d439f29339f66541561b67506364efb88e27dee870"),
    "NVIDIA Debian 13 key": (CACHE / "cuda-archive-keyring.gpg", "77f0992eb9dfa444422b86e9857599df03172b2b0f9cf58047bc49ff66034bbe"),
    "NVIDIA Debian 13": (CACHE / "nv-InRelease", "838bd1b0164b7cce4fc9eadc3fc26a2ffb536368661331037c2d76f25f58a98e"),
}


def signed_index(key: Path, release: Path, index: Path, name: str, nvidia=False):
    r = apt.run(["/usr/bin/gpgv", "--status-fd", "1", "--keyring", str(key), str(release)])
    found = sorted(set(re.findall(r"(?m)^\[GNUPG:\] VALIDSIG ([A-F0-9]{40})", r.stdout)))
    need(r.returncode == 0 and (found == [SIGNER] if nvidia else len(found) >= 2), "unexpected index signer")
    body = release.read_text("utf8").split("\n-----BEGIN PGP SIGNATURE-----")[0]
    if nvidia:
        need("\nOrigin: NVIDIA\n" in body and "\nArchitecture: x86_64\n" in body, "wrong NVIDIA archive")
    else:
        need("\nCodename: trixie-security\n" in body, "wrong security suite")
        expires = parsedate_to_datetime(body.split("\nValid-Until: ", 1)[1].splitlines()[0])
        need(datetime.now(timezone.utc) < expires, "builder security snapshot expired, refresh via approved pins")
    data = index.read_bytes()
    pat = r"(?m)^ +" + sha256_bytes(data) + " +" + str(len(data)) + " " + re.escape(name) + "$"
    need(re.search(pat, body.split("\nSHA256:\n", 1)[1]), "unexpected index digest")
    return data, found


def inputs():
    for label, (path, expected) in PINS.items():
        need(sha256_file(path) == expected, "wrong " + label)
    main_sigs, _, _, _, main = apt.verify_release()
    sec, sec_sigs = signed_index(KEYRING, SECURITY / "trixie-security.InRelease", SECURITY / "trixie-security.xz",
                                 "main/binary-amd64/Packages.xz")
    nv, nv_sigs = signed_index(CACHE / "cuda-archive-keyring.gpg", CACHE / "nv-InRelease",
                               CACHE / "nv-Packages.gz", "Packages.gz", True)
    matches = []
    for block in gzip.decompress(nv).decode().split("\n\n"):
        row = dict(re.findall(r"(?m)^([A-Za-z0-9-]+): (.*)$", block))
        if row.get("Package") == "nvidia-kernel-open-dkms" and row.get("Version") == VERSION + "-1":
            matches.append(row)
    need(len(matches) == 1 and matches[0]["Architecture"] == "amd64", "expected one open source package")
    item = matches[0]
    file = "nvidia-kernel-open-dkms_" + VERSION + "-1_amd64.deb"
    need(item["Filename"] == "./" + file and
         item["SHA256"] == "03eb780b920db6b731b87346a76f761c777fa379479145b35861e544f965083f", "wrong open source")
    source = dict(filename=file, size=int(item["Size"]), sha256=item["SHA256"], url=NVIDIA + file)
    rows = apt.parse_index(main)
    sec_rows = apt.parse_index(sec)
    rows.update({n: sec_rows[n] for n in SECURITY_NAMES})
    base = apt.base_versions()
    need("linux-image-" + KERNEL in base, "kernel missing from base")
    names, changed = apt.resolve(rows, base, sorted(TOOLS))
    need(not changed and set(SECURITY_NAMES) <= set(names), "toolchain would replace part of builder8")
    packages = []
    for n in names:
        row = rows[n]
        path = row["Filename"]
        prefix = "pool/updates/main/" if n in SECURITY_NAMES else "pool/main/"
        need(path.startswith(prefix) and re.fullmatch(r"[a-z0-9+./_~-]+\.deb", path) and ".." not in path, "tool path")
        base_url = "https://deb.debian.org/debian-security/" if n in SECURITY_NAMES else apt.MIRROR
        packages.append(dict(name=n, filename=path, size=int(row["Size"]), version=row["Version"],
                             url=base_url + path, sha256=row["SHA256"]))
    lock = dict(schema="hexgenie.gpu-builder.v1", kernel=KERNEL, version=VERSION, source=source,
                pins={k: v[1] for k, v in PINS.items()}, signers=[main_sigs, sec_sigs, nv_sigs], tools=packages)
    lock["lock_sha256"] = sha256_bytes(canonical(lock))
    return lock, (main, sec)


def materialise(vol: Path, lock: dict, indexes):
    def copy(row, target):
        name = Path(row['filename']).name
        for root in (DEBS, CACHE / "build"):
            src = root / name
            if src.is_file():
                shutil.copyfile(src, target)
                need(target.stat().st_size == row["size"] and sha256_file(target) == row["sha256"], "cache " + name)
                return
        raise ValueError("missing pinned input " + name)

    (vol / "debs").mkdir(parents=True)
    copy(lock["source"], vol / "open-source.deb")
    wanted = {r["name"]: r for r in lock["tools"]}
    for row in wanted.values():
        copy(row, vol / "debs" / apt.deb_name(row))
    kept = {}
    for data in indexes:
        for block in lzma.decompress(data).decode().split("\n\n"):
            n = block.partition("\n")[0].removeprefix("Package: ")
            if n in wanted and "\nSHA256: " + wanted[n]["sha256"] + "\n" in block + "\n":
                kept[n] = re.sub(r"(?m)^Filename: .*$", "Filename: debs/" + apt.deb_name(wanted[n]), block)
    need(kept.keys() == wanted.keys(), "incomplete builder repo")
    files = {"names.txt": "\n".join(sorted(kept)), "Packages": "\n\n".join(kept[n] for n in sorted(kept)),
             "KERNEL": KERNEL, "VERSION": VERSION}
    for n, text in files.items():
        (vol / n).write_text(text + "\n", encoding="utf8")

def build(lock, indexes):
    import tempfile

    disk.guard()
    need(json.loads(LOCK.read_bytes()) == lock, "toolchain lock drift")
    BUILD_ROOT.mkdir(exist_ok=True)
    need(BUILD_ROOT.resolve() == Path("/home/hexgenie/hx-focus19-compiler"), "unexpected build path")
    run = Path(tempfile.mkdtemp(prefix="run-", dir=BUILD_ROOT))
    print("compiler", run, flush=True)
    vol, image, out = run / "vol", run / "source.ext4", run / "result.ext4"
    serial = run / "console.log"
    materialise(vol, lock, indexes)
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-d", str(vol), str(image), "512M"], check=True)
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", str(out), "3072M"], check=True)
    script = (HERE / "guest/build_open_modules.sh").read_bytes()
    initrd = run / "initrd"
    with (BUILDER8 / "root.cpio.gz").open("rb") as src, initrd.open("xb") as f:
        shutil.copyfileobj(src, f)
        f.write(b"\0" * (-f.tell() % 512))
        f.write(disk.newc([("hx-gpu", 0o100755, script)]))
    argv = disk.qemu_base(serial, 6144) + [
        "-kernel", str(BUILDER8 / "vmlinuz"), "-initrd", str(initrd),
        "-append", "rdinit=/hx-gpu console=ttyS0,115200 panic=-1 loglevel=4",
        "-drive", f"file={image},format=raw,if=virtio,readonly=on",
        "-drive", f"file={out},format=raw,if=virtio,cache=unsafe"]
    rc, err, duration, console = disk.run_qemu(argv, serial, 2400)
    print(rc, err, duration, console[-1600:], flush=True)
    need(rc == 0 and "HX_GPU_OK:five-unsigned-not-loaded" in console and
         "HX_GPU_ERROR" not in console and "Kernel panic" not in console, "offline compilation failed")
    hashes = {}
    for n in (*[s + ".ko" for s in NAMES], "copyright"):
        dest = run / n
        subprocess.run(["/usr/sbin/debugfs", "-R", f"dump /out/{n} {dest}", str(out)], check=True, capture_output=True)
        digest = sha256_file(dest)
        need(re.search(r"(?m)^" + digest + "  " + re.escape(n) + r"$", console), "bad module export " + n)
        hashes[n] = digest
    meta = re.findall(r"(?m)^HX_GPU_MODULE:(\S+) (.*)$", console)
    need(sorted(n for n, _ in meta) == sorted(NAMES) and all(KERNEL in v for _, v in meta), "unexpected vermagic")
    warnings = {k.lower(): int(v) for k, v in re.findall(r"(?m)^HX_GPU_(WARNINGS|RETHUNK):(\d+)$", console)}
    need(set(warnings) == {"warnings", "rethunk"}, "missing compiler diagnostics")
    need(warnings["rethunk"] == 0, "unexpected unprotected returns in compiler diagnostics")
    result = dict(kernel=KERNEL, version=VERSION, compiled=True, installed=False, loaded=False, warnings=warnings,
                  secure_boot="NOT_RUN", device="NOT_RUN", wall_s=duration, argv=argv, module_info=dict(meta),
                  files=hashes, console_sha256=sha256_file(serial), script_sha256=sha256_bytes(script),
                  lock_sha256=lock["lock_sha256"])
    (run / "modules.json").write_bytes(canonical(result))
    for temp in (image, out, initrd):
        temp.unlink()
    shutil.rmtree(vol)
    print("VERIFIED", run / "modules.json", sha256_file(run / "modules.json"))


if __name__ == "__main__":
    if sys.argv[1:] not in (["build"], ["lock"], ["verify"]):
        raise SystemExit("gpu_builder.py {lock|verify|build}")
    lk, ix = inputs()
    if sys.argv[1] == "build":
        build(lk, ix)
    elif sys.argv[1] == "lock":
        with LOCK.open("x", encoding="utf8") as f:
            f.write(json.dumps(lk, sort_keys=True, indent=1) + "\n")
    else:
        need(lk == json.loads(LOCK.read_bytes()), "lock drift")
        print("OK", lk["lock_sha256"])
