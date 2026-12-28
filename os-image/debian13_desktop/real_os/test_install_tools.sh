#!/bin/bash
# Unpacks the image's own busybox, cryptsetup, mke2fs and GRUB tools (about 40 MB) so test_install.py can use them in WSL.
#   HX_INSTALL_TOOLS=$(bash test_install_tools.sh) python3 -B -m unittest test_install -v
set -euo pipefail
here=$(dirname "$(readlink -f "$0")"); to=${1:-$HOME/hx-install-tools}
rm -rf "$to"; mkdir -p "$to"
python3 -B - "$here" "$to" <<'P'
import gzip, os, re, subprocess, sys
from pathlib import Path
here, to = sys.argv[1:]
sys.path[:0] = [here, str(Path(here).parent)]
import pins
from common import BUILDER8
for p in pins.load()["packages"]:
    if p["name"] in ("cryptsetup-bin", "libcryptsetup12", "dmsetup", "libdevmapper1.02.1", "e2fsprogs", "libext2fs2t64", "libss2",
                     "libcom-err2", "libpopt0", "libjson-c5", "grub-common"):
        subprocess.run(["dpkg-deb", "-x", str(pins.path_of(p)), to], check=True)
want = re.compile(r"^(\./)?usr/(bin/busybox|lib/x86_64-linux-gnu/(ld-linux|lib(c|m|crypto|uuid|blkid|selinux|udev|pcre2-8|cap|gcc_s|z|zstd|lzma)\.).*)$")
with gzip.open(BUILDER8 / "root.cpio.gz") as f:
    while True:
        h = f.read(110); v = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        name = f.read(v[11])[:-1].decode(); f.read(-(110 + v[11]) % 4)
        data = f.read(v[6]); f.read(-v[6] % 4)
        if name == "TRAILER!!!":
            break
        if want.match(name) and v[1] & 0o170000 in (0o100000, 0o120000):
            p = Path(to, name.removeprefix("./")); p.parent.mkdir(parents=True, exist_ok=True)
            if v[1] & 0o170000 == 0o120000:
                p.symlink_to(data.decode())
            else:
                p.write_bytes(data); p.chmod(0o755)
P
cat > "$to/run-debian" <<'R'
#!/bin/sh
# Runs one Debian program with Debian's own libraries.
t=$(dirname "$(readlink -f "$0")"); n=$1; shift
for d in usr/sbin usr/bin; do [ -e "$t/$d/$n" ] && p=$t/$d/$n; done
exec "$t/usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2" --argv0 "$n" --library-path "$t/usr/lib/x86_64-linux-gnu" "$p" "$@"
R
printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/run-debian" busybox "$@"\n' > "$to/busybox"
chmod 755 "$to/run-debian" "$to/busybox"
echo "$to"
