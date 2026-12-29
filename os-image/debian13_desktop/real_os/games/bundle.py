"""Stage the two private game artifacts once, and verify them on every owner build."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import payload_packager

PIN = HERE / "owner-games.pin.json"
OUTPUT = Path("D:/outputs" if os.name == "nt" else "/mnt/d/outputs")
CACHE = Path(os.environ.get("HX_OWNER_GAMES") or OUTPUT / "troll-os-games-1229")
PAGE = "WorldTree.local.html"
INSTALL = "usr/share/troll-os/games/"
APK = re.compile(r"haunt-p3-v([1-9][0-9]{0,5})\.apk")
# Existing com.horror.party.p3 v48 signing certificate, checked with Android SDK apksigner.
SIGNER = "8cd664e6f34dbb8bf0560552a40f2eab661ea65c497a9ee970810acaeaefa753"


def digest(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def read(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 512 << 20:
        raise ValueError(f"Missing or invalid game artifact {path}")
    return path.read_bytes()


def verify_apk(path, android):
    """Windows release workstation only. The image builder needs no SDK or signing key."""
    tools = android / "SDK/build-tools/34.0.0"
    package = subprocess.check_output([tools / "aapt.exe", "dump", "badging", path]).splitlines()[0].decode()
    version = APK.fullmatch(path.name)[1]
    if not package.startswith(f"package: name='com.horror.party.p3' versionCode='{version}' "):
        raise ValueError("Expected the HAUNT Android package with the named version")
    certs = subprocess.check_output([android / "OpenJDK/bin/java.exe", "-jar", tools / "lib/apksigner.jar",
                                     "verify", "--print-certs", path]).decode()
    if re.findall(r"Signer #\d+ certificate SHA-256 digest: (\S+)", certs) != [SIGNER]:
        raise ValueError("HAUNT signer differs from v48")


def location(cache, files):
    # Staging a new version never displaces a previous owner's build inputs.
    return cache / hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:20]


def verify_sandbox(html, rig_hash):
    start = b'<template id="actor-weights">'
    markers = (b"Content-Security-Policy", b'<template id="optional-gore">', b"Fine symbols",
               b"Monsters &amp; NPCs", b"Box World", b"default-src 'none'", b"data-haunt-code")
    if not html[-64:].rstrip().endswith(b"</html>") or not all(tag in html for tag in markers):
        raise ValueError("Incomplete Sandbox build or missing effects")
    first = html.index(start) + len(start)
    last = html.index(b"</template>", first)
    if hashlib.sha256(base64.b64decode(html[first:last], validate=True)).hexdigest() != rig_hash:
        raise ValueError("Embedded Sandbox weights differ from the approved rigs")


def stage(sandbox, apk, out, android, pin=PIN):
    if sandbox.name != PAGE or not APK.fullmatch(apk.name):
        raise ValueError("Use WorldTree.local.html and a versioned haunt-p3-vNN.apk")
    repo = sandbox.resolve().parent.parent
    if sandbox.parent.resolve() != repo / "client" or git(repo, "status", "--porcelain", "--", "client"):
        raise ValueError("Build from a committed client checkout")
    tree = git(repo, "rev-parse", "HEAD:client")
    html = read(sandbox)
    rigs = json.loads(git(repo, "show", "HEAD:client/src/world/sandbox/actor-rigs.json"))
    verify_sandbox(html, rigs["sha256"])
    data = {PAGE: html, apk.name: read(apk)}
    files = {name: digest(blob) for name, blob in data.items()}
    folder = location(out, files)
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in data.items():
        path = payload_packager.checked_output(folder / name)
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(blob)
        elif digest(read(path)) != files[name]:
            raise ValueError(f"Changed game cache {path}")
    verify_apk(folder / apk.name, android)
    lock = {"client_tree": tree, "files": files}
    payload_packager.write_output(pin, (json.dumps(lock, indent=2) + "\n").encode())
    return tree


def assets(client_tree, cache=CACHE, pin=PIN):
    lock = json.loads(pin.read_bytes())
    files = lock["files"]
    names = [name for name in files if APK.fullmatch(name)]
    if len(names) != 1 or set(files) != {PAGE, *names}:
        raise ValueError("Expected only the Sandbox and one HAUNT APK in the private game pin")
    if lock["client_tree"] != client_tree:
        raise ValueError("Game source changed. Rebuild and restage WorldTree.local.html")
    folder = location(cache, files)
    data = {}
    for name, info in files.items():
        blob = read(folder / name)
        if digest(blob) != info:
            raise ValueError(f"Game size or SHA-256 mismatch for {name}")
        data[name] = blob
    apk = names[0]
    page = (HERE / "HAUNT.html").read_text("utf8").replace("@apk@", apk)
    page = page.replace("@version@", APK.fullmatch(apk)[1]).replace("@hash@", files[apk]["sha256"])
    data["HAUNT.html"] = page.encode()
    data["SHA256SUMS"] = "".join(f"{info['sha256']}  {name}\n" for name, info in
                                 {**files, "HAUNT.html": digest(data["HAUNT.html"])}.items()).encode()
    rows = {INSTALL + name: blob for name, blob in data.items()}
    for name in ("troll-sandbox.desktop", "troll-haunt.desktop"):
        rows["usr/share/applications/" + name] = (HERE / name).read_text("utf8").encode()
    return rows


def git(repo, *args):
    return payload_packager.git(repo, *args).decode().strip()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    new = sub.add_parser("stage", help="Verify the release, save it in a local cache and update the tracked pin")
    new.add_argument("--sandbox", type=Path, required=True)
    new.add_argument("--apk", type=Path, required=True)
    new.add_argument("--out", type=Path, dest="cache", required=True)
    new.add_argument("--android", type=Path, default=Path.home() / "Unity/Hub/Editor/2022.3.62f3/Editor/Data/PlaybackEngines/AndroidPlayer")
    check = sub.add_parser("check", help="Verify the same owner payload as build.py, without building a disk")
    check.add_argument("--cache", type=Path, default=CACHE)
    check.add_argument("--repo", type=Path, default=HERE.parents[3])
    args = cli.parse_args()
    tree = (stage(args.sandbox, args.apk, args.cache, args.android) if args.action == "stage"
            else git(args.repo, "rev-parse", "HEAD:client"))
    print(json.dumps({path: digest(blob) for path, blob in assets(tree, args.cache).items()}, indent=2))
