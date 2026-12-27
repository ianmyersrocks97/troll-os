"""Build and test the real-PC Troll OS disk in WSL. Only writes ordinary files under ~/hx-real-os.

  python3 build.py build [--proof]   # --proof adds a test login and self-report; never put that one on a PC
  python3 build.py boot              # start the proof disk twice as a UEFI PC with an NVMe drive and a network
"""
from __future__ import annotations

import gzip
import json
import lzma
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import disk_builder as disk
import kvm_runner
import payload_packager
import pins
from common import BUILDER8, RUNTIME, need, sha256_file

WORK = pins.WORK
RAW = WORK / "troll-os.raw"
ROOT_MIB, STATE_MIB = 30720, 20480
MODULES = Path("/home/hexgenie/hx-focus19-compiler/run-p8qdzskn")


def repo_index(lock, vol):
    want = {(p["name"], p["version"], p["sha256"]): p for p in lock["packages"]}
    blocks = {}
    texts = [lzma.decompress(b).decode() for b in (*pins.apt.verified_indexes()[3:], (pins.LISTS / "security-Packages.xz").read_bytes())]
    texts.append(gzip.decompress((RUNTIME / "nv-Packages.gz").read_bytes()).decode())
    for block in "\n\n".join(texts).split("\n\n"):
        f = dict(re.findall(r"(?m)^(Package|Version|SHA256): (.+)$", block))
        key = (f.get("Package"), f.get("Version"), f.get("SHA256"))
        if key in want and key not in blocks:
            blocks[key] = re.sub(r"(?m)^Filename: .*$", "Filename: debs/" + want[key]["url"].rsplit("/", 1)[1], block.strip())
    need(blocks.keys() == want.keys(), "package list incomplete")
    (vol / "Packages").write_text("\n\n".join(blocks.values()) + "\n", encoding="utf8")
    (vol / "names.txt").write_text("\n".join(p["name"] for p in lock["packages"]) + "\n")


def tree(root):
    def data(p):
        raw = p.read_bytes()
        return raw if p.suffix == ".png" else raw.replace(b"\r\n", b"\n")
    return {p.relative_to(root).as_posix(): (data(p), "real-os") for p in root.rglob("*") if p.is_file()}


def build(proof):
    disk.guard()
    lock = pins.load()
    pins.verify(lock)
    vol = WORK / "vol"
    shutil.rmtree(vol, ignore_errors=True)
    (vol / "debs").mkdir(parents=True)
    for p in lock["packages"]:
        shutil.copyfile(pins.path_of(p), vol / "debs" / p["url"].rsplit("/", 1)[1])
    repo_index(lock, vol)
    rows = payload_packager.entries()
    rows.update(tree(HERE / "overlay"))
    if proof:
        rows.update(tree(HERE / "proof"))
        (vol / "proof").touch()
    payload_packager.write_tar(rows, vol / "payload.tar")
    shutil.copyfile(BUILDER8 / "root.cpio.gz", vol / "root.cpio.gz")
    disk.certs(vol / "certs")
    (vol / "sizes").write_text(f"{ROOT_MIB} {STATE_MIB}\n")
    (vol / "nvidia").mkdir()
    made = json.loads((MODULES / "modules.json").read_bytes())
    need(made["version"] == lock["nvidia"], "driver and libraries differ in version")
    for name, digest in made["files"].items():
        need(sha256_file(MODULES / name) == digest, "driver module changed: " + name)
        shutil.copyfile(MODULES / name, vol / "nvidia" / name)
    (vol / "nvidia/VERSION").write_text(made["version"])
    img = WORK / "payload.ext4"
    img.unlink(missing_ok=True)
    mib = int(sum(f.stat().st_size for f in vol.rglob("*") if f.is_file()) / disk.MIB * 1.12) + 64
    subprocess.run(["/usr/sbin/mkfs.ext4", "-q", "-F", "-d", str(vol), str(img), f"{mib}M"], check=True)
    initrd = WORK / "initrd"
    with initrd.open("wb") as out:
        out.write((BUILDER8 / "root.cpio.gz").read_bytes())
        out.write(b"\0" * (-out.tell() % 512))
        out.write(disk.newc([("hx-init", 0o100755, (HERE / "builder.sh").read_bytes().replace(b"\r\n", b"\n"))]))
    shutil.rmtree(vol)
    RAW.unlink(missing_ok=True)
    with RAW.open("wb") as f:
        f.truncate((2 * ROOT_MIB + STATE_MIB + 1040) * disk.MIB)
    serial = WORK / "build.log"
    rc, err, wall, log = disk.run_qemu(disk.qemu_base(serial, 8192) + [
        "-kernel", str(BUILDER8 / "vmlinuz"), "-initrd", str(initrd), "-append", "rdinit=/hx-init console=ttyS0,115200 panic=-1 loglevel=4",
        "-drive", f"file={RAW},format=raw,if=virtio,cache=unsafe,discard=unmap",
        "-drive", f"file={img},format=raw,if=virtio,readonly=on"], serial, 5400)
    img.unlink(); initrd.unlink()
    res = disk.marker(log, "HX_BUILD:")
    ok = bool(res and res["pass"] and not res["not_installed"] and rc == 0)
    print(json.dumps(dict(ok=ok, proof=proof, wall=wall, result=res, fail=disk.marker(log, "HX_BUILD_FAIL:"), err=err,
                          disk_gb=round(RAW.stat().st_blocks * 512 / 1e9, 1))))
    if not ok:
        print(log[-3000:])
    return 0 if ok else 1


def qmp(sock, *cmds):
    s = socket.socket(socket.AF_UNIX); s.settimeout(15); s.connect(str(sock)); f = s.makefile("rw")
    f.readline()
    for c in ({"execute": "qmp_capabilities"}, *cmds):
        f.write(json.dumps(c) + "\n"); f.flush(); f.readline()
    s.close()


def colours(ppm):
    """How many different colours a screenshot holds. A black or blank screen has one or two."""
    if not ppm.exists():
        return 0
    raw = ppm.read_bytes()[15:]
    return len({raw[i:i + 3] for i in range(0, len(raw) // 3 * 3, 3 * 7)})


def keys(line):
    """'meta_l+home a b' as QEMU key presses, in order."""
    return [{"execute": "send-key", "arguments": {"keys": [{"type": "qcode", "data": k} for k in chord.split("+")]}}
            for chord in line.split()]


def home_checks(d):
    """Trollie as the home screen, judged from one start's facts. A missing fact is a failure."""
    h = d.get("home") or {}
    uid, net, token = h.get("uid"), h.get("net") or {}, h.get("token") or {}
    trollie, settings, screen = "troll-home.desktop", "org.gnome.Settings.desktop", h.get("screen")

    def front(name, app):
        rows = [w for w in h.get(name) or [] if w.get("has-focus") and not w.get("is-hidden")]
        return bool(rows) and all(w.get("app-id") == app for w in rows)

    def full(name):
        return front(name, trollie) and bool(screen) and any(
            w.get("app-id") == trollie and [w.get("width"), w.get("height")] == screen for w in h[name])

    procs, page = net.get("procs") or [], h.get("page") or {}
    opened, back = h.get("open") or {}, h.get("after_kill") or {}
    loop, look = h.get("crash_loop") or {}, h.get("look") or {}
    return {
        "trollie_full_screen": full("windows"),
        "trollie_is_the_person": bool(procs) and bool(uid) and all(p.get("uid") == uid for p in procs)
        and any("WebKitWebProces" in p.get("comm", "") for p in procs),
        "trollie_ready_from_core": page.get("room") == "true" and page.get("frames", 0) > 0
        and page.get("ok") is True and page.get("live") is True and str(page.get("uri")).endswith("/HomeRoom.html"),
        "trollie_has_no_network": bool(procs) and all(p.get("net") == ["lo"] for p in procs)
        and net.get("web", 0) not in (0, None) and net.get("bus_hidden") is True,
        "token_only_for_the_person": token.get("person") == 0 and token.get("other") not in (0, None)
        and token.get("other_socket") not in (0, None) and token.get("named") == [f"user:{uid}:r--"],
        "app_opens_by_id": opened.get("listed") == [] and opened.get("reply") == {"ok": True}
        and front("windows_app", settings),
        "only_installed_apps_open": len(opened.get("refused") or []) == 4
        and all(r == {"ok": False, "error": "not_installed"} for r in opened["refused"]),
        "key_returns_to_trollie": full("windows_key"),
        "app_opens_from_trollies_menu": front("windows_menu", settings),
        "trollie_comes_back": bool(back.get("old")) and bool(back.get("new")) and back["old"] != back["new"]
        and back.get("live") is True and full("windows_back"),
        "crash_loop_leaves_desktop": loop.get("state") == "failed" and loop.get("notice") == "success"
        and bool(loop.get("shell")) and loop.get("shell") == h.get("shell") and loop.get("windows") == []
        and full("windows_again"),
        "troll_os_look": look.get("name") == "Troll OS" and look.get("id") == "debian"
        and "troll-os/wallpaper.png" in str(look.get("wallpaper")) and look.get("idle") == "uint32 900"
        and look.get("lock") == "true",
    }


def boot():
    os.environ.setdefault("HX_BUILD_SLOT", "")
    kvm_runner.WORK = WORK
    fw = kvm_runner.firmware_files()
    other = WORK / "other-drive.raw"
    other.write_bytes(b"pretend Windows drive" + os.urandom(1 << 20)); before = sha256_file(other)
    base = [a for a in disk.qemu_base(WORK / "x", 6144)]
    i = base.index("-nic"); base[i:i + 2] = []
    base[base.index("-machine") + 1] = "q35,accel=kvm"
    runs = []
    for n in (1, 2):
        serial, mon = WORK / f"boot{n}.log", WORK / f"qmp{n}"
        mon.unlink(missing_ok=True); serial.unlink(missing_ok=True); (WORK / f"screen{n}.ppm").unlink(missing_ok=True)
        argv = list(base); argv[argv.index("-serial") + 1] = f"file:{serial}"
        argv += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={WORK}/OVMF_CODE_4M.fd",
                 "-drive", f"if=pflash,format=raw,unit=1,file={WORK}/OVMF_VARS_4M.fd",
                 # the other drive comes FIRST, so "first disk" assumptions fail this test
                 "-drive", f"file={other},format=raw,if=none,id=win", "-device", "ide-hd,drive=win",
                 "-drive", f"file={RAW},format=raw,if=none,id=os,cache=unsafe,discard=unmap", "-device", "nvme,drive=os,serial=TROLL1,bootindex=0",
                 "-device", "VGA,xres=1280,yres=800,edid=on", "-device", "qemu-xhci", "-device", "usb-kbd", "-device", "usb-tablet",
                 "-netdev", "user,id=n", "-device", "e1000,netdev=n,romfile=", "-qmp", f"unix:{mon},server=on,wait=off"]
        t = time.monotonic()
        p = subprocess.Popen(argv, env=disk.QENV, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=(WORK / "qemu.err").open("w"))
        shot, shot_at, picture_after, pressed = False, 0, None, 0
        while p.poll() is None and time.monotonic() - t < 1500:
            time.sleep(3)
            log = serial.read_text("utf8", "replace") if serial.exists() else ""
            asked = re.findall(r"(?m)^HX_TROLL_KEY:([a-z0-9_+ ]+)\r?$", log)
            for line in asked[pressed:]:
                for press in keys(line):
                    qmp(mon, press); time.sleep(0.4)
            pressed = len(asked)
            if "HX_TROLL_PROOF:" in log and not shot:
                shot_at = shot_at or time.monotonic()
                qmp(mon, {"execute": "screendump", "arguments": {"filename": str(WORK / f"screen{n}.ppm")}})
                time.sleep(1)
                if colours(WORK / f"screen{n}.ppm") > 50:
                    shot, picture_after = True, round(time.monotonic() - t)
                elif time.monotonic() - shot_at > 80:
                    shot = True
        timed_out = p.poll() is None
        if timed_out:
            qmp(mon, {"execute": "screendump", "arguments": {"filename": str(WORK / f"screen{n}.ppm")}}); time.sleep(1); p.kill()
        p.wait()
        log = serial.read_text("utf8", "replace")
        runs.append(dict(seconds=round(time.monotonic() - t), timed_out=timed_out, picture_after=picture_after, colours=colours(WORK / f"screen{n}.ppm"), health=disk.marker(log, "HX_TROLL_HEALTH:"), proof=disk.marker(log, "HX_TROLL_PROOF:")))
    P = [r["proof"] or {} for r in runs]
    val = lambda d, k: (d.get(k) or [None, ""])
    checks = {
        "healthy_twice": all((r["health"] or {}).get("pass") for r in runs) and not any(r["timed_out"] for r in runs),
        "internet": all(val(d, "web") == [0, "200"] for d in P),
        "ai_core_has_no_internet": all(val(d, "core_web")[0] not in (0, None) for d in P),
        "desktop": all("gnome-shell" in val(d, "shell")[1] for d in P),
        "picture_on_screen": all(r["colours"] > 50 for r in runs),
        "nvme": all("nvme0n1p3 nvme HEXGENIE_ROOT_A" in val(d, "disk")[1] for d in P),
        "system_read_only": all("Read-only" in val(d, "root_write")[1] for d in P),
        "files_kept": P[0].get("kept_from_last_start") is False and P[1].get("kept_from_last_start") is True,
        "other_drive_unchanged": sha256_file(other) == before,
        "nothing_failed": all(val(d, "failed") == [0, ""] for d in P),
        "nothing_turned_itself_on": all(val(d, "extra_services") == [0, ""] for d in P),
        "network_firmware": all("8125" in val(d, "firmware")[1] and "7961" in val(d, "firmware")[1] for d in P),
        **{k: all(home_checks(d)[k] for d in P) for k in home_checks({})},
        "nvidia_files_match": all(val(d, "nvidia_files") == [0, "620.70.10\n620.70.10"] for d in P),
    }
    (WORK / "boot-result.json").write_text(json.dumps(dict(checks=checks, runs=runs, firmware=fw, graphics_card="NOT_RUN: no card in a VM"), indent=1))
    print(json.dumps(checks, indent=1)); print(json.dumps(runs, indent=1)[:14000])
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        sys.exit(build("--proof" in sys.argv))
    if sys.argv[1:] == ["boot"]:
        sys.exit(boot())
    raise SystemExit(__doc__)
