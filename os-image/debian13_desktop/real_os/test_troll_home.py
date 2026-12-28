"""Trollie as the GNOME home screen: the parts that can be proved without the virtual PC. The picture itself is NOT_RUN here.

  python3 -B -m unittest test_troll_home.py -v      (Linux; the sandbox test needs a systemd user session)
"""
import configparser
import copy
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "overlay"
LIB = OVERLAY / "usr/libexec/hexgenie"
KIOSK = HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"
sys.path[:0] = [str(HERE), str(HERE.parent), str(KIOSK)]
LINUX = sys.platform == "linux"
TOOLS = os.environ.get("HX_TEST_TOOLS")  # a folder with Debian's getfacl, setfacl and dconf, if the machine lacks them
if TOOLS:
    os.environ["PATH"] += os.pathsep + TOOLS


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def units():
    return [*(OVERLAY / "etc/systemd/user").glob("troll*"), *(OVERLAY / "etc/systemd/system").glob("troll*")]


class Door(unittest.TestCase):
    door = module(LIB / "troll-door.py") if LINUX else None

    @unittest.skipUnless(LINUX, "Linux")
    def test_only_a_person_at_the_screen(self):
        me = {"Class": "user", "Type": "wayland", "Remote": "no", "User": "1000"}
        self.assertEqual(self.door.allowed(me), 1000)
        for bad in ({"Class": "greeter"}, {"Type": "tty"}, {"Remote": "yes"}, {"User": "0"}, {"User": "113"},
                    {"User": "60578"}, {"Class": "manager"}):
            self.assertIsNone(self.door.allowed({**me, **bad}), bad)
        self.assertIsNone(self.door.allowed({}))

    @unittest.skipUnless(LINUX and shutil.which("setfacl"), "needs setfacl")
    def test_acl_names_one_person_and_is_taken_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder, token = Path(tmp, "run"), Path(tmp, "run/coordinator.json")
            folder.mkdir(mode=0o750)
            token.write_text("{}"); token.chmod(0o600)
            grants = ((str(folder), "--x"), (str(token), "r--"), (tmp + "/missing", "r--"))
            named = lambda p: re.findall(r"(?m)^user:\d+:.*$", self.door.ask("getfacl", "-cpn", str(p)))
            self.assertTrue(self.door.apply(4001, grants))
            self.assertFalse(self.door.apply(4001, grants), "a second run must change nothing, or the path unit loops")
            self.assertEqual((named(folder), named(token)), (["user:4001:--x"], ["user:4001:r--"]))
            token.chmod(0o600)  # what the core does right after writing: this masks the entry
            self.assertTrue(self.door.apply(4001, grants), "a masked entry is not an open door")
            self.assertEqual(named(token), ["user:4001:r--"])
            self.assertTrue(self.door.apply(4002, grants))
            self.assertEqual((named(folder), named(token)), (["user:4002:--x"], ["user:4002:r--"]))
            self.assertTrue(self.door.apply(None, grants))
            self.assertEqual((named(folder), named(token)), ([], []))
            self.assertEqual((folder.stat().st_mode & 0o777, token.stat().st_mode & 0o777), (0o750, 0o600))


class Opener(unittest.TestCase):
    tool = module(LIB / "troll-open.py")

    def info(self, name, folder="/usr/share/applications/", show=True):
        return types.SimpleNamespace(get_id=lambda: name, get_filename=lambda: folder + name,
                                     should_show=lambda: show, get_display_name=lambda: name.split(".")[0].title())

    def test_only_installed_shown_system_apps(self):
        apps = self.tool.installed([
            self.info("firefox-esr.desktop"), self.info("hidden.desktop", show=False), self.info("troll-home.desktop"),
            self.info("mine.desktop", "/home/a/.local/share/applications/"), self.info("-x.desktop")])
        self.assertEqual(list(apps), ["firefox-esr.desktop"])
        ran = []
        run = lambda path: ran.append(path) or True
        self.assertEqual(self.tool.answer("open firefox-esr.desktop", apps, run), {"ok": True})
        self.assertEqual(ran, ["/usr/share/applications/firefox-esr.desktop"])
        for line in ("open /usr/bin/id", "open mine.desktop", "open firefox-esr.desktop --x", "open  firefox-esr.desktop",
                     "firefox-esr.desktop", "run firefox-esr.desktop", "open", "", "list x"):
            self.assertEqual(self.tool.answer(line, apps, run), {"ok": False, "error": "not_installed"}, line)
        self.assertEqual(len(ran), 1)
        self.assertEqual(self.tool.answer("open firefox-esr.desktop", apps, lambda p: False)["error"], "did_not_start")
        self.assertEqual(self.tool.answer("list", apps)["apps"], [{"id": "firefox-esr.desktop", "name": "Firefox-Esr"}])


class Home(unittest.TestCase):
    def test_kiosk_is_reused_with_the_persons_own_folders(self):
        # A fresh interpreter: the kiosk modules keep their paths as module constants.
        code = """
import importlib.util, json, sys
s = importlib.util.spec_from_file_location("troll_home", sys.argv[1]); m = importlib.util.module_from_spec(s)
sys.dont_write_bytecode = True; s.loader.exec_module(m); m.HERE = sys.argv[2]; sys.path.insert(0, sys.argv[2])
k = m.load_kiosk("/run/user/1000/troll-home", "/home/me", "/run/user/1000")
import kiosk_files, kiosk_gate_ipc, kiosk_playback, kiosk_intent
seen = {}
m.subprocess.Popen = lambda *a, **kw: seen.update(kw)
kiosk_playback.subprocess.Popen(["pw-play"], env={"LANG": "C", "XDG_RUNTIME_DIR": "/run/hexgenie/xdg"})
print(json.dumps([k.STATE_FILE, k.RELOAD_FLAG, k.INTENT_FOCUS_FLAG, k.READY_FILE, k.URI, kiosk_files._HOME.as_posix(),
                  kiosk_gate_ipc.GATE_SOCK, seen["env"]["XDG_RUNTIME_DIR"], kiosk_intent.READY_FILE]))
"""
        out = subprocess.run([sys.executable, "-B", "-c", code, str(LIB / "troll-home.py"), str(KIOSK)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        mine = "/run/user/1000/troll-home/"
        self.assertEqual(json.loads(out.stdout), [
            mine + "kiosk-state.json", mine + "kiosk-reload", mine + "kiosk-focus-intent", "/run/hexgenie/coordinator.json",
            "file:///usr/lib/hexgenie/interface/genesis/HomeRoom.html", "/home/me", mine + "kiosk-gate.sock",
            "/run/user/1000", "/run/hexgenie/coordinator.json"])

    def test_apps_page_opens_what_was_typed_or_chosen(self):
        from unittest.mock import MagicMock
        home, asked, closed = module(LIB / "troll-home.py"), [], []

        class Kiosk:  # what the page uses of the kiosk's own window
            def __init__(self, Gtk, GLib, parent, *rest):
                self._gtk, self._stack, self._profiles, self._intent = Gtk, MagicMock(), MagicMock(), MagicMock()
                self._idle, self.dialog = (lambda fn: fn()), MagicMock()
                self._intent.closed.is_set.return_value = False
                self.dialog.destroy.side_effect = lambda: closed.append(1)

        window = home.with_apps(Kiosk, "/sock")(MagicMock(), MagicMock(), None, "", None, None)
        window._ask_opener = lambda line, done: (asked.append(line), done({"ok": "bad" not in line}))
        rows = [types.SimpleNamespace(app={"id": i, "name": n}) for i, n in
                (("n.desktop", "Nvidia Settings"), ("s.desktop", "Settings"), ("bad.desktop", "Broken"))]
        window._apps_list.get_children.return_value = rows
        for text in ("", "zzz", "settings"):
            window._apps_find.get_text.return_value = text
            window._open_first()
        self.assertEqual((asked, len(closed)), (["open s.desktop"], 1))
        window._open_app(rows[2].app)
        self.assertEqual(len(closed), 1, "a failed app keeps the page and says so")

    @unittest.skipUnless(LINUX, "Linux")
    def test_opener_socket_client(self):
        home = module(LIB / "troll-home.py")
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server:
            server.bind(tmp + "/s"); server.listen()
            got = []

            def serve():
                c, _ = server.accept()
                with c:
                    got.append(c.recv(99)); c.sendall(b'{"ok": true}\n')
            threading.Thread(target=serve, daemon=True).start()
            self.assertEqual(home.opener("open a.desktop", tmp + "/s"), {"ok": True})
            self.assertEqual(got, [b"open a.desktop\n"])


class Sandbox(unittest.TestCase):
    """The shipped unit file with only its program replaced, started by the real systemd user manager."""

    @unittest.skipUnless(LINUX and subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True).returncode == 0
                         if LINUX else False, "needs a systemd user session")
    def test_sealed_and_restarted_then_left_alone(self):
        run = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        name, there = "troll-test-home", run / "systemd/user"
        there.mkdir(parents=True, exist_ok=True)
        report = run / name / "report.json"
        probe = f"""import json, os, socket, time
def can(path):
    s = socket.socket(socket.AF_UNIX)
    try: s.connect(path); return True
    except OSError: return False
def write(path):
    try: open(path, "w").close(); os.remove(path); return True
    except OSError: return False
def inet():
    try: socket.socket(socket.AF_INET); return True
    except OSError: return False
rt = os.environ["XDG_RUNTIME_DIR"]
row = dict(pid=os.getpid(), net=[r.split(":")[0].strip() for r in open("/proc/self/net/dev").readlines()[2:]], inet=inet(),
    bus=can(rt + "/bus"), manager=can(rt + "/systemd/private"), system_bus=can("/run/dbus/system_bus_socket"),
    opener=can({str(run / (name + '.sock'))!r}), home=write(os.path.expanduser("~/.troll-test")), root=write(rt + "/.troll-test"),
    data=write(os.environ["XDG_DATA_HOME"] + "/x"), cache=write(os.environ["XDG_CACHE_HOME"] + "/x"), uid=os.getuid())
p = os.environ["RUNTIME_DIRECTORY"] + "/report.json"
open(p + ".t", "w").write(json.dumps(row)); os.replace(p + ".t", p)
time.sleep(600)
"""
        text = (OVERLAY / "etc/systemd/user/troll-home.service").read_text()
        text = text.replace("/usr/libexec/hexgenie/troll-home.py", f"/usr/bin/python3 -Ic 'exec(open(\"{run}/{name}.py\").read())'")
        text = text.replace("troll-home-stopped", name + "-stopped").replace("Directory=troll-home", "Directory=" + name)
        text = text.replace("%S/troll-home", f"%S/{name}").replace("%C/troll-home", f"%C/{name}").replace("RestartSec=2", "RestartSec=0")
        ctl = lambda *a: subprocess.run(["systemctl", "--user", *a], capture_output=True, text=True, timeout=30)
        show = lambda unit, prop: ctl("show", "-p", prop, "--value", unit).stdout.strip()

        def wait(check, seconds=30):
            end = time.monotonic() + seconds
            while not check() and time.monotonic() < end:
                time.sleep(0.1)
            self.assertTrue(check(), ctl("status", name).stdout)

        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(run / (name + ".sock"))); server.listen()
            try:
                (run / (name + ".py")).write_text(probe)
                (there / (name + ".service")).write_text(text)
                (there / (name + "-stopped.service")).write_text("[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/bin/true\n")
                ctl("daemon-reload")
                self.assertEqual(ctl("start", name).returncode, 0)
                wait(report.exists)
                row = json.loads(report.read_text())
                self.assertEqual({k: row[k] for k in row if k != "pid"}, dict(
                    net=["lo"], inet=False, bus=False, manager=False, system_bus=False, opener=True,
                    home=False, root=False, data=True, cache=True, uid=os.getuid()))
                pid = lambda: show(name, "MainPID")
                for sig in ("SIGKILL", "SIGTERM", "SIGKILL"):
                    old = pid()
                    ctl("kill", "--kill-whom=main", "-s", sig, name)
                    wait(lambda: pid() not in ("0", old))
                self.assertNotEqual(show(name + "-stopped", "ActiveState"), "active", "the message comes only at the end")
                ctl("kill", "--kill-whom=main", "-s", "SIGKILL", name)
                wait(lambda: show(name, "ActiveState") == "failed")
                wait(lambda: show(name + "-stopped", "ActiveState") == "active")
                self.assertNotEqual(ctl("start", name).returncode, 0, "no endless loop")
                ctl("reset-failed", name)  # what Super+Home does
                self.assertEqual(ctl("start", name).returncode, 0)
            finally:
                ctl("stop", name, name + "-stopped"); ctl("reset-failed", name)
                for f in there.glob(name + "*"):
                    f.unlink()
                (run / (name + ".sock")).unlink(); (run / (name + ".py")).unlink(missing_ok=True)
                ctl("daemon-reload")
                for d in (".local/state", ".cache"):
                    shutil.rmtree(Path.home() / d / name, ignore_errors=True)


class Settings(unittest.TestCase):
    def test_text_and_units(self):
        for unit in units():
            self.assertNotIn("DynamicUser", unit.read_text("utf8"))
        for f in [*OVERLAY.rglob("*"), HERE / "builder.sh"]:
            if f.is_file() and f.suffix != ".png":
                self.assertNotIn("\u2014", f.read_text("utf8"), f)
        desktop = configparser.ConfigParser(interpolation=None)
        desktop.read(OVERLAY / "usr/share/applications/troll-home.desktop", "utf8")
        name = re.search(r'NAME = "([^"]+)"', (LIB / "troll-home.py").read_text("utf8"))[1]
        self.assertEqual(desktop["Desktop Entry"]["StartupWMClass"], name)

    def test_png_survives_packaging(self):
        import build
        rows = build.tree(OVERLAY)
        for path, (blob, _) in rows.items():
            if path.endswith(".png"):  # every chunk checksum, so a line-ending change anywhere is caught
                at = 8
                while at < len(blob):
                    size = int.from_bytes(blob[at:at + 4], "big")
                    self.assertEqual(zlib.crc32(blob[at + 4:at + 8 + size]), int.from_bytes(blob[at + 8 + size:at + 12 + size], "big"), path)
                    at += 12 + size
        self.assertTrue(rows["usr/share/troll-os/wallpaper.png"][0].startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(rows["usr/share/troll-os/wallpaper.png"][0], (OVERLAY / "usr/share/troll-os/wallpaper.png").read_bytes())

    @unittest.skipUnless(LINUX and shutil.which("dconf") and shutil.which("gsettings"), "needs dconf")
    def test_dconf_values_are_read_by_the_real_schemas(self):
        with tempfile.TemporaryDirectory() as tmp:
            for db in ("troll", "troll-look"):
                subprocess.run(["dconf", "compile", f"{tmp}/{db}", str(OVERLAY / f"etc/dconf/db/{db}.d")], check=True)
            Path(tmp, "profile").write_text(f"file-db:{tmp}/troll\nfile-db:{tmp}/troll-look\n")
            env = {**os.environ, "DCONF_PROFILE": tmp + "/profile", "GSETTINGS_BACKEND": "dconf"}
            if os.environ.get("HX_TEST_SCHEMAS"):
                env["GSETTINGS_SCHEMA_DIR"] = os.environ["HX_TEST_SCHEMAS"]
            keys = configparser.ConfigParser(interpolation=None)
            keys.optionxform = str
            keys.read(sorted((OVERLAY / "etc/dconf/db").glob("*/*")), "utf8")
            seen = 0
            for path in keys.sections():
                schema = path.replace("/", ".")
                if "custom-keybindings" in path:
                    schema = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:/" + path + "/"
                for key, want in keys[path].items():
                    got = subprocess.run(["gsettings", "get", schema, key], env=env, capture_output=True, text=True)
                    self.assertEqual((got.returncode, got.stdout.strip().replace("uint32 ", "")),
                                     (0, want.replace("uint32 ", "")), f"{schema} {key} {got.stderr}")
                    seen += 1
            self.assertGreater(seen, 25)


class Verdict(unittest.TestCase):
    """Every check must be able to fail."""
    T, S = "troll-home.desktop", "org.gnome.Settings.desktop"

    def good(self):
        win = lambda app, w=1280, h=800, focus=True: {"app-id": app, "width": w, "height": h, "has-focus": focus, "is-hidden": False}
        full = [win(self.T)]
        over = [win(self.T, focus=False), win(self.S, 900, 600)]
        no = {"ok": False, "error": "not_installed"}
        return {"home": {
            "uid": 1000, "shell": "900", "screen": [1280, 800], "windows": full, "windows_app": over, "windows_key": full,
            "windows_menu": over, "windows_back": full, "windows_again": full,
            "page": {"room": "true", "frames": 9, "ok": True, "live": True, "uri": "file:///x/HomeRoom.html"},
            "net": {"procs": [{"comm": "troll-home.py", "uid": 1000, "net": ["lo"]},
                              {"comm": "WebKitWebProces", "uid": 1000, "net": ["lo"]}], "web": 6, "bus_hidden": True},
            "token": {"person": 0, "other": 1, "other_socket": 7, "named": ["user:1000:r--"]},
            "open": {"listed": [], "reply": {"ok": True}, "refused": [no] * 4},
            "after_kill": {"old": 5, "new": 6, "live": True},
            "crash_loop": {"state": "failed", "notice": "success", "shell": "900", "windows": []},
            "look": {"name": "Troll OS", "id": "debian", "wallpaper": "'file:///usr/share/troll-os/wallpaper.png'",
                     "idle": "uint32 900", "lock": "true"}}}

    LIBS = ("fontTools", "ml_dtypes", "networkx", "onnx", "cv2", "shapely", "google.protobuf", "typing_extensions")

    def update(self, later=False):
        """What one start reports about the update."""
        door = "The AI core has no internet on purpose"
        return {"libs": {"numpy": ["2.2.4", "/usr/lib/python3/dist-packages/numpy/__init__.py"],
                         **{n: ["1", f"/usr/lib/hexgenie/vendor/{n}/__init__.py"] for n in self.LIBS}},
                "tuning": {"paused_at_start": later, "saved": None if later else True, "paused": True, "message": "Self-tuning is paused."},
                "rows": {f"HIVE-{n}": "needs a model" for n in (*range(663, 671), *range(716, 721))},
                "ability": {"state": "done", "output": '{"clearance": 1.5, "text_fits": true}'},
                "scout": {"says": door, "seconds": 1}, "page_scout": door + " WHAT I AM LOOKING FOR Punctuation",
                "page_tuning": "Self-tuning is paused. What I may tune",
                "refused": [["POST", "/x", False]] * 4 + [["GET", "/api/show/scout", True]], "home_again": {"old_page": False, "frames": 9},
                "flight_at_start": [0, "9 first" if later else "0 "], "flight_at_end": [0, "9 first" if later else "7 first"],
                "kept_on": ["/dev/mapper/troll-state"] * 4}

    def test_update_verdict(self):
        import build
        failed = lambda *u: [k for k, v in build.update_checks([{"update": x} for x in u]).items() if not v]
        good = [self.update(), self.update(True)]
        self.assertEqual(failed(*good), [])
        self.assertEqual(failed({}, {}), list(build.update_checks([])))
        self.assertFalse(any(build.update_checks([]).values()), "no facts, no pass")
        breaks = {
            "new_libraries_in_the_core": lambda u: u["libs"].update(onnx=["1", "/usr/lib/python3/dist-packages/onnx/__init__.py"]),
            "new_ability_runs": lambda u: u["ability"].update(output='{"clearance": 1.5, "text_fits": false}'),
            "all_new_abilities_run_their_example": lambda u: u["rows"].update({"HIVE-650": "OSError()"}),
            "self_tuning_page_open": lambda u: u.update(page_tuning="Looking"),
            "scout_page_open": lambda u: u.update(page_scout="Looking"),
            "scout_says_why_at_once": lambda u: u["scout"].update(seconds=90),
            "page_reads_only_its_list": lambda u: u["refused"].__setitem__(0, ["POST", "/x", True]),
            "home_room_opens_again": lambda u: u.update(home_again={"old_page": False, "frames": 0}),
            "tuning_setting_kept": lambda u: u["tuning"].update(paused=False),
            "flight_record_kept": lambda u: u.update(flight_at_end=[0, "0 "]),
            "kept_in_the_persons_storage": lambda u: u["kept_on"].__setitem__(1, "/dev/nvme0n1p3")}
        self.assertEqual(list(breaks), list(build.update_checks([])))
        for name, spoil in breaks.items():
            for start in (0, 1):
                bad = copy.deepcopy(good); spoil(bad[start])
                self.assertEqual(name in failed(*bad), not (start and name.startswith("all_new")), (name, start))
        for late, check in ((dict(tuning={**good[1]["tuning"], "paused_at_start": False}), "tuning_setting_kept"),
                            (dict(flight_at_start=[0, "1 other"]), "flight_record_kept")):
            self.assertEqual(failed(good[0], {**good[1], **late}), [check], "it has to come from the start before")
        self.assertEqual(failed(good[0]), ["tuning_setting_kept", "flight_record_kept"], "one start proves nothing about a restart")

    def test_welcome_pages(self):
        import build
        skip = configparser.ConfigParser()
        skip.read(OVERLAY / "etc/gnome-initial-setup/vendor.conf", "utf8")
        self.assertEqual(skip["pages"]["skip"], "privacy")
        self.assertNotIn("privacy", build.PAGES)

    def test_good_passes_and_each_break_is_caught(self):
        import build
        self.assertEqual([k for k, v in build.home_checks(self.good()).items() if not v], [])
        self.assertFalse(any(build.home_checks({}).values()), "no facts, no pass")
        breaks = {
            "trollie_full_screen": lambda h: h["windows"][0].update(width=900),
            "trollie_is_the_person": lambda h: h["net"]["procs"][1].update(uid=990),
            "trollie_ready_from_core": lambda h: h["page"].update(ok=False),
            "trollie_has_no_network": lambda h: h["net"]["procs"][1].update(net=["lo", "ens3"]),
            "token_only_for_the_person": lambda h: h["token"].update(other=0),
            "app_opens_by_id": lambda h: h["windows_app"][1].update({"has-focus": False}),
            "only_installed_apps_open": lambda h: h["open"]["refused"].__setitem__(2, {"ok": True}),
            "key_returns_to_trollie": lambda h: h.update(windows_key=h["windows_app"]),
            "app_opens_from_trollies_menu": lambda h: h.update(windows_menu=h["windows"]),
            "trollie_comes_back": lambda h: h["after_kill"].update(new=5),
            "crash_loop_leaves_desktop": lambda h: h["crash_loop"].update(shell=""),
            "troll_os_look": lambda h: h["look"].update(name="Debian GNU/Linux 13 (trixie)"),
        }
        self.assertEqual(breaks.keys(), build.home_checks({}).keys())
        for name, spoil in breaks.items():
            d = copy.deepcopy(self.good())
            spoil(d["home"])
            self.assertFalse(build.home_checks(d)[name], name)
            d = self.good()
            for key in list(d["home"]):
                less = copy.deepcopy(d); del less["home"][key]
                build.home_checks(less)  # a missing fact is a failure, never a crash

    def test_account_verdict(self):
        import build
        facts = {"who": "tester:x:1000:1000:Troll Tester,,,:/home/tester:/bin/bash", "groups": "tester sudo users", "lang": "en_US.UTF-8",
                 "saved": "LANG=en_US.UTF-8", "zone": "../usr/share/zoneinfo/America/Los_Angeles", "os": "Troll OS, Troll OS, debian",
                 "core": "A=1 LC_ALL=C.UTF-8", "room": '{"phase": "live", "live": true}', "boot": "a", "file": "", "refused": "0", "location": "false"}
        run = {"timed_out": False, "health": {"pass": True, "slot": "A"}, "proof": None, "facts": facts}
        runs = [{**run, "first": ["choose", "new_passphrase", "again", "formatting", "ready"], "seen": [[n, 1] for n in build.PAGES]},
                {**run, "first": ["passphrase"], "seen": [], "facts": {**facts, "boot": "b", "file": build.TEXT, "refused": "1"}}]
        failed = lambda *a: [k for k, v in build.account_checks(*a).items() if not v]
        self.assertEqual(failed(runs, True, True), [])
        self.assertEqual(failed(runs, False, False), ["wrong_password_refused", "windows_drive_unchanged"])
        breaks = {"who": "account_made_and_kept", "groups": "person_can_manage_the_pc", "lang": "language_kept", "saved": "language_kept",
                  "zone": "time_zone_kept", "os": "called_troll_os", "core": "ai_core_language_fixed", "room": "home_room_open",
                  "boot": "really_restarted", "file": "file_kept", "refused": "wrong_password_refused", "location": "location_off"}
        for day in (0, 1):
            for fact, check in breaks.items():
                bad = copy.deepcopy(runs)
                del bad[day]["facts"][fact]
                self.assertEqual(failed(bad, True, True), [check], (day, fact))
        self.assertEqual(build.presses("Az'$ _"), "shift+a z apostrophe shift+4 spc shift+minus")

    def test_keys(self):
        import build
        got = build.keys("meta_l+home a")
        self.assertEqual([[k["data"] for k in c["arguments"]["keys"]] for c in got], [["meta_l", "home"], ["a"]])


if __name__ == "__main__":
    unittest.main()
