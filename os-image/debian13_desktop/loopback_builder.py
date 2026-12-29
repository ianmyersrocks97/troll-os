"""Build the OBS virtual camera module (v4l2loopback) offline, after gpu_builder.py, for exactly the same kernel.

  python3 loopback_builder.py <gpu_builder run folder, e.g. /home/hexgenie/hx-focus19-compiler/run-XXXX>

Writes a new run folder holding the NVIDIA modules of that run plus v4l2loopback.ko and one modules.json for all.
Then point MODULES in real_os/build.py at it, put its modules.json SHA-256 into INPUTS in real_os/pins.py, and run
pins.py lock. builder.sh already copies every module in that list into the image. Unsigned, like NVIDIA's.
Run as the unprivileged hexgenie user: two file-backed drives, no network, no host mounts, nothing is loaded.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import disk_builder as disk
import gpu_builder as gpu
from common import BUILDER8, KERNEL, canonical, need, sha256_file

HERE = Path(__file__).resolve().parent
# From Debian trixie's signed list (main), checked 2026-12-28. GPL-2.0.
NAME = "v4l2loopback-dkms_0.15.0-2_all.deb"
URL = "https://deb.debian.org/debian/pool/main/v/v4l2loopback/" + NAME
SIZE, SHA256 = 54220, "d9b768037e28852070d31af3376d90c8b448f9807de29d664587082bb7784cd4"


def source():
    path = gpu.CACHE / "build" / NAME
    if not path.is_file():
        with urllib.request.urlopen(URL, timeout=60) as r:
            data = r.read(SIZE + 1)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    need(path.stat().st_size == SIZE and sha256_file(path) == SHA256, "wrong v4l2loopback source")
    return path


def build(nvidia: Path):
    made = json.loads((nvidia / "modules.json").read_bytes())
    need(made["kernel"] == KERNEL, "that run was built for another kernel")
    for name, digest in made["files"].items():
        need(sha256_file(nvidia / name) == digest, "driver module changed: " + name)
    lock, indexes = gpu.inputs()
    deb = source()
    disk.guard()
    need(gpu.BUILD_ROOT.resolve() == Path("/home/hexgenie/hx-focus19-compiler"), "unexpected build path")
    run = Path(tempfile.mkdtemp(prefix="run-", dir=gpu.BUILD_ROOT))
    vol, image, out, serial = run / "vol", run / "source.ext4", run / "result.ext4", run / "console.log"
    gpu.materialise(vol, lock, indexes)
    (vol / "open-source.deb").unlink()
    shutil.copyfile(deb, vol / "loopback.deb")
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-d", str(vol), str(image), "512M"], check=True)
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", str(out), "1024M"], check=True)
    initrd = run / "initrd"
    with (BUILDER8 / "root.cpio.gz").open("rb") as src, initrd.open("xb") as f:
        shutil.copyfileobj(src, f)
        f.write(b"\0" * (-f.tell() % 512))
        f.write(disk.newc([("hx-v4l", 0o100755, (HERE / "guest/build_v4l2loopback.sh").read_bytes().replace(b"\r\n", b"\n"))]))
    rc, err, duration, console = disk.run_qemu(disk.qemu_base(serial, 6144) + [
        "-kernel", str(BUILDER8 / "vmlinuz"), "-initrd", str(initrd),
        "-append", "rdinit=/hx-v4l console=ttyS0,115200 panic=-1 loglevel=4",
        "-drive", f"file={image},format=raw,if=virtio,readonly=on",
        "-drive", f"file={out},format=raw,if=virtio,cache=unsafe"], serial, 1800)
    print(rc, err, duration, console[-1600:], flush=True)
    need(rc == 0 and "HX_V4L_OK:unsigned-not-loaded" in console and "HX_V4L_ERROR" not in console
         and "Kernel panic" not in console, "offline compilation failed")
    for n in ("v4l2loopback.ko", "copyright"):
        dest = run / ("v4l2loopback.copyright" if n == "copyright" else n)
        subprocess.run(["/usr/sbin/debugfs", "-R", f"dump /out/{n} {dest}", str(out)], check=True, capture_output=True)
        digest = sha256_file(dest)
        need(re.search(r"(?m)^" + digest + "  " + re.escape(n) + r"$", console), "bad module export " + n)
        made["files"][dest.name] = digest
    for name in set(made["files"]) - {"v4l2loopback.ko", "v4l2loopback.copyright"}:
        shutil.copyfile(nvidia / name, run / name)
    made["loopback"] = dict(source=SHA256, wall_s=duration, console_sha256=sha256_file(serial))
    (run / "modules.json").write_bytes(canonical(made))
    for temp in (image, out, initrd):
        temp.unlink()
    shutil.rmtree(vol)
    print("VERIFIED", run / "modules.json", sha256_file(run / "modules.json"))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]))
