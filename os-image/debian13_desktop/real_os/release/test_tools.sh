#!/bin/bash
# Unpacks the image's own rauc and what it needs, so test_release.py can use it in WSL without installing anything.
#   HX_RAUC="$(bash test_tools.sh) rauc" python3 -B -m unittest test_release
set -euo pipefail
here=$(dirname "$(readlink -f "$0")"); base=${HX_INSTALL_TOOLS:-$HOME/hx-install-tools}; to=${1:-$HOME/hx-lane-s/rauc}
[ -x "$base/run-debian" ] || { echo "run test_install_tools.sh first" >&2; exit 1; }
rm -rf "$to"; mkdir -p "$to"; cp -a "$base/." "$to"
python3 -B - "$here/.." "$to" <<'P'
import subprocess, sys
from pathlib import Path
here, to = sys.argv[1:]
sys.path[:0] = [here, str(Path(here).resolve().parent)]
import pins
from common import BUILDER8
Path(to, "from").write_text(str(BUILDER8 / "root.cpio.gz"))
rows = {p["name"]: p for p in pins.apt.image_lock()["packages"]} | {p["name"]: p for p in pins.load()["packages"]}
need = ("rauc", "squashfs-tools", "libglib2.0-0t64", "libjson-glib", "libnl-", "libfdisk1", "libdbus-1-3", "libcurl3t64-gnutls", "liblzo2-2",
        "libngh", "libngtcp2", "libssh2", "libpsl", "librtmp", "libldap", "libsasl2-2", "libgnutls30", "libidn2", "libbrotli", "libunistring", "libgmp10", "libhogweed", "libnettle",
        "libp11-kit0", "libtasn1", "libgssapi", "libkrb5", "libk5", "libcom-err2", "libkeyutils", "libffi8", "libatomic1")
for name in sorted(n for n in rows if n.startswith(need)):
    if name in rows:
        path = pins.path_of(rows[name]) if "url" in rows[name] else pins.apt.package_path(rows[name])
        path and subprocess.run(["dpkg-deb", "-x", str(path), to], check=True)
P
(cd "$to" && zcat "$(cat from)" | ./busybox cpio -idmu '*usr/lib/x86_64-linux-gnu/*.so*')
echo "$to/run-debian"
