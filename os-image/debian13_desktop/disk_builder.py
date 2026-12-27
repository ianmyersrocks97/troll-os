"""Build the Focus 6 bootable raw disk with a one-shot offline KVM builder VM (run in WSL as hexgenie).

  python3 disk_builder.py build            -> proof build (test overlay + journeys included; three-boot harness)
  python3 disk_builder.py build --product  -> product build (no test overlay / focus6_proof / focus6_journeys)
  (output: /home/hexgenie/hx-focus19-work/hexgenie-debian13.raw + artifacts.raw)

Host side is unprivileged: it only writes sparse files under WORK (native ext4 in the hexgenie WSL disk)
and a JSON summary under RUNTIME (D:). Partitioning, package configuration, grub-install and RAUC bundle
signing happen inside the builder VM (-nic none) booted from builder8 vmlinuz + root.cpio.gz in RAM.
"""
from __future__ import annotations

import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import payload_packager
import trixie_pins
import vendor_wheels
from common import BUILDER8, GUEST, REPORTS, RUNTIME, WORK, need, sha256_file

QROOT = Path("/home/hexgenie/hx-probe/root")
QEMU = QROOT / "usr/bin/qemu-system-x86_64"
QENV = {"LD_LIBRARY_PATH": f"{QROOT}/usr/lib/x86_64-linux-gnu:{QROOT}/lib/x86_64-linux-gnu", "PATH": "/usr/bin:/bin",
        "LANG": "C"}
QLIBS = ["-L", f"{QROOT}/usr/share/qemu", "-L", f"{QROOT}/usr/share/seabios", "-L", f"{QROOT}/usr/lib/ipxe/qemu"]
RAW = WORK / "hexgenie-debian13.raw"
ART = WORK / "artifacts.raw"
MIB = 1 << 20
ROOT_MIB = 6144
ESP_MIB = 256
STATE_MIB = 2048
MIN_STATE_MIB = 2048
MAX_STATE_MIB = 65536
DISK_MIB = 1 + 2 + 256 + 2 * ROOT_MIB + STATE_MIB + ESP_MIB + 3  # GPT, BIOS, BOOT, A/B, ESP, STATE, slack
C_FLOOR_GB = 15  # owner ruling 2026-12-21 (Ian): C: free-space floor for the OS image build is 15 GB, was 50


def validate_state_mib(state_mib: int) -> int:
    if isinstance(state_mib, bool) or not isinstance(state_mib, int):
        raise ValueError(f"state_mib must be an integer, got {state_mib!r}")
    if state_mib < MIN_STATE_MIB or state_mib > MAX_STATE_MIB:
        raise ValueError(f"state_mib {state_mib} out of allowed range [{MIN_STATE_MIB}, {MAX_STATE_MIB}]")
    return state_mib


def compute_disk_mib(state_mib: int = STATE_MIB) -> int:
    return 1 + 2 + 256 + 2 * ROOT_MIB + validate_state_mib(state_mib) + ESP_MIB + 3


def validate_virtual_state_grow_target(
    path: Path | str,
    partition_table: list[dict],
    *,
    allowed_root: Path | None = None,
) -> dict:
    """Validate that a STATE grow target is a virtual disk file with p5 HEXGENIE_STATE physically last.

    Refuses block devices, /dev/* paths, symlinks, wrong labels, or layouts where ESP follows STATE (A2).
    """
    raw = str(path)
    if raw.startswith("/dev/") or raw.lower().startswith("\\\\.\\physicaldrive"):
        raise PermissionError(f"A2: refusing physical/block device grow target: {raw}")
    target = Path(path)
    if target.is_symlink():
        raise PermissionError(f"refusing symlink grow target: {raw}")
    if allowed_root is not None:
        root = Path(allowed_root).resolve()
        if not target.resolve().is_relative_to(root):
            raise PermissionError(f"virtual disk target escapes allowed root {root}: {raw}")
    if not target.is_file():
        raise PermissionError(f"virtual disk target must be an existing regular file: {raw}")

    if not partition_table:
        raise ValueError("partition table is empty")
    state_parts = [p for p in partition_table if p.get("label") == "HEXGENIE_STATE"]
    if len(state_parts) != 1 or int(state_parts[0].get("number", -1)) != 5:
        raise ValueError("expected exactly one partition 5 labeled HEXGENIE_STATE")
    state_part = state_parts[0]
    esp_parts = [p for p in partition_table if p.get("label") == "HEXGENIE_ESP"]
    if len(esp_parts) != 1 or int(esp_parts[0].get("number", -1)) != 6:
        raise ValueError("expected exactly one partition 6 labeled HEXGENIE_ESP")
    esp_part = esp_parts[0]
    if int(state_part["start"]) <= int(esp_part["end"]):
        raise ValueError("HEXGENIE_STATE must be placed physically after HEXGENIE_ESP to grow safely")
    max_end = max(int(p["end"]) for p in partition_table)
    if int(state_part["end"]) != max_end:
        raise ValueError("HEXGENIE_STATE must be physically the last partition on the virtual disk")
    return {
        "ok": True,
        "path": str(target.resolve()),
        "partition": 5,
        "label": "HEXGENIE_STATE",
        "commands": [
            ["sgdisk", "-e", str(target.resolve())],
            ["sgdisk", "-d", "5", "-n", f"5:{state_part['start']}:0", "-t", "5:8300", "-c", "5:HEXGENIE_STATE", str(target.resolve())],
        ],
    }


def c_free_gb() -> float:
    st = os.statvfs("/mnt/c")
    return st.f_bavail * st.f_frsize / 1e9


def guard():
    need(os.name == "posix" and os.getuid() != 0, "run unprivileged inside WSL hexgenie")
    need(str(WORK).startswith("/home/hexgenie/") and str(RUNTIME).startswith("/mnt/d/"), "work/evidence roots")
    need(WORK.resolve() == WORK and REPORTS.resolve() == REPORTS, "linked build or evidence directory")
    need(c_free_gb() >= C_FLOOR_GB, f"C: free below {C_FLOOR_GB} GB")
    need(os.access("/dev/kvm", os.R_OK | os.W_OK), "no /dev/kvm")


def qemu_base(serial: Path, mem: int) -> list[str]:
    return [str(QEMU), "-no-user-config", "-nodefaults", "-no-reboot", "-machine", "pc,accel=kvm,usb=off",
            "-cpu", "host", "-smp", "4", "-m", str(mem), "-display", "none", "-monitor", "none", "-nic", "none",
            "-serial", f"file:{serial}",
            "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny", *QLIBS]


def run_qemu(argv, serial: Path, timeout: int):
    serial.unlink(missing_ok=True)
    t0 = time.monotonic()
    try:
        p = subprocess.run(argv, env=QENV, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        rc, err = p.returncode, p.stderr.decode("utf-8", "replace")[-2000:]
    except subprocess.TimeoutExpired:
        rc, err = "timeout", ""
    return rc, err, round(time.monotonic() - t0, 1), serial.read_text("utf-8", "replace") if serial.exists() else ""


def marker(text: str, prefix: str):
    for line in reversed(text.splitlines()):
        i = line.find(prefix)
        if i >= 0:
            try:
                return json.loads(line[i + len(prefix):].strip())
            except ValueError:
                continue
    return None


def newc(entries: list[tuple[str, int, bytes]]) -> bytes:
    out = bytearray()

    def rec(ino, name, mode, data):
        nb = name.encode() + b"\0"
        hdr = "070701" + "".join(f"{v:08X}" for v in (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nb), 0))
        out.extend(hdr.encode() + nb)
        out.extend(b"\0" * ((4 - (110 + len(nb)) % 4) % 4))
        out.extend(data)
        out.extend(b"\0" * ((4 - len(data) % 4) % 4))
    for i, (name, mode, data) in enumerate(entries, 1):
        rec(i, name, mode, data)
    rec(0, "TRAILER!!!", 0, b"")
    return bytes(out)


def certs(dst: Path):
    dst.mkdir(parents=True, exist_ok=True)
    for name, cn in (("dev", "HexGenie Focus6 dev-test signing (ephemeral)"), ("wrong", "Untrusted wrong-key signer")):
        subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-days", "30", "-subj", f"/O=HexGenie test/CN={cn}",
                        "-keyout", str(dst / f"{name}.key.pem"), "-out", str(dst / f"{name}.cert.pem")],
                       check=True, capture_output=True)
        os.chmod(dst / f"{name}.key.pem", 0o600)
    return {n: sha256_file(dst / f"{n}.cert.pem") for n in ("dev", "wrong")}


def write_repo_index(lock: dict, vol: Path) -> None:
    """Flat apt repo (vol/Packages) holding exactly the locked rows of the gpgv-verified trixie index."""
    trixie_pins.check_lock(lock)
    signers, _, components, main, fw = trixie_pins.verified_indexes()
    need(signers == lock["gpg_signers"] and components == lock["components"], "archive pin mismatch")
    want = {p["name"]: p for p in lock["packages"]}
    blocks = []
    seen = set()
    for component, blob in (("main", main), ("non-free-firmware", fw)):
        for block in lzma.decompress(blob).decode("utf-8").split("\n\n"):
            name = block.partition("\n")[0].removeprefix("Package: ")
            if not block.startswith("Package: ") or name not in want:
                continue
            row = want[name]
            need(name not in seen and row["component"] == component, "unexpected package source " + name)
            fields = dict(re.findall(r"(?m)^(Filename|Version|Architecture|SHA256|Size): (.+)$", block))
            need(fields == {"Filename": row["filename"], "Version": row["version"], "Architecture": row["arch"],
                            "SHA256": row["sha256"], "Size": str(row["size"])}, "index/lock drift " + name)
            blocks.append(re.sub(r"(?m)^Filename: .*$", "Filename: debs/" + trixie_pins.deb_name(row), block))
            seen.add(name)
    need(seen == want.keys(), "repo index incomplete")
    (vol / "Packages").write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    (vol / "names.txt").write_text("\n".join(sorted(want)) + "\n", encoding="ascii")


def build(product: bool = False, state_mib: int = STATE_MIB):
    from common import check_build_slot
    check_build_slot()
    need(not product or not os.environ.get("HX_LOCAL_TOOLS"), "private test image only, no --product")
    if os.environ.get("HX_LOCAL_TOOLS"):
        # The owner's exception is for the isolated D: test image only. WORK
        # is the existing dedicated D: WSL distribution's private scratch.
        allowed = Path("/mnt/d")
        extras = Path(os.environ.get("HX_LOCAL_DEBS", ""))
        need(extras.is_absolute() and extras.resolve() == extras and extras.is_relative_to(allowed),
             "private speech packages must stay on D:")
    guard()
    state_mib = validate_state_mib(state_mib)
    disk_mib = compute_disk_mib(state_mib)
    include_test_overlay = not product
    lock = trixie_pins.image_lock(verify_signed=True)
    trixie_pins.verify_cache(lock)
    vlock = json.loads(vendor_wheels.VLOCK.read_text("utf-8"))
    vendor_wheels.check(vlock)
    # A named build is always fresh, so a retry cannot replace a working raw disk.
    isolated = bool(os.environ.get("HX_BUILD_SLOT"))
    need(isolated or lock["lock_sha256"] != trixie_pins.LOCAL_LOCK_SHA,
         "use a fresh HX_BUILD_SLOT to keep the reviewed local image separate")
    if isolated:
        need(not WORK.exists() and not REPORTS.exists(), "choose a fresh HX_BUILD_SLOT for this build")
    WORK.mkdir(parents=True, exist_ok=not isolated)
    REPORTS.mkdir(parents=True, exist_ok=not isolated)
    vol = WORK / "vol"
    shutil.rmtree(vol, ignore_errors=True)
    (vol / "debs").mkdir(parents=True)
    for p in lock["packages"]:
        staged = vol / "debs" / trixie_pins.deb_name(p)
        shutil.copyfile(trixie_pins.package_path(p), staged)
        need(not staged.is_symlink() and staged.is_file() and staged.resolve() == staged
             and staged.stat().st_size == p["size"] and sha256_file(staged) == p["sha256"], "staged archive drift")
        if p["name"] in trixie_pins.LOCAL_EXTRA:
            import image_audit
            image_audit.local_notice(p["name"], image_audit.deb_copyright(staged))
    write_repo_index(lock, vol)
    (vol / "state_mib.txt").write_text(f"{state_mib}\n", encoding="ascii")
    payload = payload_packager.write_tar(payload_packager.entries(test=include_test_overlay), vol / "payload.tar")
    shutil.copyfile(BUILDER8 / "root.cpio.gz", vol / "root.cpio.gz")
    cert_sha = certs(vol / "certs")
    vol_img = WORK / "payload.ext4"
    vol_img.unlink(missing_ok=True)
    size_mib = int(sum(f.stat().st_size for f in vol.rglob("*") if f.is_file()) / MIB * 1.15) + 64
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-L", "HX_PAYLOAD", "-d", str(vol), str(vol_img), f"{size_mib}M"],
                   check=True)
    for path, mib, label in ((RAW, disk_mib, None), (ART, 10240, "HX_ARTIFACTS")):
        path.unlink(missing_ok=True)
        with open(path, "wb") as f:
            f.truncate(mib * MIB)
        if label:
            subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-L", label, str(path)], check=True)
    initrd = WORK / "builder-initrd.img"
    with open(initrd, "wb") as out, open(vol / "root.cpio.gz", "rb") as base:
        shutil.copyfileobj(base, out)
        out.write(b"\0" * (-out.tell() % 512))  # the kernel reads a following newc cpio only at 4-byte alignment
        out.write(newc([("hx-init", 0o100755, (GUEST / "builder.sh").read_bytes())]))
    serial = WORK / "build-console.log"
    argv = qemu_base(serial, 6144) + [
        "-kernel", str(BUILDER8 / "vmlinuz"), "-initrd", str(initrd),
        "-append", "rdinit=/hx-init console=ttyS0,115200 panic=-1 loglevel=4",
        "-drive", f"file={RAW},format=raw,if=virtio,cache=unsafe",
        "-drive", f"file={vol_img},format=raw,if=virtio,readonly=on",
        "-drive", f"file={ART},format=raw,if=virtio,cache=unsafe"]
    rc, err, wall, console = run_qemu(argv, serial, 5400)
    result = marker(console, "HX_BUILD:")
    steps = [l.split("HX_BUILD_STEP:", 1)[1].strip() for l in console.splitlines() if "HX_BUILD_STEP:" in l]
    summary = dict(schema="hexgenie.focus6.build.v1", build_mode="product" if product else "proof",
                   include_test_overlay=include_test_overlay, qemu_rc=rc, qemu_stderr=err, wall_s=wall, steps=steps,
                   guest=result, failure=marker(console, "HX_BUILD_FAIL:"), payload=payload, certs_sha256=cert_sha,
                   lock_sha256=lock["lock_sha256"], vendor_lock_sha256=vlock["lock_sha256"],
                   raw=str(RAW), raw_apparent_mib=disk_mib, state_mib=state_mib,
                   console_sha256=sha256_file(serial) if serial.exists() else None,
                   argv=argv, c_free_gb_after=round(c_free_gb(), 1))
    summary["pass"] = bool(result and result.get("pass") and rc == 0)
    if summary["pass"]:
        summary["raw_sha256"] = sha256_file(RAW)
    (WORK / "build-result.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    shutil.copyfile(WORK / "build-result.json", REPORTS / "focus6-build-result.json")
    shutil.rmtree(vol, ignore_errors=True)  # dev private keys never leave the disposable volume image
    if summary["pass"]:
        vol_img.unlink(missing_ok=True)
    print(json.dumps({k: summary[k] for k in ("pass", "qemu_rc", "wall_s", "steps", "guest", "failure")}))
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Build the Debian 13 virtual raw disk.")
    ap.add_argument("cmd", choices=["build"])
    ap.add_argument("--product", action="store_true")
    ap.add_argument("--state-mib", type=int, default=STATE_MIB)
    ns = ap.parse_args()
    sys.exit(build(product=ns.product, state_mib=validate_state_mib(ns.state_mib)))
