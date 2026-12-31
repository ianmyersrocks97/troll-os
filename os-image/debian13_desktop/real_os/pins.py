"""Pin the real-PC image: the sealed desktop's packages plus GNOME, network firmware and NVIDIA.

  python3 pins.py refresh   # fetch the current signed Debian security list
  python3 pins.py lock      # verify every signed list, resolve, write real-os.lock.json
  python3 pins.py fetch     # download the pinned files, SHA-256 checked
  python3 pins.py verify

The owner approved these additions on 2026-12-27. The sealed image's own lock is not changed.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import trixie_pins as apt
from common import DEBS, KEYRING, MIRROR, RUNTIME, canonical, need, sha256_bytes, sha256_file

LOCK = HERE / "real-os.lock.json"
WORK = Path("/home/hexgenie/hx-real-os")
CACHE = WORK / "debs"
LISTS = RUNTIME.parent / "real-os-lists"
SECURITY = "https://deb.debian.org/debian-security/"
NVIDIA = "https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/"
NV_VERSION = "620.70.10"
NV_SIGNER = "02182E60104FCDC26EAE1B8597A5D4CB8793F200"
NV_PINS = {"cuda-archive-keyring.gpg": "77f0992eb9dfa444422b86e9857599df03172b2b0f9cf58047bc49ff66034bbe",
           "nv-InRelease": "838bd1b0164b7cce4fc9eadc3fc26a2ffb536368661331037c2d76f25f58a98e"}
# What is made elsewhere and used by build.py: the builder's kernel, the base system, the list of driver modules, the page
# Trollie opens, and the commit of the hive-ai repository. The Home Room has its own pin (spatial/kiosk-room.pin.json).
INPUTS = {
    "vmlinuz": "1d041a799fbe403db42d6f7f5b446bf8f8ae61266b7884690fab0d84dcb144b0",
    "root.cpio.gz": "9dd0a1e9154ecd0e943992a86ca0931289581fdc25a62b5101def028c3c66bce",
    "modules.json": "62bc50fafebfb579d3df2fd564d0761ec607f6174a4993b67e05ae0713688919",
    "HexGenieOS.html": "45a94233c3965ff21205015a59b7a1493d7aaa04ef17f74c673a0277e358676c",
    "hive-ai": "16bc2d952a75c4a9b5195ddef32c998355a75b88",
}
FIRMWARE = ("firmware-sof-signed", "firmware-realtek", "firmware-mediatek", "amd64-microcode")
ROOTS = {
    "network": ["firmware-realtek", "firmware-mediatek", "network-manager-gnome", "systemd-timesyncd", "curl"],
    "cpu": ["amd64-microcode"],
    "desktop": ["gdm3", "gnome-shell", "gnome-session", "gnome-initial-setup", "gnome-control-center", "nautilus",
                "gnome-keyring", "libpam-gnome-keyring", "gnome-terminal", "gnome-text-editor", "gnome-disk-utility",
                "gnome-system-monitor", "loupe", "xdg-desktop-portal-gnome", "xdg-user-dirs-gtk", "gvfs-backends",
                "gvfs-fuse", "adwaita-icon-theme", "fonts-noto-core", "fonts-noto-color-emoji", "orca",
                "power-profiles-daemon", "polkitd", "sudo", "firefox-esr"],
    "language": ["locales"],
    # Without this word list GNOME calls every password weak, and the welcome screens cannot make an account.
    "passwords": ["cracklib-runtime", "wamerican"],
    "disks": ["cryptsetup", "cryptsetup-initramfs", "ntfs-3g", "parted"],
    "backup": ["restic"],   # BSD-2-Clause, one static program: always encrypted, more than one key, reads its data back
    "graphics": ["mesa-vulkan-drivers", "vulkan-tools", "mokutil", "nvidia-driver-libs", "nvidia-kernel-support",
                 "nvidia-smi", "firmware-nvidia-gsp", "libcuda1", "libnvcuvid1", "libnvidia-encode1", "libnvidia-ml1",
                 "nvidia-persistenced", "nvidia-suspend-common"],
    # The basic and the safe screen: no graphics driver, so no Wayland. X draws on the picture the firmware set up
    # (fbdev). Without xserver-xorg-legacy, so nothing here is setuid. A normal start never uses it (gdm3/daemon.conf).
    "basic-screen": ["xserver-xorg-core", "xserver-xorg-video-fbdev", "xserver-xorg-input-libinput", "gnome-session-xsession"],
    "cameras": ["v4l-utils", "libspa-0.2-libcamera"],
    # Everyday things the desktop did not have: PDF viewer (Papers reads no PostScript, so no Ghostscript), video player
    # and its codecs, camera app, exFAT drives, and compose files for podman. Files already opens archives.
    "everyday": ["papers", "showtime", "gstreamer1.0-libav", "gstreamer1.0-plugins-bad", "gnome-snapshot", "exfatprogs",
                 "podman-compose"],
    # The 100 new abilities (HIVE-621 to 720). OpenCV, fontTools, Shapely, NetworkX and onnx are pinned wheels
    # (vendor_wheels.py). 656-660 replay fixed offline pages through the sealed WebKit worker.
    "abilities": ["python3-onnxruntime", "python3-pypdf", "git"],
}
# Pending Closed Home Ecosystem packages: move into ROOTS["ecosystem"] only when real-os.lock.json is
# re-locked against the signed Debian keyring and fetched into ~/hx-real-os/debs (keeps pins.ROOTS == lock["roots"]).
ECOSYSTEM_PENDING_ROOTS = ("aardvark-dns", "catatonit", "wireguard-tools", "unbound", "qrencode")
# Owner rule: no AGPL, so no Ghostscript. No compiler or automatic driver builds on the device either.
# xserver-xorg-legacy would make the X server setuid root.
FORBIDDEN = re.compile(r"xserver-xorg-legacy|ghostscript|libgs10.*|libgs-common|cups|dkms|.*-dkms|gcc-\d+|linux-headers.*")


def rows_of(text: str) -> dict:
    """Newest amd64/all row per package."""
    out = {}
    for block in text.split("\n\n"):
        row = dict(re.findall(r"(?m)^([A-Za-z0-9-]+): (.*)$", re.sub(r"\n[ \t]+", " ", block)))
        if row.get("Architecture") in ("amd64", "all") and row.get("Package"):
            old = out.get(row["Package"])
            if not old or apt.version_cmp(row["Version"], old["Version"]) > 0:
                out[row["Package"]] = row
    return out


def signed(key: Path, release: Path, blob: bytes, name: str, want: str | None):
    res = apt.run(["/usr/bin/gpgv", "--status-fd", "1", "--keyring", str(key), str(release)])
    found = sorted(set(re.findall(r"(?m)^\[GNUPG:\] VALIDSIG ([A-F0-9]{40})", res.stdout)))
    need(res.returncode == 0 and (found == [want] if want else len(found) >= 2), "bad signature on " + release.name)
    body = release.read_text("utf8").split("\n-----BEGIN PGP SIGNATURE-----")[0]
    need(re.search(rf"(?m)^ +{sha256_bytes(blob)} +{len(blob)} {re.escape(name)}$", body.split("\nSHA256:", 1)[1]),
         "list does not match its signature: " + name)
    return body, found


def sources():
    signers, _, _, main, fw = apt.verified_indexes()
    rows = {n: dict(r, _base=MIRROR) for n, r in apt.parse_index(main).items()}
    fwrows = apt.parse_index(fw)
    rows.update({n: dict(fwrows[n], _base=MIRROR) for n in FIRMWARE})
    base = apt.base_versions()
    sec_rel, sec_blob = LISTS / "security-InRelease", (LISTS / "security-Packages.xz").read_bytes()
    body, _ = signed(KEYRING, sec_rel, sec_blob, "main/binary-amd64/Packages.xz", None)
    need("\nCodename: trixie-security\n" in body, "wrong security suite")
    for n, r in apt.parse_index(sec_blob).items():
        # The base slot (kernel included) keeps its reviewed versions, which the NVIDIA modules were built for.
        if n not in base and n in rows and apt.version_cmp(r["Version"], rows[n]["Version"]) > 0:
            rows[n] = dict(r, _base=SECURITY)
    for name, pin in NV_PINS.items():
        need(sha256_file(RUNTIME / name) == pin, "NVIDIA list changed: " + name)
    nv_blob = (RUNTIME / "nv-Packages.gz").read_bytes()
    signed(RUNTIME / "cuda-archive-keyring.gpg", RUNTIME / "nv-InRelease", nv_blob, "Packages.gz", NV_SIGNER)
    text = gzip.decompress(nv_blob).decode()
    helpers = {n: r for n, r in rows_of(text).items() if n.startswith("libnvidia-egl-")}
    exact = rows_of("\n\n".join(b for b in text.split("\n\n") if f"\nVersion: {NV_VERSION}-1\n" in b + "\n"))
    for n, r in {**helpers, **exact}.items():
        rows[n] = dict(r, _base=NVIDIA, Filename=r["Filename"].removeprefix("./"))
    pins = {"debian": apt.RELEASE_PIN, "security": sha256_file(sec_rel), **NV_PINS}
    return rows, base, pins, signers


def build_lock():
    rows, base, pins, signers = sources()
    roots = sorted({r for g in (*apt.ROOTS.values(), *ROOTS.values()) for r in g})
    names, upgrades = apt.resolve(rows, base, roots)
    bad = [n for n in names if FORBIDDEN.fullmatch(n)]
    need(not bad, "forbidden packages: " + ", ".join(bad))
    need(not upgrades, "would replace the reviewed base: " + ", ".join(upgrades))
    need(rows["locales"]["Version"] == base["libc-bin"], "locales and libc-bin differ in version")
    packages = []
    for n in names:
        r = rows[n]
        need(re.fullmatch(r"[A-Za-z0-9+./_~-]+\.deb", r["Filename"]) and ".." not in r["Filename"], "unsafe path " + n)
        packages.append(dict(name=n, version=r["Version"], url=r["_base"] + r["Filename"], size=int(r["Size"]),
                             sha256=r["SHA256"], installed_kib=int(r.get("Installed-Size", 0))))
    lock = dict(schema="hexgenie.real-os-lock.v1", pins=pins, signers=signers, nvidia=NV_VERSION, roots=ROOTS,
                count=len(packages), packages=packages, inputs=INPUTS)
    lock["lock_sha256"] = sha256_bytes(canonical(lock))
    return lock


def load():
    lock = json.loads(LOCK.read_text("utf8"))
    need(sha256_bytes(canonical({k: v for k, v in lock.items() if k != "lock_sha256"})) == lock["lock_sha256"], "lock edited")
    return lock


def path_of(p):
    name = p["url"].rsplit("/", 1)[1]
    return next((d / name for d in (CACHE, DEBS) if (d / name).is_file() and (d / name).stat().st_size == p["size"]), None)


def verify(lock):
    bad = [p["name"] for p in lock["packages"] if not (f := path_of(p)) or sha256_file(f) != p["sha256"]]
    need(not bad, f"{len(bad)} missing or changed: " + ", ".join(bad[:20]))
    return dict(verified=lock["count"])


def get(url):
    need(url.startswith((MIRROR, SECURITY, NVIDIA)), "unexpected host")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "apt"}), timeout=180) as r:
        need(r.geturl().startswith("https://"), "insecure redirect")
        return r.read()


def main(cmd):
    if cmd == "refresh":
        LISTS.mkdir(exist_ok=True)
        rel = get(SECURITY + "dists/trixie-security/InRelease")
        blob = get(SECURITY + "dists/trixie-security/main/binary-amd64/Packages.xz")
        (LISTS / "security-InRelease").write_bytes(rel)
        (LISTS / "security-Packages.xz").write_bytes(blob)
        signed(KEYRING, LISTS / "security-InRelease", blob, "main/binary-amd64/Packages.xz", None)
        print("refreshed", sha256_bytes(rel))
    elif cmd == "lock":
        lock = build_lock()
        LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n", encoding="utf8", newline="\n")
        todo = [p for p in lock["packages"] if not path_of(p)]
        print(json.dumps(dict(count=lock["count"], installed_mb=sum(p["installed_kib"] for p in lock["packages"]) >> 10,
                              download=len(todo), download_mb=sum(p["size"] for p in todo) >> 20,
                              security=sum(p["url"].startswith(SECURITY) for p in lock["packages"]),
                              nvidia=sum(p["url"].startswith(NVIDIA) for p in lock["packages"]))))
    elif cmd == "fetch":
        lock = load()
        CACHE.mkdir(parents=True, exist_ok=True)
        for p in lock["packages"]:
            if path_of(p):
                continue
            blob = get(p["url"])
            need(len(blob) == p["size"] and sha256_bytes(blob) == p["sha256"], "hash mismatch " + p["name"])
            part = CACHE / "part"
            part.write_bytes(blob)
            part.replace(CACHE / p["url"].rsplit("/", 1)[1])
        print(json.dumps(verify(lock)))
    elif cmd == "verify":
        print(json.dumps(verify(load())))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "verify")
