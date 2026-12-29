#!/usr/bin/python3 -IB
"""Secure Boot and the NVIDIA driver, with the owner's own key.

  sudo troll-sign                the guided steps, in Terminal. Nothing is signed or enrolled without a typed yes.
  troll-sign.py --load           at every start, before the driver loads: put the signed copies in place (troll-modules.service)

With Secure Boot on, Linux loads only drivers signed with a key this PC trusts. The key is made here and stays here:
its private half is locked with a passphrase only the owner knows. They tell the PC to trust it once, at the keyboard, on
the blue screen that comes before Troll OS. The system itself is read-only, so signed copies live in the storage and are
laid over the originals. Each set belongs to the exact driver files it was made from, whichever system copy they are in."""
import getpass
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

HOME = safe.STATE / "signing"
MAGIC = b"~Module signature appended~\n"
CODE_SIGNING, ONLY_DRIVERS = "codeSigning", "1.3.6.1.4.1.2312.16.1.2"     # with the second one shim never starts a system with it


def drivers(root="/"):
    """[(kernel version, folder with the NVIDIA driver)] in one system copy."""
    return [(p.parent.parent.name, p) for p in sorted(Path(root, "usr/lib/modules").glob("*/updates/nvidia")) if any(p.glob("*.ko"))]


def name_of(folder):
    """One name for exactly these files."""
    h = hashlib.sha256()
    for f in sorted(folder.glob("*.ko")):
        with f.open("rb") as g:
            h.update(f"{f.name}\0{hashlib.file_digest(g, 'sha256').hexdigest()}\n".encode())
    return h.hexdigest()


def openssl(*args, secret=""):
    p = subprocess.run(["openssl", *map(str, args)], input=secret.encode() + b"\n", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=600)
    return p.returncode, p.stdout


def make_key(home, passphrase, when=None):
    """The private half is written locked, never open."""
    home.mkdir(mode=0o700, parents=True, exist_ok=True); os.chmod(home, 0o700)
    name = "Troll OS owner key " + time.strftime("%Y-%m-%d %H%M", time.localtime(when))
    old = os.umask(0o077)
    try:
        code, _ = openssl("req", "-new", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "36500", "-subj", f"/CN={name}/", "-passout", "stdin",
                          "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "keyUsage=digitalSignature",
                          "-addext", f"extendedKeyUsage={CODE_SIGNING},{ONLY_DRIVERS}", "-keyout", home / "key.new", "-out", home / "cert.new", secret=passphrase)
    finally:
        os.umask(old)
    if code or b"ENCRYPTED" not in (home / "key.new").read_bytes().split(b"\n")[0]:
        raise SystemExit("The key could not be made.")
    if openssl("x509", "-in", home / "cert.new", "-outform", "DER", "-out", home / "cert.der")[0]:
        raise SystemExit("The key could not be made.")
    os.replace(home / "cert.new", home / "cert.pem"); os.replace(home / "key.new", home / "key.pem")
    return name


def sign(src, dst, home, passphrase):
    """src with a signature behind it, in the form the kernel reads (scripts/sign-file)."""
    code, sig = openssl("cms", "-sign", "-binary", "-noattr", "-nocerts", "-nosmimecap", "-md", "sha256", "-signer", home / "cert.pem", "-inkey", home / "key.pem",
                        "-passin", "stdin", "-in", src, "-outform", "DER", secret=passphrase)
    if code or not sig:
        raise ValueError("signing did not work")
    shutil.copyfile(src, dst)
    with open(dst, "ab") as f:
        f.write(sig + struct.pack(">BBBBB3xI", 0, 0, 2, 0, 0, len(sig)) + MAGIC)
        f.flush(); os.fsync(f.fileno())
    os.chmod(dst, 0o644)


def sign_all(folder, home, passphrase):
    """A signed set for the drivers in this folder. Whole or not at all."""
    to = home / "modules" / name_of(folder)
    if to.is_dir():
        return False
    to.parent.mkdir(mode=0o700, exist_ok=True)
    size = sum(f.stat().st_size for f in folder.glob("*.ko"))
    if shutil.disk_usage(home).free < 2 * size + (500 << 20):
        raise SystemExit("There is not enough free space on this PC. Nothing was signed.")
    with tempfile.TemporaryDirectory(dir=to.parent) as t:
        for f in sorted(folder.glob("*.ko")):
            if f.read_bytes()[-len(MAGIC):] == MAGIC:
                raise SystemExit("These drivers are signed already.")
            sign(f, Path(t, f.name), home, passphrase)
        os.chmod(t, 0o755)
        os.sync()
        os.rename(t, to)
        os.mkdir(t)                                    # what TemporaryDirectory takes away again
    return True


def enrolled(home=HOME):
    code, text = safe.run("mokutil", "--test-key", home / "cert.der")
    return "already enrolled" in text


def load(home=HOME, root="/"):
    """Before the drivers load. Anything unexpected leaves the originals in place: the basic screen then works and says why."""
    if not safe.part("troll-graphics").secure_boot() or not (home / "modules").is_dir():
        return print("nothing to do")
    kernel = os.uname().release
    for version, folder in drivers(root):
        ours = home / "modules" / name_of(folder)
        if version == kernel and ours.is_dir():
            code, text = safe.run("mount", "--bind", "-o", "ro,nosuid,nodev", ours, folder)
            return print("the signed drivers are in place" if code == 0 else "the signed drivers could not be put in place: " + text)
    print("there is no signed set for these drivers")


def covered(root="/", home=HOME):
    """Every NVIDIA driver in this system copy has a signed set. Without Secure Boot, a card or drivers nothing is needed."""
    graphics = safe.part("troll-graphics")
    return not graphics.secure_boot() or not graphics.nvidia_card() or all((home / "modules" / name_of(f)).is_dir() for _, f in drivers(root))


def other_copy(at):
    """The other system copy, opened for reading, when it holds a usable system."""
    spare, slot = safe.part("troll-spare"), safe.slot()
    env, other, update = safe.grub_env(), {"A": "B", "B": "A"}[slot], safe.load(safe.STATE / "update.json")
    if env.get(other + "_OK") != "1" and not (update.get("slot") == other and update.get("state") == "needs-signing"):
        return False
    return safe.run("mount", "-t", "ext4", "-o", "ro,noload,nosuid,nodev,noexec", spare.other_slot(slot, os.stat("/").st_dev), at)[0] == 0


def yes(question):
    return input(question + "\nType yes to go on, anything else to stop: ").strip().casefold() == "yes"


def guide(home=HOME):
    graphics = safe.part("troll-graphics")
    if not graphics.secure_boot():
        return print("Secure Boot is off in this PC. Nothing is needed: the NVIDIA driver can load as it is. Nothing was changed.")
    if not graphics.nvidia_card():
        return print("There is no NVIDIA card in this PC, so there is nothing to sign. Nothing was changed.")
    if os.geteuid():
        raise SystemExit("Start it like this:  sudo troll-sign")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("This asks questions, so start it yourself in Terminal.")
    if not (home / "key.pem").exists():
        print("\nSecure Boot is on. It lets only drivers load that are signed with a key this PC trusts.\n"
              "This makes such a key, just for this PC. Its private half stays in here, locked with a passphrase you choose now.\n"
              "Whoever has that passphrase and this PC could sign a driver, so do not use one you use elsewhere.\n")
        if not yes("Make the key?"):
            return print("Stopped. Nothing was changed.")
        while True:
            secret = getpass.getpass("New passphrase, at least 10 characters (nothing shows while you type): ")
            if len(secret) < 10:
                print("That is too short.")
            elif secret != getpass.getpass("The same passphrase again: "):
                print("Those two were not the same.")
            else:
                break
        print("The key is called:", make_key(home, secret))
    else:
        secret = getpass.getpass("Passphrase of your signing key: ")
    if openssl("pkey", "-in", home / "key.pem", "-passin", "stdin", "-noout", secret=secret)[0]:
        raise SystemExit("That passphrase does not open the key. Nothing was changed.")
    if not yes("\nSign the NVIDIA drivers in this system with your key?"):
        return print("Stopped. No driver was signed.")
    made = sum(sign_all(f, home, secret) for _, f in drivers())
    with tempfile.TemporaryDirectory(dir="/run") as at:
        if other_copy(at):
            try:
                made += sum(sign_all(f, home, secret) for _, f in drivers(at))
            finally:
                safe.run("umount", at)
    print("Signed." if made else "The drivers were already signed with your key.")
    if not enrolled(home):
        print("\nNow the PC has to be told, once, to trust your key.\n"
              "  1. Next you choose a one-time password. You need it once, a minute later.\n"
              "  2. Restart. Before Troll OS starts, a blue screen says  Perform MOK management.\n"
              "  3. Choose  Enroll MOK, then Continue, then Yes, and type the one-time password. Then choose Reboot.\n"
              "The blue screen shows the key's name. If it is not the name printed here, choose No.\n")
        print(openssl("x509", "-in", home / "cert.pem", "-noout", "-subject", "-fingerprint", "-sha1")[1].decode())
        if not yes("Ask the PC to trust this key at the next start?"):
            return print("Stopped. The drivers are signed but this PC does not trust the key yet. Start this again when you want to go on.")
        if subprocess.run(["mokutil", "--import", str(home / "cert.der")]).returncode:
            raise SystemExit("The PC did not take the request. Nothing else was changed. Try again.")
    def go_on():
        update = safe.load(safe.STATE / "update.json")
        if update.get("state") == "needs-signing":
            updates.activate(update)
    updates = safe.part("troll-update")
    try:
        updates.alone(go_on)
    except updates.No as exc:
        raise SystemExit(f"The drivers are signed. {exc}")
    slot = safe.slot()
    if safe.grub_env().get("HX_GFX_" + slot) == "basic":
        safe.set_grub_env(f"HX_GFX_{slot}=")
    safe.notice("graphics")
    print("\nDone. Restart the PC now. If the driver still does not load, you get the basic screen again and Trollie says so.")


if __name__ == "__main__":
    load() if sys.argv[1:] == ["--load"] else guide()
