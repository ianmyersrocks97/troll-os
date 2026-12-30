"""Troll OS updates: make the release key, and make a signed update file. Never part of the image.

  python3 make_release.py keys FOLDER                        on a PC without any network. See README.md
  python3 make_release.py bundle troll-os.raw FOLDER OUT     needs rauc, mksquashfs, sgdisk and debugfs
  add --throwaway for tests: keys without a passphrase, with TEST in their name, good for proof images only

There are two keys. The root key is used once, to vouch for the signing key, and then stays locked away. PCs know only the
root certificate, so a lost or old signing key can be replaced without touching them."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

COMPATIBLE = "hexgenie-debian13-x86_64"
RAUC = os.environ.get("HX_RAUC", "rauc").split()
TEST = "TEST ONLY throwaway"


def stop(why):
    raise SystemExit("Nothing was made: " + why)


def run(*argv, **kw):
    if subprocess.run([str(a) for a in argv], **kw).returncode:
        stop(Path(str(argv[0])).name + " did not finish")


def online(route=Path("/proc/net/route")):
    return any(r.split()[1] == "00000000" for r in route.read_text().splitlines()[1:])


def keys(folder, throwaway=False):
    folder = Path(folder).absolute()
    if folder.exists():
        stop("that folder is there already, and a key is never written over")
    if any((p / ".git").exists() for p in folder.parents):
        stop("that folder is inside a Git repository. A key must never be where it could be committed")
    if not throwaway and online():
        stop("this PC is connected to a network. Unplug the cable, switch Wi-Fi off, and start again")
    if not throwaway and not sys.stdin.isatty():
        stop("the passphrases are typed by a person, at the keyboard")
    os.umask(0o077)
    folder.mkdir(parents=True)
    lock = ["-noenc"] if throwaway else []
    name = f"Troll OS {TEST}" if throwaway else "Troll OS"
    if not throwaway:
        print("Two passphrases, each asked twice. First for the root key, then for the signing key. Use different ones, and write them down.")
    run("openssl", "req", "-new", "-x509", "-newkey", "rsa:4096", "-sha256", "-days", "7300", *lock, "-subj", f"/CN={name} release root/",
        "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
        "-keyout", folder / "root.key.pem", "-out", folder / "root.cert.pem", stderr=subprocess.DEVNULL if throwaway else None)
    signer(folder, throwaway)
    print((folder / "root.cert.pem").name, "is public and goes into the image. The two files ending in .key.pem never leave this folder.")
    run("openssl", "x509", "-in", folder / "root.cert.pem", "-noout", "-subject", "-enddate", "-fingerprint", "-sha256")


def signer(folder, throwaway=False):
    lock = ["-noenc"] if throwaway else []
    name = f"Troll OS {TEST}" if throwaway else "Troll OS"
    run("openssl", "req", "-new", "-x509", "-newkey", "rsa:4096", "-sha256", "-days", "1096", *lock, "-subj", f"/CN={name} release signing/",
        "-CA", folder / "root.cert.pem", "-CAkey", folder / "root.key.pem", "-addext", "basicConstraints=critical,CA:FALSE",
        "-addext", "keyUsage=critical,digitalSignature", "-addext", "extendedKeyUsage=codeSigning",
        "-keyout", folder / "signer.key.pem", "-out", folder / "signer.cert.pem", stderr=subprocess.DEVNULL if throwaway else None)


def partition(raw, number):
    """(name, first sector, sectors)"""
    text = subprocess.run(["sgdisk", "-i", str(number), str(raw)], capture_output=True, text=True, env={**os.environ, "PATH": "/usr/sbin:" + os.environ["PATH"]}).stdout
    try:
        first, last = (int(re.search(rf"{w} sector: (\d+)", text)[1]) for w in ("First", "Last"))
        return re.search(r"Partition name: '(.*)'", text)[1], first, last - first + 1
    except TypeError:
        stop("that is not a Troll OS image")


# The mark of a build.py --owner image, and what only private images have, in case the mark is ever lost.
MARK = "/usr/share/troll-os/PRIVATE-IMAGE"
PRIVATE = ("/usr/share/troll-os/gesture-lab.html", "/usr/share/hexgenie/local-tools.lock", "/usr/share/hexgenie/models/Qwen3-Reranker-0.6B",
           "/usr/share/hexgenie/models/whisper-base.en", "/usr/libexec/hexgenie/troll-listen", "/usr/share/hexgenie/models/faster-whisper-small.en",
           "/usr/lib/hexgenie/private-dictation", "/usr/share/hexgenie/models/kokoro-en", "/usr/share/troll-os/private-chat",
           "/usr/share/troll-os/games")


def inside(root, path):
    """Whether that is in the file system. Anything but a clear yes or no ends the work."""
    r = subprocess.run(["debugfs", "-R", "stat " + path, str(root)], capture_output=True, text=True, errors="replace")
    if r.returncode == 0 and r.stdout.startswith("Inode: "):
        return True
    if r.returncode or r.stdout.strip() or "File not found by ext2_lookup" not in r.stderr:
        stop("the image could not be searched for private parts")
    return False


def not_private(root, throwaway):
    if not inside(root, "/usr/lib/os-release"):
        stop("the image does not say which version it is")
    if any(inside(root, p) for p in (MARK, *(() if throwaway else PRIVATE))):       # a test image may have them: it stays here
        stop("this is a private image (build.py build --owner). It has parts that may not be given to anybody else")


def bundle(raw, folder, out, throwaway=False, change=None):
    """change: for tests with throwaway keys only, a function that alters the copy before it is signed."""
    raw, folder, out = Path(raw), Path(folder), Path(out).absolute()
    if out.exists():
        stop("that file is there already")
    if (TEST in subprocess.run(["openssl", "x509", "-in", folder / "root.cert.pem", "-noout", "-subject"], capture_output=True, text=True).stdout) != throwaway:
        stop("throwaway keys are for --throwaway, and only for that")
    if (partition(raw, 1)[0] == "TROLL_TEST_ONLY") != throwaway:
        stop("a test image and a real key do not go together" if not throwaway else "throwaway keys are only for a test image")
    name, first, count = partition(raw, 3)
    if name != "HEXGENIE_ROOT_A":
        stop("that is not a Troll OS image")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="release-") as t:
        content = Path(t, "content"); content.mkdir()
        root = content / "rootfs.ext4"
        run("dd", f"if={raw}", f"of={root}", "bs=1M", f"skip={first * 512}", f"count={count * 512}", "iflag=skip_bytes,count_bytes,fullblock", "conv=sparse", "status=none")
        os.truncate(root, count * 512)
        not_private(root, throwaway)
        if change:
            if not throwaway:
                stop("a real update is exactly the image that was tested")
            change(root)
        run("e2fsck", "-fn", root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        release = subprocess.run(["debugfs", "-R", "cat /usr/lib/os-release", str(root)], capture_output=True, text=True).stdout
        version = re.search(r"(?m)^IMAGE_VERSION=(20\d{10})$", release)
        if not version:
            stop("the image does not say which version it is")
        (content / "manifest.raucm").write_text(f"[update]\ncompatible={COMPATIBLE}\nversion={version[1]}\ndescription=Troll OS {version[1]}\n\n"
                                                "[bundle]\nformat=verity\n\n[image.rootfs]\nfilename=rootfs.ext4\n")
        run(*RAUC, "--cert", folder / "signer.cert.pem", "--key", folder / "signer.key.pem", "bundle", content, Path(t, "out.raucb"))
        # Read it the way a PC will: with the root certificate only, and only a signing key may have signed it.
        Path(t, "pc.conf").write_text(f"[system]\ncompatible={COMPATIBLE}\nbootloader=grub\ngrubenv=/none\nbundle-formats=-plain\n\n"
                                      f"[keyring]\npath={(folder / 'root.cert.pem').absolute()}\ncheck-purpose=codesign\n")
        run(*RAUC, "--conf", Path(t, "pc.conf"), "info", Path(t, "out.raucb"))
        shutil.move(Path(t, "out.raucb"), out)
    print("Made", out, "version", version[1])


if __name__ == "__main__":
    argv = [a for a in sys.argv[1:] if a != "--throwaway"]
    test = "--throwaway" in sys.argv
    if argv[:1] == ["keys"] and len(argv) == 2:
        keys(argv[1], test)
    elif argv[:1] == ["bundle"] and len(argv) == 4:
        bundle(*argv[1:], test)
    else:
        raise SystemExit(__doc__)
