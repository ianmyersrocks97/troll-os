"""Verify the cached Debian 13 trixie index, resolve the Focus 6 desktop closure, pin it, fetch it.

  python3 trixie_pins.py lock      # gpgv InRelease (>=2 signers) + Packages.xz SHA-256 -> lock JSON
  python3 trixie_pins.py fetch     # download every pinned .deb from deb.debian.org, SHA-256 verified
  python3 trixie_pins.py verify    # re-check lock self-hash and every cached .deb

Only hard relations (Pre-Depends, Depends) are followed, like apt --no-install-recommends.
The builder8 base (111 packages) counts as installed; a base package is re-pinned only when a
new dependency needs a newer version than base carries.
"""
from __future__ import annotations

import json
import lzma
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (APT_LISTS, BASE_PLAN, DEBS, KEYRING, LOCK, MIRROR, RUNTIME, UNIFIED, canonical, need,
                    sha256_bytes, sha256_file)

sys.path.insert(0, str(UNIFIED / "os-image/tests/builder8"))
from packages import providers, spec, version_cmp  # noqa: E402  (read-only reuse of builder8 helpers)

INDEX = "main/binary-amd64/Packages.xz"
MIN_SIGNERS = 2

# An opt-in, local image variant. The second digest pins the complete
# independently resolved lock, including every archive SHA and dependency.
# It is intentionally separate from the default lock and write/fetch paths.
LOCAL_TOOLS = "resources-speech"
LOCAL_BASE_SHA = "c5aa9fde19e7a7c56285d78127b932620c6ef70196e3fcf1b614d402dbd0721a"
LOCAL_LOCK_SHA = "ec04184e932c305138d83e20acff0373ae639ca8df5ae4a309e30d5f9426dc1b"
LOCAL_RECEIPT = "usr/share/hexgenie/local-tools.lock"
LOCAL_EXTRA = frozenset({"python3-psutil", "espeak-ng", "espeak-ng-data", "libespeak-ng1", "libpcaudio0", "libsonic0",
                         "pocketsphinx-en-us"})

ROOTS = {
    "base-utils": ["openssl", "ca-certificates", "procps", "iproute2", "xz-utils"],
    "sway-desktop": ["sway", "seatd", "grim", "foot", "fonts-dejavu-core", "libegl-mesa0", "libgbm1",
                     "libgl1-mesa-dri", "dbus-user-session"],
    "audio": ["pipewire", "wireplumber", "pipewire-alsa", "alsa-utils", "pipewire-pulse", "pipewire-bin",
              "libspa-0.2-bluetooth", "libspa-0.2-modules"],
    "audio-firmware": ["firmware-sof-signed"],
    "connectivity": ["bluez", "network-manager", "nftables", "wpasupplicant", "iw", "wireless-regdb", "rfkill"],
    # D13: the umbrella cups package pulls Ghostscript. Use the CUPS scheduler,
    # client and driverless IPP backends without the legacy rendering stack.
    "printing": ["cups-daemon", "cups-client", "cups-ipp-utils", "cups-server-common", "cups-core-drivers"],
    "hardware": ["upower", "udisks2", "pciutils", "usbutils", "kmod", "libcap2-bin"],
    "hosted-apps": ["flatpak", "ostree", "xdg-desktop-portal-wlr", "xdg-desktop-portal-gtk", "xwayland",
                    "podman", "runc", "uidmap", "slirp4netns", "passt", "fuse-overlayfs"],
    "session": ["dbus", "libpam-systemd", "libnss-systemd"],
    "durability": ["libpq5", "python3-greenlet", "python3-click", "python3-packaging"],
    "efi": ["grub-efi-amd64-signed", "shim-signed"],
    "boot-rauc": ["rauc", "rauc-service", "grub-pc-bin", "grub2-common", "grub-common", "squashfs-tools", "e2fsprogs",
                  "gdisk", "dosfstools", "initramfs-tools"],
    "security": ["apparmor", "apparmor-utils", "bubblewrap", "acl"],
    "runtime": ["python3-fastapi", "python3-uvicorn", "python3-pydantic", "python3-pil", "python3-cryptography",
                "python3-sympy", "python3-yaml", "python3-numpy", "python3-httpx", "python3-soundfile",
                "python3-multipart", "tesseract-ocr", "qpdf", "ripgrep", "ffmpeg"],
    # Module-level imports of scaffold/ that Debian packages (found by a deny-list import trace);
    # duckdb/librosa/cedarpy/manifold3d/mcp are not in Debian: see vendor_wheels.py.
    "runtime-hard-imports": ["python3-pandas", "python3-scipy", "python3-numba", "python3-sklearn", "python3-joblib",
                             "python3-decorator", "python3-pooch", "python3-soxr", "python3-lazy-loader",
                             "python3-msgpack", "python3-audioread", "python3-standard-aifc",
                             "python3-standard-sunau", "python3-optuna", "python3-colorlog", "python3-tqdm",
                             "python3-trimesh", "python3-jsonschema", "python3-jwt", "python3-alembic",
                             "python3-sqlalchemy", "python3-starlette", "python3-anyio", "python3-dateutil"],
    "kiosk": ["python3-gi", "gir1.2-gtk-3.0", "gir1.2-webkit2-4.1"],
}


def run(argv, **kw):
    return subprocess.run(argv, capture_output=True, text=True, timeout=120, **kw)


FIRMWARE_INDEX = "non-free-firmware/binary-amd64/Packages.xz"
FIRMWARE = frozenset({"firmware-sof-signed"})
RELEASE_PIN = "bfacad4ca61899ce20d4a0d439f29339f66541561b67506364efb88e27dee870"
KEY_PIN = "506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017"


def signed_index(body: str, index: str, blob: bytes) -> dict:
    """Verify the component independently, even when two indexes share an InRelease."""
    section = body.split("\nSHA256:\n", 1)[1]
    matches = re.findall(r"(?m)^ ([0-9a-f]{64}) +(\d+) " + re.escape(index) + "$", section)
    need(len(matches) == 1, f"expected one {index} digest")
    digest, size = matches[0]
    need(sha256_bytes(blob) == digest and len(blob) == int(size), index + " digest mismatch")
    return dict(index=index, sha256=digest, bytes=len(blob))


def verified_indexes(lists=APT_LISTS, keyring=KEYRING, fw=RUNTIME / "non-free-firmware-Packages.xz"):
    signers, _, _, release, main = verify_release(lists, keyring)
    text = (lists / "InRelease").read_bytes()
    need(sha256_bytes(text) == RELEASE_PIN, "release changed")
    body = text.decode().split("\n-----BEGIN PGP SIGNATURE-----", 1)[0]
    firmware = fw.read_bytes()
    components = {"main": signed_index(body, INDEX, main),
                  "non-free-firmware": signed_index(body, FIRMWARE_INDEX, firmware)}
    return signers, release, components, main, firmware


def component(name):
    return "non-free-firmware" if name in FIRMWARE else "main"


def check_filename(name, path):
    prefix = "pool/" + component(name) + "/"
    need(path.startswith(prefix) and re.fullmatch(r"[a-z0-9+./_~-]+\.deb", path) and
         ".." not in path and "//" not in path and path.rsplit("/", 1)[-1].startswith(name + "_"),
         "unsafe or mismatched Debian path for " + name)


def verify_release(lists: Path = APT_LISTS, keyring: Path = KEYRING):
    """gpgv the clearsigned InRelease; return (signers, Packages.xz sha256, size, release fields)."""
    inrelease = lists / "InRelease"
    need(sha256_file(keyring) == KEY_PIN and sha256_file(inrelease) == RELEASE_PIN, "Debian key or release drift")
    res = run(["/usr/bin/gpgv", "--status-fd", "1", "--keyring", str(keyring), str(inrelease)])
    signers = sorted(set(re.findall(r"^\[GNUPG:\] VALIDSIG ([0-9A-F]{40})", res.stdout, re.M)))
    need(res.returncode == 0 and len(signers) >= MIN_SIGNERS, f"InRelease signature: rc={res.returncode} signers={signers}")
    text = inrelease.read_text("utf-8")
    body = text.split("\n\n", 1)[1].split("\n-----BEGIN PGP SIGNATURE-----", 1)[0]
    fields = dict(re.findall(r"(?m)^(Origin|Suite|Codename|Version|Date|Valid-Until): (.*)$", body))
    need(fields.get("Codename") == "trixie" and fields.get("Origin") == "Debian", "not Debian trixie")
    need(sha256_file(inrelease) == RELEASE_PIN, "release changed while being read")
    blob = (lists / "Packages.xz").read_bytes()
    pin = signed_index(body, INDEX, blob)
    return signers, pin["sha256"], len(blob), fields, blob


def parse_index(blob: bytes) -> dict:
    rows = {}
    for block in lzma.decompress(blob).decode("utf-8").split("\n\n"):
        if not block.startswith("Package: "):
            continue
        row = dict(re.findall(r"(?m)^([A-Za-z0-9-]+): (.*)$", re.sub(r"\n[ \t]+", " ", block)))
        rows[row["Package"]] = row
    return rows


def base_versions(plan_path: Path = BASE_PLAN) -> dict:
    plan = json.loads(plan_path.read_text("utf-8"))
    target = {p["name"]: p["version"] for p in plan["target"]}
    need(len(target) == 111, "builder8 base must be 111 packages")
    return target


def satisfies(actual: str | None, op: str | None, version: str | None) -> bool:
    if not op:
        return True
    if not actual:
        return False
    d = version_cmp(actual, version)
    return {"<<": d < 0, "<=": d <= 0, "=": d == 0, ">=": d >= 0, ">>": d > 0}[op]


def resolve(rows: dict, base: dict, roots: list[str]):
    """Return (selected names, upgraded base names). Raises on any unsatisfiable hard relation."""
    table = providers(rows)
    base_provides = {}
    for name, ver in base.items():
        base_provides.setdefault(name, []).append((name, ver))
        row = rows.get(name)
        if row and row["Version"] == ver and row.get("Provides"):
            for clause in row["Provides"].split(","):
                virt, _q, _op, pv = spec(clause)
                base_provides.setdefault(virt, []).append((name, pv))
    selected, upgrades, pending, missing = set(), set(), [], []

    def add(name):
        if name not in selected:
            selected.add(name)
            pending.append(name)
            if name in base:
                upgrades.add(name)

    for r in roots:
        need(r in rows, f"root {r} not in trixie index")
        if r not in base:
            add(r)
    while pending:
        row = rows[pending.pop()]
        for field in ("Pre-Depends", "Depends"):
            for clause in filter(None, (c.strip() for c in row.get(field, "").split(","))):
                alts = [spec(t) for t in clause.split("|")]
                ok = False
                for dep, _q, op, ver in alts:
                    if any(satisfies(v, op, ver) for _, v in base_provides.get(dep, ()) ) or \
                       any(n in selected and satisfies(v, op, ver) for n, v in table.get(dep, ())):
                        ok = True
                        break
                if ok:
                    continue
                choice = None
                for dep, _q, op, ver in alts:
                    for n, v in table.get(dep, ()):
                        if satisfies(v, op, ver):
                            choice = n
                            break
                    if choice:
                        break
                if choice:
                    add(choice)
                else:
                    missing.append(f"{row['Package']} {field}: {clause}")
    need(not missing, "unsatisfied: " + "; ".join(missing))
    for name in sorted(selected):
        for field in ("Breaks", "Conflicts"):
            for clause in filter(None, (c.strip() for c in rows[name].get(field, "").split(","))):
                dep, _q, op, ver = spec(clause.split("|")[0])
                for n, v in table.get(dep, ()):
                    need(not (n in selected and n != name and satisfies(rows[n]["Version"] if n == dep else v, op, ver)),
                         f"{name} {field} {clause} hits {n}")
    return sorted(selected), sorted(upgrades)


def _roots(local_tools):
    return {**ROOTS, "local-utilities": ["python3-psutil", "espeak-ng", "pocketsphinx-en-us"]} if local_tools else ROOTS


def build_lock(lists: Path = APT_LISTS, keyring: Path = KEYRING, *, local_tools=False) -> dict:
    signers, fields, components, main, firmware = verified_indexes(lists, keyring)
    rows = parse_index(main)
    fw = parse_index(firmware)
    need(FIRMWARE <= fw.keys() and not FIRMWARE.intersection(rows), "firmware not uniquely sourced")
    rows.update({name: fw[name] for name in FIRMWARE})
    base = base_versions()
    selected = _roots(local_tools)
    roots = sorted({r for group in selected.values() for r in group})
    names, upgrades = resolve(rows, base, roots)
    packages = []
    for n in names:
        r = rows[n]
        check_filename(n, r["Filename"])
        packages.append(dict(name=n, component=component(n), version=r["Version"], arch=r["Architecture"], filename=r["Filename"],
                             size=int(r["Size"]), sha256=r["SHA256"], installed_kib=int(r.get("Installed-Size", 0)),
                             section=r.get("Section", ""), base_upgrade=n in upgrades))
    body = dict(schema="hexgenie.focus19.trixie-desktop-lock.v2", suite="trixie", release=fields,
                inrelease_sha256=sha256_file(lists / "InRelease"), gpg_signers=signers,
                components=components, packages_xz_sha256=components["main"]["sha256"],
                packages_xz_bytes=components["main"]["bytes"], mirror=MIRROR,
                base_plan_sha256=sha256_file(BASE_PLAN), base_count=len(base), roots=selected,
                already_in_base=sorted(r for r in roots if r in base and r not in upgrades),
                count=len(packages), total_bytes=sum(p["size"] for p in packages),
                total_installed_kib=sum(p["installed_kib"] for p in packages), packages=packages)
    body["lock_sha256"] = sha256_bytes(canonical(body))
    return body


def check_lock(lock: dict) -> None:
    body = {k: v for k, v in lock.items() if k != "lock_sha256"}
    need(sha256_bytes(canonical(body)) == lock["lock_sha256"], "lock self-hash mismatch")
    names = [p["name"] for p in lock["packages"]]
    need(names == sorted(set(names)) and len(names) == lock["count"], "lock names not unique/sorted")
    need(sum(p["size"] for p in lock["packages"]) == lock["total_bytes"], "lock size total")
    need(lock.get("inrelease_sha256") == RELEASE_PIN and lock.get("mirror") == MIRROR, "wrong release")
    indexes = lock.get("components", {})
    need({k: v["index"] for k, v in indexes.items()} ==
         {"main": INDEX, "non-free-firmware": FIRMWARE_INDEX}, "wrong components")
    need(not {"cups", "cups-filters", "ghostscript", "libgs-common", "libgs10", "libgs10-common",
              "fonts-urw-base35", "libjbig2dec0", "poppler-data"}.intersection(names), "D13 printing closure")
    local_tools = lock["lock_sha256"] == LOCAL_LOCK_SHA
    need(FIRMWARE <= set(names) and lock["roots"] == _roots(local_tools), "incomplete desktop inputs")
    need(LOCAL_EXTRA.intersection(names) == (LOCAL_EXTRA if local_tools else set()), "unapproved local tools")
    for p in lock["packages"]:
        check_filename(p["name"], p["filename"])
        need(p["component"] == component(p["name"]) and p["arch"] in ("amd64", "all") and
             re.fullmatch(r"[0-9a-f]{64}", p["sha256"]), "bad row " + p["name"])


def image_lock(*, verify_signed=False):
    """HX_VARIANT is a presentation label. Only the exact switch below selects new inputs."""
    option = os.environ.get("HX_LOCAL_TOOLS", "")
    need(option in ("", LOCAL_TOOLS), "unknown HX_LOCAL_TOOLS selection")
    default = json.loads(LOCK.read_text("utf-8"))
    if not option:
        # As in the stock audit/verify paths, verify_cache checks this exact
        # lock before any archive is opened. The disk builder also resolves it.
        need(default["lock_sha256"] != LOCAL_LOCK_SHA, "local tools cannot replace the default lock")
        if verify_signed:
            need(build_lock() == default, "pinned signed package closure differs")
        return default
    check_lock(default)
    need(default["lock_sha256"] == LOCAL_BASE_SHA, "local tools require review against this base")
    _local_cache()
    selected = build_lock(local_tools=True)
    check_lock(selected)
    need(selected["lock_sha256"] == LOCAL_LOCK_SHA, "local tools closure differs")
    need([p for p in selected["packages"] if p["name"] not in LOCAL_EXTRA] == default["packages"],
         "local tools changed an existing desktop package")
    return selected


def _local_cache(dest=None):
    cache = Path(os.environ.get("HX_LOCAL_DEBS", ""))
    need(cache.is_absolute() and cache.is_dir() and cache.resolve() == cache and not cache.is_symlink(),
         "HX_LOCAL_DEBS must be an absolute local review directory")
    for stock in (DEBS, dest):
        if stock is not None:
            stock = Path(stock)
            need(cache != stock.resolve() and not (stock.exists() and cache.samefile(stock)),
                 "HX_LOCAL_DEBS must be separate from the stock DEBS directory")
    return cache


def package_path(row, dest=DEBS):
    local = row["name"] in LOCAL_EXTRA
    need(not local or os.environ.get("HX_LOCAL_TOOLS") == LOCAL_TOOLS, "local tools are not enabled")
    cache = _local_cache(dest) if local else Path(dest)
    path = cache / deb_name(row)
    if os.environ.get("HX_LOCAL_TOOLS") or path.is_symlink():
        need(cache.is_absolute() and cache.is_dir() and cache.resolve() == cache and not cache.is_symlink()
             and not path.is_symlink() and path.is_file() and path.resolve() == path
             and path.stat().st_size == row["size"], "missing or invalid local archive " + row["name"])
    return path


class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(MIRROR).netloc or not newurl.startswith("https://"):
            raise ValueError(f"refusing off-host redirect to {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def deb_name(p: dict) -> str:
    return p["filename"].rsplit("/", 1)[1]


def fetch(lock: dict, dest: Path = DEBS) -> dict:
    check_lock(lock)
    need(lock["lock_sha256"] != LOCAL_LOCK_SHA, "local-only archives are supplied separately")
    dest.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), SameHost)
    got = cached = 0
    for p in lock["packages"]:
        out = dest / deb_name(p)
        if out.exists() and out.stat().st_size == p["size"] and sha256_file(out) == p["sha256"]:
            cached += 1
            continue
        url = MIRROR + p["filename"]
        with opener.open(urllib.request.Request(url, headers={"User-Agent": "hexgenie-focus6-pins"}), timeout=120) as resp:
            need(resp.geturl().startswith(MIRROR), "redirected off mirror: " + resp.geturl())
            blob = resp.read()
        need(len(blob) == p["size"] and sha256_bytes(blob) == p["sha256"], "hash mismatch " + url)
        tmp = out.with_suffix(".part")
        tmp.write_bytes(blob)
        tmp.replace(out)
        got += 1
    return dict(downloaded=got, cached=cached, count=lock["count"])


def verify_cache(lock: dict, dest: Path = DEBS) -> dict:
    check_lock(lock)
    cache = Path(dest).absolute()
    need(cache.is_dir() and cache.resolve() == cache and not cache.is_symlink(), "invalid package cache")
    if lock["lock_sha256"] == LOCAL_LOCK_SHA:
        need(os.environ.get("HX_LOCAL_TOOLS") == LOCAL_TOOLS, "local tools are not enabled")
        _local_cache(dest)
    bad = [p["name"] for p in lock["packages"]
           if not (path := package_path(p, cache)).is_file() or path.is_symlink()
           or path.resolve() != path or path.stat().st_size != p["size"] or sha256_file(path) != p["sha256"]]
    need(not bad, "missing/changed debs: " + ", ".join(bad))
    return dict(verified=lock["count"], bytes=lock["total_bytes"])


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "verify"
    need(cmd not in ("lock", "fetch") or not os.environ.get("HX_LOCAL_TOOLS"),
         "local tools are read-only inputs and cannot write the default lock or cache")
    if cmd == "lock":
        lock = build_lock()
        LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(dict(count=lock["count"], total_bytes=lock["total_bytes"],
                              installed_kib=lock["total_installed_kib"], signers=len(lock["gpg_signers"]),
                              upgrades=[p["name"] for p in lock["packages"] if p["base_upgrade"]],
                              lock_sha256=lock["lock_sha256"])))
    elif cmd == "fetch":
        print(json.dumps(fetch(json.loads(LOCK.read_text("utf-8")))))
    elif cmd == "verify":
        print(json.dumps(verify_cache(image_lock())))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
