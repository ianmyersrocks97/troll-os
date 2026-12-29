"""Apps, Windows drives, OBS scenes, the switch from Windows and the Offline Switch. No virtual PC.

The Linux parts run as a normal user on files they make themselves (user and network namespaces), and are skipped
with a reason where a tool is missing. HX_TOOLS may point at unpacked packages (flatpak, nft, ntfs-3g).
"""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from test_troll_home import LIB, module

HERE = Path(__file__).resolve().parent
SHARE = HERE / "overlay/usr/share/troll-os"
ROOTFS = HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"
sys.path.insert(0, str(LIB))
import troll_apps  # noqa: E402
import troll_desk  # noqa: E402
import troll_obs  # noqa: E402

troll_apps.SHARE = SHARE  # in the image it is /usr/share/troll-os

LINUX = sys.platform == "linux"
TOOLS = os.environ.get("HX_TOOLS", "")
TOOL_PATH = os.pathsep.join([f"{TOOLS}/usr/bin", f"{TOOLS}/usr/sbin", f"{TOOLS}/bin", f"{TOOLS}/sbin"]) if TOOLS else ""
ENV = dict(os.environ, PATH=TOOL_PATH + os.pathsep + os.environ.get("PATH", "") + os.pathsep + "/usr/sbin",
           LD_LIBRARY_PATH=f"{TOOLS}/usr/lib/x86_64-linux-gnu:{TOOLS}/lib/x86_64-linux-gnu" if TOOLS else os.environ.get("LD_LIBRARY_PATH", ""))


def have(*tools):
    return LINUX and all(shutil.which(t, path=ENV["PATH"]) for t in tools)


def policy():
    sys.modules.setdefault("pwd", types.ModuleType("pwd"))
    spec = importlib.util.spec_from_file_location("hostpolicy_gap", ROOTFS / "host-policy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.pwd = types.SimpleNamespace(getpwnam=lambda name: types.SimpleNamespace(pw_uid=60001))
    return mod


class Words(unittest.TestCase):
    names = {"Settings": "org.gnome.Settings.desktop", "Obsidian": "md.obsidian.Obsidian.desktop"}

    def test_requests(self):
        for words, line in (
                ("Get an app", "apps"), ("Hey Trollie, what apps can I get?", "apps"),
                ("Install LibreOffice", "info libreoffice"), ("get obs", "info obs"), ("Remove Blender", "remove-ask blender"),
                ("close Obsidian", "close md.obsidian.Obsidian.desktop"), ("Switch to Obsidian", "find obsidian"),
                ("open Blender", "info blender"), ("Open my Windows files", "windows"), ("go offline", "offline on"),
                ("Go back online please", "offline off"), ("Turn the offline switch on", "offline on"),
                ("am I offline?", "net"), ("import my OBS scenes", "obs"),
                ("I went back to Windows because OBS lost the mic.", "note obs lost the mic"),
                ("Why I went back to Windows", "note"), ("how is my week going on Troll OS", "progress")):
            self.assertEqual(troll_desk.match(words, self.names), line, words)

    def test_other_requests_are_left_alone(self):
        for words in ("Make a game with a blue rose", "Don't close Obsidian", "install the windows of a house",
                      "open the PDF", "close my account", "do not go offline", "Remove the background", "open mom.blend"):
            self.assertIsNone(troll_desk.match(words, self.names), words)


class Catalogue(unittest.TestCase):
    rows = troll_apps.catalogue(SHARE)

    def test_every_row_is_complete_and_pinned(self):
        ids = [a["id"] for a in self.rows["apps"]]
        self.assertEqual(len(ids), len(set(ids)))
        for a in self.rows["apps"]:
            for key in ("name", "maker", "licence", "source", "official", "note", "aliases"):
                self.assertIn(key, a, a["id"])
            self.assertIn(a["linux"], ("Works", "Workaround", "Not on Linux"))
            self.assertTrue(a["source"].startswith("https://"))
            if a["kind"] in ("flatpak", "appimage"):
                self.assertTrue(a["download_mb"] > 0 and a["installed_mb"] > 0)
            if a["kind"] == "appimage":
                self.assertRegex(a["sha256"], "^[0-9a-f]{64}$")
                self.assertIn(a["version"], a["url"])
        self.assertNotIn("davinci", json.dumps(self.rows).casefold())

    def test_the_source_key_is_the_reviewed_one(self):
        repo = (SHARE / self.rows["flathub"]["file"]).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(repo).hexdigest(), self.rows["flathub"]["sha256"])
        self.assertIn(b"GPGKey=", repo)

    def test_a_changed_key_file_installs_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(SHARE / "apps.json", tmp)
            Path(tmp, "flathub.flatpakrepo").write_text("[Flatpak Repo]\nUrl=https://example.invalid/\n")
            with patch.object(troll_apps, "run") as run, self.assertRaises(troll_apps.Refused):
                troll_apps.install(troll_apps.entry("obsidian", SHARE), share=tmp, stopped=lambda: False)
            run.assert_not_called()

    def test_reasons_not_to_install(self):
        e, no = troll_apps.entry("blender", SHARE), lambda: False
        self.assertIsNone(troll_apps.can_install(e, no, False, free_mb=10_000))
        self.assertIn("STOP", troll_apps.can_install(e, lambda: True, False, free_mb=10_000))
        self.assertIn("Offline", troll_apps.can_install(e, no, True, free_mb=10_000))
        self.assertIn("room", troll_apps.can_install(e, no, False, free_mb=100))
        self.assertIn("cannot install", troll_apps.can_install(troll_apps.entry("tailscale", SHARE), no, False))

    def test_an_unreadable_core_counts_as_stopped(self):
        with patch.object(troll_apps, "READY", "/nonexistent"), patch.object(troll_apps, "STOP_MARKER", "/nonexistent"):
            self.assertTrue(troll_apps.core_stopped())

    def test_download_must_be_the_reviewed_bytes(self):
        data = b"x" * 1000
        for size, digest, stopped in ((1000, "0" * 64, False), (999, hashlib.sha256(data).hexdigest(), False),
                                      (1000, hashlib.sha256(data).hexdigest(), True)):
            with tempfile.TemporaryDirectory() as tmp, patch.object(
                    troll_apps.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(data)):
                with self.assertRaises(troll_apps.Refused):
                    troll_apps.fetch("https://x/y", size, digest, Path(tmp, "f"), lambda: stopped)

    @unittest.skipUnless(LINUX, "Linux")
    def test_stop_ends_a_running_install(self):
        with self.assertRaisesRegex(troll_apps.Refused, "STOP"):
            troll_apps.run(["sleep", "60"], lambda: True)

    @unittest.skipUnless(LINUX, "Linux")
    def test_appimage_install_and_remove(self):
        image = b"#!/bin/sh\nmkdir -p squashfs-root && printf '#!/bin/sh\\n' > squashfs-root/AppRun\n"
        e = dict(troll_apps.entry("t3code", SHARE), size=len(image), sha256=hashlib.sha256(image).hexdigest())
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}), patch.object(
                troll_apps.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(image)):
            troll_apps.install(e, stopped=lambda: False)
            menu = Path(tmp, "applications/troll-app-t3code.desktop")
            self.assertTrue(Path(tmp, "troll-apps/t3code/AppRun").exists() and "AppRun" in menu.read_text())
            self.assertFalse(Path(tmp, "troll-apps/t3code.part").exists())
            troll_apps.remove(e)
            self.assertFalse(menu.exists() or Path(tmp, "troll-apps/t3code").exists())

    def test_trollie_opens_only_listed_apps_from_the_home_folder(self):
        tool = module(LIB / "troll-open.py")

        def info(name, folder):
            return types.SimpleNamespace(get_id=lambda: name, get_filename=lambda: folder + name,
                                         should_show=lambda: True, get_display_name=lambda: name)
        listed = "md.obsidian.Obsidian.desktop"
        self.assertEqual(tool.installed([info(listed, "/tmp/")], own={listed}, own_folders=("/h/flatpak/",)), {})
        self.assertEqual(tool.installed([info(listed, "/h/flatpak/")]), {})
        found = tool.installed([info("md.obsidian.Obsidian.desktop", "/h/flatpak/"), info("evil.desktop", "/h/flatpak/")],
                               own={"md.obsidian.Obsidian.desktop"}, own_folders=("/h/flatpak/",))
        self.assertEqual(list(found), ["md.obsidian.Obsidian.desktop"])


class Desk(unittest.TestCase):
    def test_install_needs_the_owners_button(self):
        with patch.object(troll_desk.troll_apps, "installed", return_value=[]), \
                patch.object(troll_desk, "install_state", return_value=None), patch.object(troll_desk, "start") as start:
            got = troll_desk.answer("info obsidian", SHARE)
            self.assertIn(["Yes, install Obsidian", "install obsidian"], got["choices"])
            self.assertIn("Proprietary", got["say"])
            start.assert_not_called()

    def test_offline_refuses_an_install(self):
        with patch.object(troll_desk, "switch_state", return_value="offline"), \
                patch.object(troll_desk.troll_apps, "core_stopped", return_value=False), \
                patch.object(troll_desk.troll_apps, "installed", return_value=[]), \
                patch.object(troll_desk, "install_state", return_value=None), patch.object(troll_desk, "start") as start:
            self.assertIn("Offline", troll_desk.answer("install obsidian", SHARE)["say"])
            start.assert_not_called()

    def test_the_state_is_never_guessed(self):
        self.assertIsNone(troll_desk.switch_state("/nonexistent"))
        self.assertIn("cannot promise", troll_desk.net_words(None, True))
        self.assertIn("no network", troll_desk.net_words("online", False))
        self.assertTrue(troll_desk.net_words("offline", True).startswith("Offline"))

    def test_seven_days_and_the_fix_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, today = Path(tmp, "s.jsonl"), date(2027, 1, 7)
            for day, kind, why in ((1, "used", ""), (2, "back", "no camera"), (3, "used", ""), (3, "used", ""), (4, "used", "")):
                troll_desk.log(kind, why, path, date(2027, 1, day))
            with path.open("a") as f:
                f.write('\n{"day": "2027-0')  # the power went
            troll_desk.log("used", "", path, today)
            rows = troll_desk.log_rows(path)
            self.assertEqual(sum(r["kind"] == "used" for r in rows), 4)
            text = troll_desk.progress(rows, today)
            self.assertTrue(text.startswith("3 of 7 days on Troll OS since you last went back."), text)
            self.assertIn("- no camera", text)
            self.assertIn("never changes which system starts first", text)

    def test_windows_volumes(self):
        tree = {"blockdevices": [{"path": "/dev/nvme0n1", "fstype": None, "children": [
            {"path": "/dev/nvme0n1p3", "fstype": "ntfs", "label": "Windows", "size": 500 << 30, "mountpoints": [None]},
            {"path": "/dev/nvme0n1p4", "fstype": "ntfs", "label": "Recovery", "size": 500 << 20, "mountpoints": [None]},
            {"path": "/dev/nvme0n1p5", "fstype": "BitLocker", "size": 200 << 30, "mountpoints": [None]},
            {"path": "/dev/nvme0n1p6", "fstype": "BitLocker", "size": 100 << 30, "children": [
                {"path": "/dev/dm-1", "fstype": "ntfs", "label": "Data", "size": 100 << 30, "mountpoints": ["/media/i/Data"]}]}]}]}
        rows = troll_desk.volumes(tree)
        self.assertEqual([(r[0], r[1], r[4]) for r in rows], [
            ("/dev/nvme0n1p3", "Windows", False), ("/dev/nvme0n1p5", "BitLocker drive", True), ("/dev/dm-1", "Data", False)])
        got = troll_desk.windows_reply(rows)
        self.assertIn("recovery key", got["say"])
        self.assertIn(["Open Data", "drive /dev/dm-1"], got["choices"])

    def test_dialog_page(self):
        import troll_desk_ui
        home = module(LIB / "troll-home.py")

        class Kiosk:
            def __init__(self, Gtk, GLib, parent, *rest):
                self._gtk, self._stack, self._profiles, self._intent = Gtk, MagicMock(), MagicMock(), MagicMock()
                self._idle, self.dialog = (lambda fn: fn()), MagicMock()
                self._intent.closed.is_set.return_value = False

            def _app_review(self, request, modality):
                return False

            def _work(self, action, done):
                done(action())

        asked = []
        with patch.object(home.threading, "Thread", lambda target, **k: types.SimpleNamespace(start=target)), \
                patch.object(home, "opener", lambda line, sock: asked.append(line) or (
                    {"ok": True, "apps": [{"id": "s.desktop", "name": "Obsidian"}]} if line == "list"
                    else {"ok": True, "say": "hi", "choices": [["Yes", "remove blender"]]})):
            gtk = MagicMock()
            window = troll_desk_ui.with_desk(home.with_apps(Kiosk, "/s"))(gtk, MagicMock(), MagicMock(), "", None, None)
            self.assertEqual(window._desk_names, {"Obsidian": "s.desktop"})
            self.assertTrue(window._app_review("remove blender", "keyboard"))
            self.assertEqual(asked[-1], "desk remove-ask blender")
            window._intent._exchange.return_value = {"offline_switch": True}
            self.assertTrue(window._app_review("go offline", "keyboard"))
            window._intent._exchange.assert_called_once_with("/api/system/offline-switch", {"enabled": True})
            window._intent._exchange.reset_mock()
            self.assertTrue(window._app_review("go online", "keyboard"))
            window._intent._exchange.assert_not_called()  # going online takes a second, separate button
            self.assertFalse(window._app_review("make me a song", "keyboard"))


class Scenes(unittest.TestCase):
    def test_windows_scenes_come_over_without_touching_the_drive(self):
        with tempfile.TemporaryDirectory() as tmp:
            drive, out = Path(tmp, "win"), Path(tmp, "out")
            scenes = drive / "Users/Ian/AppData/Roaming/obs-studio/basic/scenes"
            scenes.mkdir(parents=True)
            (drive / "Studio/Art").mkdir(parents=True)
            (drive / "Studio/Art/Logo.PNG").write_bytes(b"p")
            source = scenes / "Show.json"
            source.write_text(json.dumps({"name": "Show", "sources": [
                {"id": "image_source", "name": "logo", "settings": {"file": "D:/studio/art/logo.png"}},
                {"id": "ffmpeg_source", "name": "clip", "settings": {"local_file": "D:\\gone\\clip.mp4"}},
                {"id": "image_source", "name": "up", "settings": {"file": "D:/../../etc/passwd"}},
                {"id": "dshow_input", "name": "Cam 1", "settings": {}}]}), "utf-8")
            before = source.read_bytes()
            text = troll_obs.bring([str(drive)], out)
            new = json.loads((out / "Show from Windows.json").read_text("utf-8"))
            self.assertEqual(new["sources"][0]["settings"]["file"], str(drive / "Studio/Art/Logo.PNG"))
            self.assertIn("D:\\gone\\clip.mp4", text)
            self.assertIn("D:/../../etc/passwd", text)
            self.assertIn("Cam 1 (camera)", text)
            self.assertEqual(source.read_bytes(), before)
            self.assertIn("already here", troll_obs.bring([str(drive)], out))


class Copy(unittest.TestCase):
    tool = module(LIB / "troll-copy.py")

    def test_whole_files_only_and_nothing_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.tool, "SPARE", 0):
            source = Path(tmp, "clip.mp4")
            with source.open("wb") as f:
                f.truncate(40 << 20)  # past the old 8 MiB limit
            out = Path(tmp, "to")
            first, second = self.tool.copy(source, out), self.tool.copy(source, out)
            self.assertEqual((first.name, second.name, first.stat().st_size), ("clip.mp4", "clip (2).mp4", 40 << 20))
            with self.assertRaisesRegex(self.tool.troll_apps.Refused, "STOP"):
                self.tool.copy(source, out, lambda: True)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["clip (2).mp4", "clip.mp4"])


class Offline(unittest.TestCase):
    def test_real_pc_rules_cut_every_program_and_the_sealed_ones_are_unchanged(self):
        mod = policy()
        self.assertNotIn("offline-all", mod.rules(True))
        self.assertNotIn("offline-all", mod.rules(False, True))
        rules = mod.rules(True, True)
        self.assertIn('oifname != "lo" counter drop comment "offline-all"', rules)
        self.assertIn("hook forward priority -150; policy drop", rules)

    def test_drop_ins(self):
        etc = HERE / "overlay/etc/systemd/system"
        self.assertIn("HX_OFFLINE_ALL=/run/troll-net/state", (etc / "hexgenie-host-policy.service.d/troll.conf").read_text())
        self.assertIn("Requires=hexgenie-host-policy.service", (etc / "NetworkManager.service.d/troll.conf").read_text())
        self.assertIn("ExecStop=\nExecStop=-/usr/sbin/nft destroy table inet troll_firewall",
                      (etc / "nftables.service.d/troll.conf").read_text())

    @unittest.skipUnless(have("nft", "unshare", "ip"), "needs Linux with nft")
    def test_offline_drops_a_normal_program_beside_the_firewall(self):
        """Own user and network namespace: the image's firewall and the switch's rules, loaded for real."""
        mod = policy()
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("off", mod.rules(True, True)), ("on", mod.rules(False, True))):
                Path(tmp, name).write_text(text)
            # uid 880 (the Scout) has no mapping in here; the rule's number is what is checked.
            firewall = HERE / "overlay/etc/nftables.conf"
            send = "python3 -c \"import socket; socket.socket(2, 2).sendto(b'x', ('10.9.0.2', 9))\""
            script = f"""set -e
ip link set lo up; ip link add d0 type dummy; ip addr add 10.9.0.1/24 dev d0; ip link set d0 up
nft -f {firewall}
nft -f {tmp}/on; {send} && echo online-sent
nft -f {tmp}/off; {send} 2>/dev/null && echo offline-LEAKED || echo offline-blocked
python3 -c "import socket; s=socket.socket(2, 2); s.bind(('127.0.0.1', 0)); s.sendto(b'x', s.getsockname()); s.recv(1)" && echo loopback-works
nft -f {tmp}/off; nft destroy table inet troll_firewall; {send} 2>/dev/null && echo LEAKED || echo still-blocked
nft -f {tmp}/on; {send} && echo online-again
"""
            got = subprocess.run(["unshare", "-Urn", "bash", "-c", script], env=ENV, capture_output=True, text=True, timeout=60)
            self.assertEqual(got.stdout.split(), ["online-sent", "offline-blocked", "loopback-works", "still-blocked",
                                                  "online-again"], got.stdout + got.stderr)


@unittest.skipUnless(have("mkntfs", "ntfs-3g", "ntfscp", "unshare"), "needs Linux with ntfs-3g")
class WindowsImage(unittest.TestCase):
    def test_read_only_mount_leaves_the_image_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, mnt = Path(tmp, "w.img"), Path(tmp, "m")
            mnt.mkdir()
            with image.open("wb") as f:
                f.truncate(32 << 20)
            Path(tmp, "note.txt").write_text("from windows")
            run = lambda *a: subprocess.run(a, env=ENV, check=True, capture_output=True, text=True, timeout=60)
            run("mkntfs", "-F", "-Q", str(image))
            run("ntfscp", str(image), f"{tmp}/note.txt", "note.txt")
            digest = lambda: hashlib.sha256(image.read_bytes()).hexdigest()

            def mounted(options, then):
                return subprocess.run(["unshare", "-Urm", "--map-auto", "bash", "-c",
                                       f"ntfs-3g -o {options} {image} {mnt} && {{ {then}; }}; rc=$?; umount {mnt}; sleep 1; exit $rc"],
                                      env=ENV, capture_output=True, text=True, timeout=60)
            before = digest()
            got = mounted("ro", f"cat {mnt}/note.txt; touch {mnt}/written 2>/dev/null && echo WROTE || echo refused")
            self.assertEqual(got.stdout.split(), ["from", "windowsrefused"], got.stdout + got.stderr)
            self.assertEqual(digest(), before)
            got = mounted("rw", f"touch {mnt}/written")  # positive control: a writable mount does change it
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertNotEqual(digest(), before)


@unittest.skipUnless(have("flatpak", "bwrap"), "needs Linux with flatpak")
class Flatpaks(unittest.TestCase):
    def test_install_run_and_remove_from_a_small_local_source(self):
        proof = module(HERE / "proof/usr/libexec/hexgenie/test/gap-apps-proof.py")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(ENV, HOME=tmp, XDG_DATA_HOME=f"{tmp}/data", XDG_CACHE_HOME=f"{tmp}/cache",
                       XDG_RUNTIME_DIR=f"{tmp}/run", FLATPAK_USER_DIR=f"{tmp}/data/flatpak",
                       FLATPAK_SYSTEM_DIR=f"{tmp}/system", FLATPAK_BWRAP=shutil.which("bwrap", path=ENV["PATH"]))
            if TOOLS:
                env["FLATPAK_TRIGGERSDIR"] = f"{tmp}/none"
            os.mkdir(f"{tmp}/run", 0o700)
            with patch.dict(os.environ, env):
                repo = proof.make_test_repo(Path(tmp, "src"))
                subprocess.run(["flatpak", "remote-add", "--user", "--no-gpg-verify", "hxtest", str(repo)], check=True, timeout=60)
                troll_apps.install(proof.TEST_ENTRY, stopped=lambda: False, source="hxtest")
                self.assertIn(proof.TEST_APP, troll_apps.flatpaks())
                menu = Path(tmp, "data/flatpak/exports/share/applications", proof.TEST_APP + ".desktop")
                self.assertTrue(menu.exists())
                got = subprocess.run(["flatpak", "run", "--user", proof.TEST_APP, "ran-inside"], capture_output=True,
                                     text=True, timeout=60)
                self.assertIn("ran-inside", got.stdout, got.stderr)
                troll_apps.remove(proof.TEST_ENTRY)
                self.assertNotIn(proof.TEST_APP, troll_apps.flatpaks())
                self.assertFalse(menu.exists())


class StartWithWindows(unittest.TestCase):
    def test_on_and_off(self):
        tool = module(HERE.parents[2] / "tools/start_with_windows.py")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(tool.main(["status"], tmp), "Off.")
            tool.main(["on"], tmp)
            self.assertIn("desktop_launcher --open-browser", Path(tmp, tool.NAME).read_text())
            self.assertEqual(tool.main(["status"], tmp), "On.")
            tool.main(["off"], tmp)
            self.assertFalse(Path(tmp, tool.NAME).exists())


if __name__ == "__main__":
    unittest.main()
