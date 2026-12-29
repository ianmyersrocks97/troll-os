#!/usr/bin/python3 -B
"""Get, remove and list the reviewed apps for the person who owns this PC.

  troll_apps.py install <catalogue id>   (started by troll_desk.py as its own user unit, so it can take minutes)
  troll_apps.py fetch <address> <size> <sha256> <file>   (one download, started by the line above, which ends it on STOP)

Everything goes into the owner's own folders on the storage partition (flatpak --user, or one folder per AppImage),
so a system update cannot touch it and no root right is needed. STOP ends an install. The Offline Switch cuts it.
"""
import ctypes
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import troll_owner

SHARE = Path("/usr/share/troll-os")
# STOP is on while one of these is there (troll_safe.MARKS says which is whose). An unfinished STOP counts too.
STOP_MARKERS = ("/var/lib/hexgenie/STOP", "/var/lib/troll-os/STOP", "/var/lib/hexgenie/coordinator/stop_pending.json",
                "/run/hexgenie/STOP", "/run/troll-stop-keys/STOP")
READY, SOCK = "/run/hexgenie/coordinator.json", "/run/hexgenie/coordinator.sock"
SPACE_SPARE_MB = 2048  # the shared runtime a first flatpak brings, and room to keep working


class Refused(Exception):
    """Its text is what Trollie says."""


def catalogue(share=SHARE):
    return json.loads((Path(share) / "apps.json").read_text("utf-8"))


def entry(app_id, share=SHARE):
    return next((a for a in catalogue(share)["apps"] if a["id"] == app_id), None)


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def state_file(app_id):
    return Path.home() / ".local/state/troll-os/apps" / (app_id + ".json")


def appimage_dir(app_id):
    return data_home() / "troll-apps" / app_id


def desktop_id(e):
    return {"flatpak": e.get("app", "") + ".desktop", "appimage": f"troll-app-{e['id']}.desktop"}.get(e["kind"])


def app_folders():
    """Where the entries this file installs appear. troll-open.py accepts only catalogue names from them."""
    return (str(data_home() / "flatpak/exports/share/applications") + "/", str(data_home() / "applications") + "/")


def marked():
    """The marks in memory first, because the drive may be dead."""
    memory = [m for m in STOP_MARKERS if m.startswith("/run/")]
    return any(os.path.lexists(m) for m in memory) or troll_owner.there(STOP_MARKERS)


def core_stopped():
    """True when STOP is on, or when that cannot be told."""
    if marked():
        return True
    import http.client
    try:
        with open(READY, encoding="utf-8") as f:
            token = json.load(f)["token"]
        c = http.client.HTTPConnection("localhost", timeout=3)
        c.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.sock.settimeout(3)   # no answer counts as STOP, so this is also how long STOP can take
        c.sock.connect(SOCK)
        c.request("GET", "/api/health", headers={"X-HG-Token": token, "X-HG-Stop-Status": "1"})
        return json.loads(c.getresponse().read(1 << 16))["native_stop"]["latched"] is not False
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return True


def run(argv, stopped, timeout=3600, **kw):
    """One command in its own process group, ended with everything it started when STOP is pressed."""
    if stopped():
        raise Refused("STOP ended it.")
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         start_new_session=True, **kw)
    end = time.monotonic() + timeout
    while True:
        try:
            out, _ = p.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            if stopped() or time.monotonic() > end:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate()
                raise Refused("STOP ended it." if stopped() else "It took too long and was ended.")
    if p.returncode:
        raise Refused(out.decode("utf-8", "replace").strip()[-400:] or f"It failed ({p.returncode}).")
    return out.decode("utf-8", "replace")


def flatpaks():
    if not shutil.which("flatpak"):
        return set()
    got = subprocess.run(["flatpak", "list", "--user", "--app", "--columns=application"],
                         capture_output=True, text=True, timeout=30)
    return set(got.stdout.split()) if got.returncode == 0 else set()


def installed(share=SHARE):
    have = flatpaks()
    return [a["id"] for a in catalogue(share)["apps"]
            if a["kind"] == "builtin" or a["kind"] == "flatpak" and a["app"] in have
            or a["kind"] == "appimage" and (appimage_dir(a["id"]) / "AppRun").exists()]


def describe(e):
    size = (f" Download {e['download_mb']} MB, {e['installed_mb']} MB on this PC." if "download_mb" in e else "")
    return (f"{e['name']} by {e['maker']}. Licence: {e['licence']}.{size}\n"
            f"From: {e['source']}\nOn Linux: {e['linux']}. {e['note']}")


def can_install(e, stopped, offline, free_mb=None):
    """A plain reason not to start, or None."""
    if e["kind"] not in ("flatpak", "appimage"):
        return "Trollie cannot install this one. " + e["note"]
    if stopped():
        return "STOP is on, or I cannot tell. Nothing was installed."
    if offline:
        return "The Offline Switch is on. Say “go online” first. Nothing was installed."
    if free_mb is None:
        free_mb = shutil.disk_usage(Path.home()).free >> 20
    need = e["download_mb"] + e["installed_mb"] + SPACE_SPARE_MB
    return None if free_mb >= need else f"There is not enough room: {need} MB needed, {free_mb} MB free."


def remote(share, stopped):
    """Flathub exactly as reviewed: the address and signing key in the image, signatures always checked."""
    conf = catalogue(share)["flathub"]
    repo = Path(share) / conf["file"]
    if hashlib.sha256(repo.read_bytes()).hexdigest() != conf["sha256"]:
        raise Refused("The app source's key file is not the reviewed one. Nothing was installed.")
    run(["flatpak", "remote-add", "--user", "--if-not-exists", conf["remote"], str(repo)], stopped)
    run(["flatpak", "remote-modify", "--user", "--gpg-verify", "--url=" + conf["url"], conf["remote"]], stopped)
    return conf["remote"]


SAFE = "https://"


def fetch(url, size, digest, out, stopped):
    """In a process of its own: a server that says nothing cannot hold up STOP."""
    if not url.startswith(SAFE):
        raise Refused("That download is not protected. Nothing was installed.")
    run([sys.executable, "-IB", str(Path(__file__).resolve()), "fetch", url, str(size), digest, str(out)], stopped)


def download(url, size, digest, out):
    h, got = hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=60) as r, open(out, "wb") as f:
        while (chunk := r.read(1 << 20)) and got <= size:
            got += len(chunk)
            h.update(chunk)
            f.write(chunk)
    if got != size or h.hexdigest() != digest:
        raise Refused("The download is not the reviewed file. It was thrown away.")


NOREPLACE, EXCHANGE = 1, 2


def rename(old, new, how, folder=-100):
    """renameat2, which Python does not have. NOREPLACE: FileExistsError when the new name is taken. EXCHANGE: the two change
    places in one step, so there is a whole app at every moment. folder: an open folder, or AT_FDCWD."""
    if ctypes.CDLL(None, use_errno=True).renameat2(folder, os.fsencode(old), folder, os.fsencode(new), how):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(new))


def install_appimage(e, stopped):
    """Downloaded, checked, unpacked (no FUSE needed), then moved into place whole. An older version works until then."""
    final = appimage_dir(e["id"])
    work = final.with_name(e["id"] + ".part")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        image = work / "download.AppImage"
        fetch(e["url"], e["size"], e["sha256"], image, stopped)
        image.chmod(0o700)
        run([str(image), "--appimage-extract"], stopped, cwd=work)
        root = work / "squashfs-root"
        if not (root / "AppRun").exists():
            raise Refused("The download did not unpack into an app.")
        os.sync()                                       # the new files are on the drive before their name is
        if stopped():
            raise Refused("STOP ended it.")
        rename(root, final, EXCHANGE) if final.exists() else os.rename(root, final)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    menu = data_home() / "applications" / desktop_id(e)
    menu.parent.mkdir(parents=True, exist_ok=True)
    part = menu.with_suffix(".part")
    part.write_text(f"[Desktop Entry]\nType=Application\nName={e['name']}\nTerminal=false\n"
                    f"Exec=\"{final / 'AppRun'}\" %U\n", "utf-8")
    os.replace(part, menu)


def install(e, share=SHARE, stopped=core_stopped, source=None):
    """source: another flatpak remote already set up (the proof's small test repository)."""
    if e["kind"] == "appimage":
        return install_appimage(e, stopped)
    run(["flatpak", "install", "--user", "-y", "--noninteractive", source or remote(share, stopped), e["app"]], stopped)


def remove(e, stopped=lambda: False):
    """The app goes. The person's documents and the app's settings stay."""
    if e["kind"] == "flatpak":
        run(["flatpak", "uninstall", "--user", "-y", "--noninteractive", e["app"]], stopped, timeout=600)
        # Shared parts no app needs any more. As their own unit: this can outlast the request that asked.
        unused = ["flatpak", "uninstall", "--user", "--unused", "-y", "--noninteractive"]
        if shutil.which("systemd-run"):
            unused = ["systemd-run", "--user", "--collect", "--quiet", *unused]
        subprocess.run(unused, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600, check=False)
    elif e["kind"] == "appimage":
        (data_home() / "applications" / desktop_id(e)).unlink(missing_ok=True)
        shutil.rmtree(appimage_dir(e["id"]))
    else:
        raise Refused("That one is part of Troll OS, or Trollie did not install it.")


def note(app_id, state, why=""):
    path = state_file(app_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps({"state": state, "why": why}), "utf-8")
    os.replace(part, path)


def notify(title, body):
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                    "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Notify",
                    "Trollie", "0", "troll-os", title, body, "[]", "{}", "-1"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False)


def main(argv):
    if argv[:1] == ["fetch"] and len(argv) == 5:
        try:
            download(argv[1], int(argv[2]), argv[3], argv[4])
            return 0
        except (Refused, OSError, ValueError) as exc:
            print(exc if isinstance(exc, Refused) else f"The download did not work ({type(exc).__name__}).")
            return 1
    if len(argv) != 2 or argv[0] != "install" or not (e := entry(argv[1])):
        raise SystemExit(__doc__)
    import troll_owner
    one = troll_owner.owner()
    if not one or one["uid"] != os.getuid():
        raise SystemExit("only the owner of this PC installs apps here")
    note(e["id"], "installing")
    try:
        if why := can_install(e, core_stopped, False):
            raise Refused(why)
        install(e)
    except (Refused, OSError, subprocess.SubprocessError) as exc:
        note(e["id"], "failed", str(exc))
        notify(f"{e['name']} was not installed", str(exc)[:200])
        return 1
    note(e["id"], "done")
    notify(f"{e['name']} is installed", "Say “open " + e["name"] + "” to start it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
