#!/usr/bin/python3 -B
"""Proof for apps, the Offline Switch, Windows drives and OBS. Runs as root in the proof virtual PC, never on a real one.

  gap-apps-proof.py                  apps, offline, ntfs; obs is NOT_RUN (and the run fails)
  gap-apps-proof.py --allow-download also installs OBS Studio from Flathub in this throwaway PC and records with it
  gap-apps-proof.py after-restart    run after `gap-apps-proof.py leave-offline` and a restart: still offline

Needs the logged-in test person (trolltest) for the OBS part. One line HX_GAP_APPS:{...} on stdout and the serial
port; exit 0 only when every part is PASS. A missing tool, a time-out or an error is a failure, never a pass.
"""
import hashlib
import http.client
import json
import os
import pwd
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIB = "/usr/libexec/hexgenie"
PERSON = "trolltest"
TEST_APP, TEST_RUNTIME = "org.troll.TestApp", "org.troll.TestPlatform"
PEER_NS, PEER_IP = "hxgap", "10.77.91.2"


def sh(*argv, timeout=120, check=True, **kw):
    got = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **kw)
    if check and got.returncode:
        raise AssertionError(f"{argv[0]} failed ({got.returncode}): {(got.stderr or got.stdout)[-400:]}")
    return got


def need(good, what):
    if not good:
        raise AssertionError(what)


def person(*argv, timeout=1800, check=True):
    uid = pwd.getpwnam(PERSON).pw_uid
    home = "/home/" + PERSON
    return sh("runuser", "-u", PERSON, "--", "env", f"HOME={home}", f"XDG_RUNTIME_DIR=/run/user/{uid}",
              f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus", *argv, timeout=timeout, check=check)


def in_person(code, *args, timeout=1800):
    """A few lines of Python as the person, with Troll OS's own modules."""
    head = f"import sys, json; sys.path.insert(0, {LIB!r}); import troll_apps\n"
    return person("python3", "-Bc", head + code, *args, timeout=timeout).stdout


# ---- apps: a small local app source, made from nothing -----------------------------------------------------------

def make_test_repo(folder, flatpak="flatpak"):
    """One runtime holding `echo` and its libraries, one app that uses it. Returns the repository's path."""
    folder = Path(folder)
    repo, runtime, app = folder / "repo", folder / "runtime", folder / "app"
    echo = Path("/usr/bin/echo")
    libs = [w for line in sh("ldd", str(echo)).stdout.splitlines() for w in line.split() if w.startswith("/")]
    (runtime / "usr/bin").mkdir(parents=True)
    (runtime / "files").mkdir()  # build-export asks for it even though a runtime's files are in usr
    shutil.copy2(echo, runtime / "usr/bin/echo")
    for lib in libs:
        sub = "usr/lib64" if "ld-linux" in lib else "usr/lib/x86_64-linux-gnu"
        (runtime / sub).mkdir(parents=True, exist_ok=True)
        shutil.copy2(lib, runtime / sub / os.path.basename(lib))
    head = f"name={TEST_RUNTIME}\nruntime={TEST_RUNTIME}/x86_64/1\n"
    (runtime / "metadata").write_text("[Runtime]\n" + head)
    (app / "files").mkdir(parents=True)
    (app / "files/marker").write_text("test app\n")
    menu = app / "export/share/applications"
    menu.mkdir(parents=True)
    (menu / (TEST_APP + ".desktop")).write_text(f"[Desktop Entry]\nType=Application\nName=Troll Test\nExec=echo hx-test-app\n")
    (app / "metadata").write_text(f"[Application]\nname={TEST_APP}\nruntime={TEST_RUNTIME}/x86_64/1\ncommand=echo\n")
    sh(flatpak, "build-export", "--runtime", str(repo), str(runtime), "1")
    sh(flatpak, "build-export", str(repo), str(app), "1")
    return repo


TEST_ENTRY = {"id": "trolltest", "name": "Troll Test", "kind": "flatpak", "app": TEST_APP}


def apps(folder):
    repo = make_test_repo(folder)
    sh("chmod", "-R", "a+rX", str(folder))
    person("flatpak", "remote-add", "--user", "--if-not-exists", "--no-gpg-verify", "hxtest", str(repo))
    entry = json.dumps(TEST_ENTRY)
    in_person("troll_apps.install(json.loads(sys.argv[1]), stopped=lambda: False, source='hxtest')", entry)
    need(TEST_APP in person("flatpak", "list", "--user", "--app", "--columns=application").stdout, "not installed")
    exports = Path(f"/home/{PERSON}/.local/share/flatpak/exports/share/applications/{TEST_APP}.desktop")
    need(exports.exists(), "no menu entry")
    need("hello-from-the-app" in person("flatpak", "run", "--user", TEST_APP, "hello-from-the-app").stdout,
         "the installed app did not run")
    in_person("troll_apps.remove(json.loads(sys.argv[1]))", entry)
    need(TEST_APP not in person("flatpak", "list", "--user", "--app", "--columns=application").stdout, "still installed")
    need(not exports.exists(), "menu entry stayed")


# ---- the Offline Switch ------------------------------------------------------------------------------------------

def core(path, body=None):
    info = json.loads(Path("/run/hexgenie/coordinator.json").read_text())
    c = http.client.HTTPConnection("localhost", timeout=30)
    c.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.sock.settimeout(30)
    c.sock.connect(info["uds"])
    c.request("POST" if body is not None else "GET", path, body=json.dumps(body) if body is not None else None,
              headers={"X-HG-Token": info["token"], "Content-Type": "application/json"})
    r = c.getresponse()
    need(r.status == 200, f"the core answered {r.status} to {path}")
    return json.loads(r.read())


def switch(offline):
    row = core("/api/system/offline-switch", {"enabled": offline})
    need(row["offline_switch"] is offline, "the switch did not confirm")
    need(Path("/run/troll-net/state").read_text() == ("offline" if offline else "online"), "state file disagrees")


def reaches():
    """An ordinary program of the ordinary person, to another machine (a namespace standing in for the network)."""
    return person("curl", "-s", "-m", "5", f"http://{PEER_IP}:8099/", check=False).returncode == 0


def wait_for(check, what, seconds=90):
    end = time.monotonic() + seconds
    while True:
        try:
            if check():
                return
        except (OSError, AssertionError, ValueError):
            pass
        need(time.monotonic() < end, "timed out waiting for " + what)
        time.sleep(1)


def offline(folder):
    sh("ip", "netns", "add", PEER_NS)
    server = None
    try:
        sh("ip", "link", "add", "hxgap0", "type", "veth", "peer", "name", "hxgap1", "netns", PEER_NS)
        sh("nmcli", "device", "set", "hxgap0", "managed", "no", check=False)
        sh("ip", "addr", "add", "10.77.91.1/24", "dev", "hxgap0")
        sh("ip", "link", "set", "hxgap0", "up")
        sh("ip", "-n", PEER_NS, "addr", "add", PEER_IP + "/24", "dev", "hxgap1")
        sh("ip", "-n", PEER_NS, "link", "set", "hxgap1", "up")
        server = subprocess.Popen(["ip", "netns", "exec", PEER_NS, "python3", "-m", "http.server", "8099", "--bind", PEER_IP,
                                   "--directory", str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        switch(False)
        wait_for(reaches, "the positive control: a download while online")
        switch(True)
        need(not reaches(), "a normal program got out while offline")
        need(sh("curl", "-s", "-m", "5", f"http://{PEER_IP}:8099/", check=False).returncode != 0, "root got out")
        # The services start again, as after a restart of the PC: still off.
        sh("systemctl", "restart", "hexgenie-host-policy.service", "hexgenie-coordinator.service")
        wait_for(lambda: core("/api/health")["ok"], "the core")
        need(not reaches(), "offline did not survive a service restart")
        need(Path("/run/troll-net/state").read_text() == "offline", "state file after restart")
        # Fail safe: the switch starting without the core is closed.
        switch(False)
        sh("systemctl", "stop", "hexgenie-coordinator.service")
        sh("systemctl", "restart", "hexgenie-host-policy.service")
        need(not reaches(), "open without the core's say")
        sh("systemctl", "start", "hexgenie-coordinator.service")
        wait_for(reaches, "online again, as the person left it")
        # Stopping the ordinary firewall must not take the Offline Switch with it.
        switch(True)
        sh("systemctl", "stop", "nftables.service")
        need(not reaches(), "stopping the firewall opened the PC")
        sh("systemctl", "start", "nftables.service")
        switch(False)
    finally:
        if server:
            server.kill()
            server.wait(10)
        sh("ip", "netns", "del", PEER_NS, check=False)


# ---- Windows drives ----------------------------------------------------------------------------------------------

def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def loop(image):
    dev = sh("losetup", "--find", "--show", str(image)).stdout.strip()
    sh("udevadm", "settle", "--timeout=30")
    return dev


def is_ro(dev):
    return Path(f"/sys/class/block/{dev.rsplit('/', 1)[1]}/ro").read_text().strip() == "1"


def ntfs(folder):
    image, control, mnt = folder / "windows.img", folder / "control.img", folder / "mnt"
    mnt.mkdir()
    for path in (image, control):
        with path.open("wb") as f:
            f.truncate(64 << 20)
    sh("mkntfs", "-F", "-Q", "-L", "HXWIN", str(image))
    (folder / "note.txt").write_text("from windows\n")
    sh("ntfscp", str(image), str(folder / "note.txt"), "note.txt")
    sh("mkfs.ext4", "-q", "-F", str(control))
    before = digest(image)
    dev = loop(image)
    plain = None
    try:
        need(is_ro(dev), "the Windows volume is not read-only at the device")
        plain = loop(control)
        need(not is_ro(plain), "positive control: an ordinary volume must stay writable")
        for argv in (["mount", "-t", "ntfs3", "-o", "rw"], ["mount", "-t", "ntfs-3g", "-o", "rw,remove_hiberfile"]):
            if sh(*argv, dev, str(mnt), check=False).returncode == 0:
                try:
                    wrote = sh("touch", str(mnt / "written"), check=False).returncode == 0
                    need(not wrote, "a write to the Windows volume succeeded")
                finally:
                    sh("umount", str(mnt))
        # As Files does it.
        sh("udisksctl", "mount", "-b", dev, "--no-user-interaction")
        where = sh("findmnt", "-n", "-o", "TARGET,OPTIONS", dev).stdout.split()
        try:
            need("ro" in where[1].split(","), "mounted writable: " + where[1])
            need(Path(where[0], "note.txt").read_text() == "from windows\n", "cannot read the file")
            need(sh("touch", where[0] + "/written", check=False).returncode != 0, "wrote through Files' mount")
        finally:
            sh("udisksctl", "unmount", "-b", dev, "--no-user-interaction")
    finally:
        sh("losetup", "-d", dev, check=False)
        if plain:
            sh("losetup", "-d", plain, check=False)
    need(digest(image) == before, "the Windows image changed")


# ---- OBS ---------------------------------------------------------------------------------------------------------

def obs_files(config):
    profile, scenes = config / "basic/profiles/Proof", config / "basic/scenes"
    profile.mkdir(parents=True, exist_ok=True)
    scenes.mkdir(parents=True, exist_ok=True)
    (config / "global.ini").write_text("[General]\nFirstRun=true\nLastVersion=603979776\n")
    (config / "user.ini").write_text("[General]\nFirstRun=true\n")
    (profile / "basic.ini").write_text(
        "[General]\nName=Proof\n[Output]\nMode=Simple\n[SimpleOutput]\nFilePath=/home/trolltest/Videos\nRecFormat2=mkv\n"
        "RecQuality=Stream\nStreamEncoder=x264\n[Video]\nBaseCX=640\nBaseCY=360\nOutputCX=640\nOutputCY=360\nFPSType=0\nFPSCommon=30\n")
    colour = {"id": "color_source_v3", "versioned_id": "color_source_v3", "name": "Test colour",
              "settings": {"color": 0xFF0000FF, "width": 640, "height": 360}}  # OBS colours are ABGR: red
    scene = {"id": "scene", "versioned_id": "scene", "name": "Proof",
             "settings": {"items": [{"name": "Test colour", "visible": True}], "id_counter": 1}}
    (scenes / "Proof.json").write_text(json.dumps(
        {"name": "Proof", "current_scene": "Proof", "current_program_scene": "Proof",
         "scene_order": [{"name": "Proof"}], "sources": [colour, scene]}))


def obs(download):
    have = person("flatpak", "list", "--user", "--app", "--columns=application").stdout
    if "com.obsproject.Studio" not in have:
        need(download, "NOT_RUN: OBS is not installed here and --allow-download was not given")
        in_person("troll_apps.install(troll_apps.entry('obs'), stopped=lambda: False)", timeout=1800)
    home = Path("/home") / PERSON
    videos = home / "Videos"
    in_person("from pathlib import Path\nimport importlib.util\n"
              "s = importlib.util.spec_from_file_location('p', sys.argv[1]); p = importlib.util.module_from_spec(s)\n"
              "s.loader.exec_module(p); p.obs_files(Path(sys.argv[2])); Path(sys.argv[3]).mkdir(exist_ok=True)",
              str(Path(__file__).resolve()), str(home / ".var/app/com.obsproject.Studio/config/obs-studio"), str(videos))
    before = set(videos.glob("*.mkv"))
    person("systemd-run", "--user", "--unit=hx-obs-proof", "--collect", "flatpak", "run", "--user",
           "com.obsproject.Studio", "--collection", "Proof", "--profile", "Proof", "--startrecording",
           "--disable-shutdown-check", "--multi")
    try:
        wait_for(lambda: any(p.stat().st_size > 20000 for p in set(videos.glob("*.mkv")) - before), "OBS recording", 180)
        time.sleep(10)
    finally:
        person("systemctl", "--user", "kill", "--signal=SIGINT", "hx-obs-proof.service", check=False)
        time.sleep(8)
        person("systemctl", "--user", "stop", "hx-obs-proof.service", check=False)
    new = sorted(set(videos.glob("*.mkv")) - before)
    need(new, "no recording")
    info = json.loads(sh("ffprobe", "-v", "error", "-show_streams", "-of", "json", str(new[-1])).stdout)
    need(any(s["codec_type"] == "video" and s["width"] == 640 for s in info["streams"]), "no video stream")
    pixel = subprocess.run(["ffmpeg", "-v", "error", "-ss", "4", "-i", str(new[-1]), "-frames:v", "1", "-vf", "scale=1:1",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60, check=True).stdout
    need(len(pixel) == 3 and pixel[0] > 180 and pixel[1] < 60 and pixel[2] < 60, f"not the test colour: {list(pixel)}")


def say(result):
    line = "HX_GAP_APPS:" + json.dumps(result)
    print(line, flush=True)
    try:
        with open("/dev/ttyS0", "w") as tty:
            tty.write("\n" + line + "\n")
    except OSError:
        pass


def main(argv):
    need(os.geteuid() == 0 and Path("/usr/libexec/hexgenie/test").is_dir() and LIB == os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "this runs as root inside the proof virtual PC only")
    if argv == ["leave-offline"]:
        switch(True)
        say({"left_offline": "PASS"})
        return 0
    if argv == ["after-restart"]:
        wait_for(lambda: core("/api/health")["ok"], "the core", 300)
        parts = {"offline_after_restart": lambda _: need(
            Path("/run/troll-net/state").read_text() == "offline"
            and "offline-all" in sh("nft", "list", "table", "inet", "hexgenie_host").stdout, "not offline")}
    else:
        need(argv in ([], ["--allow-download"]), __doc__)
        parts = {"apps": apps, "offline": offline, "ntfs_read_only": ntfs, "obs_recording": lambda _: obs(bool(argv))}
    result = {}

    def late(*_):
        raise AssertionError("timed out")

    signal.signal(signal.SIGALRM, late)
    for name, part in parts.items():
        signal.alarm(2400)
        folder = Path(tempfile.mkdtemp(prefix="hx-gap-"))
        os.chmod(folder, 0o755)
        try:
            part(folder)
            result[name] = "PASS"
        except Exception as exc:  # noqa: BLE001 - every failure is reported, the next part still runs
            word = str(exc)
            result[name] = word if word.startswith("NOT_RUN") else f"FAIL: {type(exc).__name__}: {word[-500:]}"
        finally:
            signal.alarm(0)
            shutil.rmtree(folder, ignore_errors=True)
    result["pass"] = all(v == "PASS" for v in result.values())
    say(result)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
