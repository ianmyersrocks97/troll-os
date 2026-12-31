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
from unittest.mock import patch
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "overlay"
LIB = OVERLAY / "usr/libexec/hexgenie"
KIOSK = HERE.parent / "rootfs_overlay/usr/libexec/hexgenie"
sys.path[:0] = [str(HERE), str(HERE.parent), str(KIOSK), str(HERE.parents[2])]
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
    return [*(OVERLAY / "etc/systemd/user").glob("troll*"), *(p for p in (OVERLAY / "etc/systemd/system").glob("troll*") if p.is_file())]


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

    @unittest.skipUnless(LINUX, "Linux")
    def test_only_the_first_account_is_the_owner(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            sam, ann = ("sam", 1000, "/home/sam", "$y$x"), ("ann", 1001, "/home/ann", "$y$x")
            f = lambda uid, *rows: self.door.owner_only(uid, home, list(rows))
            self.assertIsNone(f(None, sam))
            self.assertIsNone(f(1000, sam, ann), "two accounts and nothing written down: nobody is guessed")
            self.assertIsNone(f(1000, (*sam[:3], "!")), "no password yet, so the welcome screens are not done")
            self.assertEqual(f(1000, sam), 1000)
            self.assertEqual(json.loads((home / "owner.json").read_text()), {"name": "sam", "uid": 1000})
            self.assertIsNone(f(1001, sam, ann), "another real account at the screen")
            self.assertEqual(f(1000, sam, ann), 1000)
            self.assertIsNone(f(1001, ann), "the owner was removed: nobody inherits")
            self.assertIsNone(f(1000, ("eve", 1000, "/home/eve", "$y$x")), "the number alone is not the owner")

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

        parent = MagicMock()
        window = home.with_apps(Kiosk, "/sock")(MagicMock(), MagicMock(), parent, "", None, None)
        window.dialog.get_transient_for.return_value = parent
        parent.iconify.side_effect = lambda: self.assertEqual(closed, [1])
        window._ask_opener = lambda line, done: (asked.append(line), done({"ok": "bad" not in line}))
        rows = [types.SimpleNamespace(app={"id": i, "name": n}) for i, n in
                (("n.desktop", "Nvidia Settings"), ("s.desktop", "Settings"), ("bad.desktop", "Broken"))]
        window._apps_list.get_children.return_value = rows
        with patch.object(home.tempfile, "NamedTemporaryFile") as present:
            for text in ("", "zzz", "settings"):
                window._apps_find.get_text.return_value = text
                window._open_first()
            self.assertEqual((asked, len(closed)), (["open s.desktop"], 1))
            window._open_app(rows[2].app)
            present.assert_called_once_with(dir=os.path.join("/", "troll-home"), prefix="present-s.desktop-")
        self.assertEqual(len(closed), 1, "a failed app keeps the page and says so")
        parent.iconify.assert_called_once_with()

    @unittest.skipUnless(LINUX, "Linux")
    def test_the_room_says_that_stop_is_on_while_the_core_is_away(self):
        from unittest.mock import MagicMock
        import kiosk_contract
        home, Gtk, win, on = module(LIB / "troll-home.py"), MagicMock(), MagicMock(), [False]
        with patch.object(kiosk_contract, "stop_marked", lambda: on[0]):
            look = home.stop_line(Gtk, win); line = Gtk.Label.return_value
            self.assertIn("The AI restarts after STOP", Gtk.Label.call_args[1]["label"]); win.get_child().reorder_child.assert_called_once_with(line, 0)
            for on[0] in (True, False):
                self.assertTrue(look(), "it goes on looking")
                line.set_visible.assert_called_with(on[0])

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "Unix sockets")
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


    def test_only_a_shown_yes_to_a_search_or_download_reaches_the_download_service(self):
        home, said, core = module(LIB / "troll-home.py"), [], []

        class Line:
            def __init__(self, *_): pass
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def settimeout(self, _): pass
            def connect(self, path):
                if down: raise ConnectionRefusedError
            def sendall(self, data): said.append(json.loads(data))
            def recv(self, _): return b"ok"
        home.socket = types.SimpleNamespace(socket=Line, AF_UNIX=1)
        confirm = home.tell_scout(lambda self, review, how: core.append(how) or "done")
        review = lambda *steps: types.SimpleNamespace(steps=steps)
        download, stop, down = review("Download a/b at revision x"), types.SimpleNamespace(), False
        for shown, given, how in ((download, download, "keyboard"), (download, review("Download evil/x"), "keyboard"),
                                  (download, download, "voice"), (r := review("Make a picture"), r, "pointer"), (stop, stop, "keyboard")):
            self.assertEqual(confirm(types.SimpleNamespace(_review=shown), given, how), "done")
        self.assertEqual(said, [{"yes": "Download a/b at revision x"}])
        down = True
        self.assertEqual(confirm(types.SimpleNamespace(_review=download), download, "keyboard"), "done", "the core still gets its answer")
        self.assertEqual(len(core), 6)
        from scaffold.scout import door
        self.assertTrue(door.LOOK.startswith("Look for new models "))

    @unittest.skipUnless(LINUX, "Linux")
    def test_the_message_goes_away_when_trollie_is_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "bin").mkdir(); Path(tmp, "troll-home").mkdir()
            gdbus = Path(tmp, "bin/gdbus")
            gdbus.write_text('#!/bin/sh\necho "$*" >> "$XDG_RUNTIME_DIR/calls"\necho "(uint32 7,)"\n'); gdbus.chmod(0o755)
            state = Path(tmp, "troll-home/kiosk-state.json")
            state.write_text('{"live": false}')
            run = subprocess.Popen(["bash", str(LIB / "troll-notice.sh")], env={"PATH": f"{tmp}/bin:/usr/bin:/bin", "XDG_RUNTIME_DIR": tmp})
            try:
                time.sleep(2.5)
                self.assertIsNone(run.poll(), "it stays while Trollie is away")
                state.write_text(json.dumps({"live": True}))
                self.assertEqual(run.wait(15), 0)
                calls = Path(tmp, "calls").read_text().splitlines()
                self.assertIn("CloseNotification", calls[-1]); self.assertIn("7", calls[-1])
            finally:
                run.kill()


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

    def test_the_download_service_is_apart_from_everything(self):
        unit = (OVERLAY / "etc/systemd/system/troll-scout.service").read_text("utf8")
        user = (OVERLAY / "etc/sysusers.d/troll-scout.conf").read_text("utf8")
        rules = (OVERLAY / "etc/nftables.conf").read_text("utf8")
        number = re.search(r"(?m)^u hxscout (\d+) ", user)[1]
        self.assertIn(f"meta skuid {number} jump scout", rules)
        self.assertRegex(rules, r"tcp dport 443 accept\n    reject with icmpx admin-prohibited\n")
        self.assertLess(rules.index("fib daddr type != unicast reject"), rules.index("tcp dport 443 accept"))
        dns_rules = re.findall(r"(?m)^ .*dport 53 .*$", rules)
        expected_dns = [f"    ip{v} daddr @dns{n} meta l4proto {{ tcp, udp }} th dport 53 accept"
                        for v, n in (("", 4), ("6", 6))]
        self.assertEqual(sorted(set(dns_rules)), sorted(expected_dns), "only this network's own DNS servers")
        self.assertEqual(len(dns_rules), 4, "scout and hxeco_egress each permit only @dns4 and @dns6 on port 53")
        core = (OVERLAY / "etc/systemd/system/hexgenie-coordinator.service.d/troll.conf").read_text("utf8")
        for text in (unit, core):
            self.assertRegex(text, r"(?m)^InaccessiblePaths=.*-/state\b")
        self.assertIn("\nSupplementaryGroups=hxhandoff\n", core)
        self.assertEqual(re.findall("(?m)^m .*$", user), ["m hexgenie hxhandoff"])
        for line in ("User=hxscout", "Group=hxhandoff", "UMask=0027", "StateDirectoryMode=0750", "Requisite=nftables.service", "ProtectHome=true", "ProtectSystem=strict", "CapabilityBoundingSet=",
                     "InaccessiblePaths=-/var/lib/hexgenie -/run/hexgenie"):
            self.assertIn("\n" + line, unit)
        self.assertNotRegex(unit + "".join(u.read_text("utf8") for u in units() if u.suffix == ".timer" and u.name != "troll-backup.timer"), "OnCalendar|OnUnit|hexgenie$")

    def test_the_password_question_is_for_one_download_and_one_asker(self):
        from xml.etree import ElementTree
        row = ElementTree.parse(OVERLAY / "usr/share/polkit-1/actions/online.mominc.troll-scout.policy").find("action")
        self.assertEqual([row.findtext("defaults/" + k) for k in ("allow_any", "allow_inactive", "allow_active")], ["no", "no", "auth_self"])
        self.assertEqual(row.findtext("annotate"), "unix-user:hxscout")
        for word in ("$(model)", "$(size)"):
            self.assertIn(word, row.findtext("message"))
        self.assertIn(f'"{row.get("id")}"', (HERE.parents[2] / "scaffold/scout/door_service.py").read_text("utf8"))
        bus = ElementTree.parse(OVERLAY / "etc/dbus-1/system.d/troll-scout.conf").find("policy")
        self.assertEqual((bus.get("user"), bus[0].tag, bus[0].attrib), ("hxscout", "deny", {"send_type": "method_call"}))
        self.assertEqual({r.get("send_member") for r in bus[2:]}, {"Get", "GetAll", "CheckAuthorization", "CancelCheckAuthorization"})

    def test_dns_servers_for_the_firewall(self):
        rules = module(LIB / "troll-resolvers.py").rules
        self.assertEqual(rules("# x\nsearch home\nnameserver 192.168.1.1\nnameserver 192.168.1.1\nnameserver fe80::1%wlan0\nnameserver 1.1.1.1; flush\nnameserver evil }\n"),
                         "flush set inet troll_firewall dns4\nadd element inet troll_firewall dns4 { 192.168.1.1 }\n"
                         "flush set inet troll_firewall dns6\nadd element inet troll_firewall dns6 { fe80::1 }\n")
        self.assertEqual(rules("").count("add"), 0)

    def test_the_ai_core_reads_only_the_system_and_its_own(self):
        text = (HERE.parent / "rootfs_overlay/etc/apparmor.d/hexgenie-coordinator").read_text("utf8")
        self.assertNotRegex(text, r"(?m)^\s*/\*\* ")
        self.assertRegex(text, r"(?m)^  deny /\{home,root,state,media,mnt\}/\{,\*\*\} rwklx,$")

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


def tried(code, says="", ran=True):
    return {"ran": ran, "code": code, "says": says}


class Verdict(unittest.TestCase):
    """Every check must be able to fail."""
    T, S = "troll-home.desktop", "org.gnome.Settings.desktop"

    def good(self):
        win = lambda app, w=1280, h=800, focus=True: {"app-id": app, "width": w, "height": h, "has-focus": focus, "is-hidden": False}
        full = [win(self.T)]
        over = [win(self.T, focus=False), win(self.S, 900, 600)]
        ask = [win(self.T, focus=False), dict(win(self.T, 640, 380), title="Ask Trollie")]
        no = {"ok": False, "error": "not_installed"}
        return {"home": {
            "uid": 1000, "shell": "900", "screen": [1280, 800], "windows": full, "windows_app": over, "windows_key": full,
            "windows_menu": over, "windows_back": full, "windows_again": full,
            "windows_key2": full, "windows_ask": ask, "windows_ask_again": ask, "windows_ask_from_app": ask,
            "windows_menu_again": copy.deepcopy(over), "windows_after_ask": full,
            "page": {"room": "true", "frames": 9, "ok": True, "live": True, "uri": "file:///x/HomeRoom.html"},
            "net": {"procs": [{"comm": "troll-home.py", "uid": 1000, "net": ["lo"]},
                              {"comm": "WebKitWebProces", "uid": 1000, "net": ["lo"]}], "web": tried(6, "curl: (6) Could not resolve host"),
                    "bus_inside": tried(1), "bus_outside": tried(0)},
            "token": {"person": {k: tried(0) for k in ("token", "core", "scout")}, "named": ["user:1000:r--"],
                      "other": {k: tried(1, "Permission denied") for k in ("token", "core", "scout")}},
            "open": {"listed": [], "reply": {"ok": True}, "refused": [no] * 4},
            "after_kill": {"old": 5, "new": 6, "live": True},
            "crash_loop": {"state": "failed", "notice": "success", "shell": "900", "windows": [],
                           "messages": """(true, '["Trollie could not open"]')"""},
            "notice_gone": {"state": "inactive", "result": "success", "messages": "(true, '[]')"},
            "look": {"name": "Troll OS", "id": "debian", "wallpaper": "'file:///usr/share/troll-os/wallpaper.png'",
                     "idle": "uint32 900", "lock": "true"}}, "web": [0, "200"]}

    LIBS = ("fontTools", "ml_dtypes", "networkx", "onnx", "cv2", "shapely", "google.protobuf", "typing_extensions")

    def update(self, later=False):
        """What one start reports about the update."""
        import build
        return {"libs": {"numpy": ["2.2.4", "/usr/lib/python3/dist-packages/numpy/__init__.py"],
                         **{n: ["1", f"/usr/lib/hexgenie/vendor/{n}/__init__.py"] for n in self.LIBS}},
                "tuning": {"paused_at_start": later, "saved": None if later else True, "paused": True, "message": "Self-tuning is paused."},
                "rows": dict(build.WAITING),
                "door": {"camera": {"before": [1, []], "used": [1, ["trollie"]], "still": [1, ["trollie"]], "after": [1, []]}}, "code_memory": True, "technology": {"installed": {"rows": 100}, "project": {"rows": 100}, "word": {
                    "says": "1 matching lines in 2 selected files. 0 skipped.\n- reference `app.py:1`"}},
                "ability": {"state": "done", "output": '{"clearance": 1.5, "text_fits": true}'},
                "scout": {"status": "planned", "says": "Look for new models on huggingface.co.", "seconds": 1},
                "page_scout": "Say or type: look for new models WHAT I AM LOOKING FOR Punctuation",
                "page_tuning": "Self-tuning is paused. What I may tune",
                "refused": [["POST", "/x", False]] * 4 + [["GET", "/api/show/scout", True]], "home_again": {"old_page": False, "room": True},
                "flight_at_start": [0, "9 first" if later else "0 "], "flight_at_end": [0, "9 first" if later else "7 first"],
                "kept_on": ["/dev/mapper/troll-state"] * 4}

    def test_who_takes_the_cameras_picture(self):
        source = (HERE / "proof/usr/libexec/hexgenie/test/troll-proof.py").read_text(encoding="utf-8")
        tool = {}
        exec(source[source.index("def watchers("):source.index("def inside(")], tool)
        row = lambda i, kind, props=None, **info: {"id": i, "type": "PipeWire:Interface:" + kind, "info": {"props": props or {}, **info}}
        link = lambda i, out, into: row(i, "Link", **{"output-node-id": out, "input-node-id": into})
        rows = [row(1, "Node", {"node.name": "Cam"}), row(2, "Node", {"node.name": "Other"}), row(3, "Node", {"client.id": 9}),
                row(9, "Client", {"application.process.id": 77}), {"id": 5, "type": "PipeWire:Interface:Metadata"}]
        self.assertEqual(tool["watchers"](rows, "Cam"), (1, []))
        self.assertEqual(tool["watchers"](rows + [link(20, 2, 3)], "Cam"), (1, []), "another camera is not this one")
        self.assertEqual(tool["watchers"](rows + [link(20, 1, 3), link(21, 1, 4)], "Cam"), (1, [77, None]))
        self.assertEqual(tool["watchers"]([], "Cam"), (0, []))

    @patch.dict(os.environ, HX_LOCAL_TOOLS="")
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
            "camera_turns_on_from_trollies_page": lambda u: u["door"]["camera"].update(before=[1, ["trollie"]]),
            "camera_turns_off_again": lambda u: u["door"]["camera"].update(after=[1, ["trollie"]]),
            "technology_scout_searches": lambda u: u["technology"]["project"].update(rows=99),
            "code_map_across_boots": lambda u: u.pop("code_memory"),
            "all_new_abilities_run_their_example": lambda u: u["rows"].update({"HIVE-650": "OSError()"}),
            "self_tuning_page_open": lambda u: u.update(page_tuning="Looking"),
            "scout_page_open": lambda u: u.update(page_scout=u["page_scout"] + " The AI core has no internet on purpose"),
            "scout_asks_first": lambda u: u["scout"].update(status="needs_input"),
            "page_reads_only_its_list": lambda u: u["refused"].__setitem__(0, ["POST", "/x", True]),
            "home_room_opens_again": lambda u: u.update(home_again={"old_page": False, "room": False}),
            "tuning_setting_kept": lambda u: u["tuning"].update(paused=False),
            "flight_record_kept": lambda u: u.update(flight_at_end=[0, "0 "]),
            "kept_in_the_persons_storage": lambda u: u["kept_on"].__setitem__(1, "/dev/nvme0n1p3")}
        self.assertEqual(list(breaks), list(build.update_checks([])))
        for name, spoil in breaks.items():
            for start in (0, 1):
                bad = copy.deepcopy(good); spoil(bad[start])
                self.assertEqual(name in failed(*bad), not (start and name.startswith(("all_new", "technology", "camera"))), (name, start))
        for late, check in ((dict(tuning={**good[1]["tuning"], "paused_at_start": False}), "tuning_setting_kept"),
                            (dict(flight_at_start=[0, "1 other"]), "flight_record_kept")):
            self.assertEqual(failed(good[0], {**good[1], **late}), [check], "it has to come from the start before")
        self.assertEqual(failed(good[0]), ["code_map_across_boots", "tuning_setting_kept", "flight_record_kept"], "one start proves nothing about a restart")

    @patch.dict(os.environ, HX_LOCAL_TOOLS="resources-speech")
    def test_private_voice_requires_pack_and_both_jobs_on_every_boot(self):
        import build
        runs = [{"update": self.update(later)} for later in (False, True)]
        def passed():
            return build.update_checks(runs)["offline_voice_in_the_core"]

        self.assertFalse(passed())
        for item in runs:
            item["update"]["speech"] = {"pack": {"ready": True, "engine": "debian-pocketsphinx-en-us"},
                                       "HIVE-334": True, "HIVE-408": True}
        self.assertTrue(passed())
        for item in runs:
            record = item["update"]["speech"]
            for key in ("pack", "HIVE-334", "HIVE-408"):
                with self.subTest(key=key), patch.dict(record, {key: False}):
                    self.assertFalse(passed())
            with patch.dict(record["pack"], engine="another recognizer"):
                self.assertFalse(passed())

    @patch.dict(os.environ, HX_LOCAL_TOOLS="resources-speech")
    def test_recordings_must_become_their_words_on_every_boot(self):
        import build
        right = {"ready": {}, **{f"Zira-{n}.wav_right": True for n in (2, 20, 25)}}
        runs = [{"update": {**self.update(later), "hears": dict(right), "hears_later": dict(right), **({"hears_restarted": dict(right)} if later else {})}} for later in (False, True)]
        passed = lambda rows: build.update_checks(rows)["she_hears_recordings"]
        self.assertTrue(passed(runs))
        self.assertFalse(passed(runs[:1]) or passed([]))
        for at, when in ((0, "hears"), (0, "hears_later"), (1, "hears"), (1, "hears_restarted")):
            for spoil in (lambda row: row.clear(), lambda row: row.update({"Zira-25.wav_right": False}), lambda row: row.pop("Zira-2.wav_right")):
                bad = copy.deepcopy(runs); spoil(bad[at]["update"][when])
                self.assertFalse(passed(bad), (at, when))

    def test_door_verdict(self):
        import build
        refused = lambda words, *hosts: {"state": "failed", "says": words, "left": "", "hosts": list(hosts)}
        no = "You did not approve exactly this model"
        site, store, term = "huggingface.co", "us.aws.cdn.hf.co", "org.gnome.Terminal.desktop"
        window = '(true, "Authentication Required Trollie wants to download one AI model from huggingface.co: maker/tiny-punctuation, 1.4 KB (1,400 bytes).")'
        heard = lambda ok: tried(0, '{"ok": %s}' % str(ok).lower())
        shut = {k: tried(1, "PermissionError: [Errno 13] Permission denied") for k in ("token", "core", "scout")}
        notes = ("/home/trolltest/open-note.txt", "/state/home/trolltest/open-note.txt")
        paths = lambda n, word: {str(i): word for i in range(n)}
        far = ("deb.debian.org:80", "1.1.1.1:53", "10.0.2.2:22", "127.0.0.1:443", "203.0.113.1:443", "10.0.2.15:443")
        good = {"watching": {"nothing_full_screen": "Self-tuning is watching.", "closed_again": "Self-tuning is watching.",
                             "app_full_screen": "Self-tuning is waiting because a game or another full-screen app is running.",
                             "windows": [{"app-id": term, "has-focus": True}]},
                "door": {"search_without_yes": {"error": no}, "still_no_yes": {"error": no}, "other_person": shut["scout"],
                         "person_says_yes": heard(True), "owner": {"is": {"name": "trolltest", "uid": 1000}, "setup_open": False},
                         "sealed": {"as": "hxscout:hxhandoff", "caps": "0000000000000000", "reads": paths(6, "EACCES"), "reads_control": paths(6, "ok"),
                                    "writes": paths(3, "EROFS"), "writes_control": paths(3, "ok"), "bus": tried(1, "Call failed: Access denied"),
                                    "bus_control": tried(0)},
                         "firewall": {"service": {"deb.debian.org:443": "ok", **{a: "EHOSTUNREACH" for a in far}},
                                      "person": {"deb.debian.org:443": "ok", **{a: "ok" for a in far}, "10.0.2.2:22": "ECONNREFUSED"},
                                      "resolvers": "elements = { 10.0.2.3 }", "resolv_conf": "nameserver 10.0.2.3"},
                         "handoff": {"made": 0, "hexgenie": {"x": "ok"}, "trollother": {"x": "EACCES"}, "trolltest": {"x": "EACCES"},
                                     "modes": ["750 hxscout:hxhandoff"] * 2},
                         "core_sealed": {"rights_alone": {n: "ok" for n in notes},
                                         **{k: {**{n: "EACCES" for n in notes}, "/usr/lib/hexgenie": "ok"} for k in ("apparmor", "service")}},
                         "second_person": {"yes_before": heard(True), "front": ["c3", "trollother", "no"], "ways": shut, "yes": shut["scout"],
                                           "token_is_open_for": [], "owner_from_behind": shut["scout"], "back": ["2", "trolltest", "no"], "old_yes": {"error": no}},
                         "scout-try_window": window, "no_password": {**refused(no), "window": window},
                         "held_yes": {"state": "done", "held": {"window": window}},
                         "locked": {**refused(no), "held": {"window": window}, "locked": ["2", "trolltest", "yes"], "unlocked": ["2", "trolltest", "no"],
                                    "yes_while_locked": heard(False)},
                         "look": {"candidates": [["maker/tiny-punctuation", ""]]},
                         "fetch": {"trial": {"passed": True}, "can_keep": True, "left_in_service": ""},
                         "no_yes": refused(no), "wrong_hash": refused("A file did not match its published hash.", site, store),
                         "off_the_list": refused("The door refused an address outside its fixed list: evil.example.", site),
                         "stop": {"state": "cancelled", "half": "/var/lib/troll-scout/part/x/y", "left": "", "connection_closed": True,
                                  "seconds": 3, "cleared": {"then": "STOP cleared. No job was restarted."}},
                         "missing": {"says": "The separate download service is not running.", "can_look": False, "seconds": 1,
                                     "back": tried(0, "ok"), "can_look_again": True},
                         "sent": ['[["accept-encoding", "connection", "host", "user-agent"], "model-scout"]'], "hosts": [site, store]}}
        failed = lambda u: [k for k, v in build.door_checks({"update": u}).items() if not v]
        self.assertEqual(failed(good), [])
        self.assertFalse(any(build.door_checks({}).values()), "no facts, no pass")
        breaks = {
            "tuning_watches": lambda w, d: w.update(closed_again=w["app_full_screen"]),
            "tuning_waits_for_a_full_screen_app": lambda w, d: w.update(app_full_screen="Self-tuning is watching."),
            "no_search_without_the_persons_yes": lambda w, d: d["still_no_yes"].update(error=None, ok=True),
            "first_account_is_the_owner": lambda w, d: d["owner"].update(setup_open=True),
            "others_cannot_reach_the_service": lambda w, d: d.update(other_person=tried("timeout")),
            "service_is_sealed": lambda w, d: d["sealed"]["reads"].update({"0": "ok"}),
            "service_asks_the_system_only_two_things": lambda w, d: d["sealed"].update(bus=tried(127, "busctl: not found")),
            "service_reaches_only_https_outside": lambda w, d: d["firewall"]["service"].update({"127.0.0.1:443": "timeout"}),
            "service_asks_only_this_networks_dns": lambda w, d: d["firewall"].update(resolvers=""),
            "finished_file_only_for_the_core": lambda w, d: d["handoff"].update(trollother={"x": "ok"}),
            "core_cannot_read_the_persons_files": lambda w, d: d["core_sealed"]["apparmor"].update({notes[1]: "ok"}),
            "second_person_at_the_screen_gets_nothing": lambda w, d: d["second_person"].update(ways={**shut, "token": tried(0)}),
            "switching_user_drops_the_yes": lambda w, d: d["second_person"].update(old_yes={"ok": True, "error": None}),
            "download_asks_for_the_password": lambda w, d: d.update({"scout-try_window": "(true, '')"}),
            "download_without_the_password_refused": lambda w, d: d["no_password"].update(state="done"),
            "a_yes_works_when_nobody_left": lambda w, d: d["held_yes"].update(state="failed"),
            "locking_drops_the_yes": lambda w, d: d["locked"].update(state="done"),
            "scout_searches_after_a_yes_by_keyboard": lambda w, d: d["look"].update(candidates=[]),
            "scout_fetches_and_tests": lambda w, d: d["fetch"]["trial"].update(passed=False),
            "download_without_yes_refused": lambda w, d: d["no_yes"].update(hosts=[site]),
            "wrong_hash_refused": lambda w, d: d["wrong_hash"].update(left="/var/lib/troll-scout/ready/x"),
            "host_off_the_list_refused": lambda w, d: d["off_the_list"].update(hosts=["evil.example", site]),
            "stop_ends_a_download": lambda w, d: d["stop"].update(connection_closed=False),
            "missing_service_says_so": lambda w, d: d["missing"].update(can_look=True),
            "nothing_about_the_person_is_sent": lambda w, d: d["sent"].append('[["cookie"], "x"]')}
        self.assertEqual(list(breaks), list(build.door_checks({})))
        for name, spoil in breaks.items():
            bad = copy.deepcopy(good)
            spoil(bad["watching"], bad["door"])
            self.assertEqual(failed(bad), [name])
        for part in ("reads_control", "writes_control"):
            bad = copy.deepcopy(good); bad["door"]["sealed"][part]["0"] = "ENOENT"
            self.assertEqual(failed(bad), ["service_is_sealed"], "without a working control a refusal proves nothing")

    def test_services_on_call_verdict(self):
        from build import service_checks
        good = {"cups_before": ["active", "active", "active"], "cups_enabled": "disabled", "lpstat": tried(0, "scheduler is running"), "cups_after": "active",
                "cups_held_by": "/usr/sbin/cupsd (enforce)", "apparmor": ["active", ["/usr/sbin/cupsd", "enforce"], ["hexgenie-coordinator", "enforce"]],
                "queue": [0, "printer Proof-Printer is idle."], "printers_page": [{"app-id": "org.gnome.Settings.desktop", "has-focus": True}],
                "wifi_card": [0, ""], "wifi": "ethernet:connected\nwifi:disconnected", "wifi_after": "active",
                "on_call": {u: [0, "active"] for u in "abcde"}}
        failed = lambda s: [k for k, v in service_checks({"services": s}).items() if not v]
        self.assertEqual(failed(good), [])
        self.assertEqual(len(failed(None)), 5)
        for name, change in (("printing_starts_when_asked", {"cups_before": ["inactive", "inactive", "inactive"]}),
                             ("printing_starts_when_asked", {"cups_enabled": "enabled"}),
                             ("printing_starts_when_asked", {"lpstat": tried(1, "scheduler is not running")}),
                             ("printing_is_held_by_apparmor", {"cups_held_by": "unconfined"}), ("printers_page_opens", {"queue": [1, ""]}),
                             ("wifi_helper_wakes_up", {"wifi": "wifi:unavailable"}), ("helpers_start_when_asked", {"on_call": {"a": [0, "active"]}})):
            self.assertEqual(failed({**good, **change}), [name])

    def test_added_lanes_verdict(self):
        from build import lanes_checks
        pages = {n: {"before": "ask", "page": n, "windows": [{"title": "Ask Trollie", "has-focus": True}], "closed": True} for n in ("ask", "apps", "models", "safety", "camera")}
        said = {"code": 0, "says": {"pass": True}}
        up = {"health": {"pass": True, "slot": "A", "checks": {}}, "timed_out": False, "colours": 99}
        good = [{**up, "proof": p} for p in ({"pictures": pages, "senses": said, "models": said},
                                             {"apps": said, "left_offline": {"code": 0, "says": {"left_offline": "PASS"}}}, {"after_restart": said})]
        failed = lambda runs: [k for k, v in lanes_checks(runs, True).items() if not v and k != "healthy_every_time"]
        self.assertEqual(failed(good), [])
        self.assertEqual(len(failed([{**up, "proof": None}] * 3)), 6)
        for change in ({"apps": {**pages["apps"], "page": "ask"}},                       # the key did nothing
                       dict.fromkeys(pages, pages["ask"]), {"models": {**pages["models"], "before": "apps"}}, {"safety": {**pages["safety"], "windows": []}},
                       {"camera": {**pages["camera"], "page": "desk"}}, {"camera": {**pages["camera"], "closed": False}}, {"sixth": pages["ask"]}, {"ask": {}}):
            runs = copy.deepcopy(good); runs[0]["proof"]["pictures"].update(change)
            self.assertEqual(failed(runs), ["trollies_pages_open"], change)
        runs = copy.deepcopy(good); runs[0]["proof"]["pictures"].pop("apps")
        self.assertEqual(failed(runs), ["trollies_pages_open"])
        for says in (None, {}, {"left_offline": "FAIL"}, {"left_offline": True}, {"pass": True}):
            runs = copy.deepcopy(good); runs[1]["proof"]["left_offline"] = {"code": 0, "says": says}
            self.assertEqual(failed(runs), ["left_offline"], says)
        runs = copy.deepcopy(good); runs[1]["proof"]["left_offline"]["code"] = 1
        self.assertEqual(failed(runs), ["left_offline"])
        for at, part, name in ((0, "senses", "camera"), (0, "models", "models"), (1, "apps", "apps"), (2, "after_restart", "still_offline_after_restart")):
            for bad in ({"code": "time", "says": None}, {"code": 0, "says": None}, {"code": 1, "says": {"pass": False}}):
                runs = copy.deepcopy(good); runs[at]["proof"][part] = bad
                self.assertEqual(failed(runs), [name])

    @unittest.skipUnless(LINUX, "the proof file needs Linux")
    def test_the_pages_are_read_after_the_key(self):
        """The proof itself, with a pretend PC: a key that opens nothing, and one that opens the wrong page, are both seen."""
        lanes = importlib.util.module_from_spec(spec := importlib.util.spec_from_file_location("lanes", Path(__file__).parent / "proof/usr/libexec/hexgenie/test/lanes.py"))
        with patch("pwd.getpwnam", return_value=types.SimpleNamespace(pw_uid=1001, pw_dir="/none")):  # the test person lives only in the VM
            spec.loader.exec_module(lanes)
        from build import lanes_checks
        keys = {"alt+a": "apps", "alt+m": "models", "alt+s": "safety", "alt+c": "camera"}
        for broken, bad in (({}, []), ({"alt+a": "ask"}, ["apps"]), ({"alt+s": "models"}, ["safety"]), (dict.fromkeys(keys, "ask"), sorted(keys.values()))):
            shown = [None]
            def serial(line):
                key = line.removeprefix("HX_TROLL_KEY:")
                shown[0] = "ask" if key == "meta_l+spc" else None if key == "esc" else {**keys, **broken}.get(key, shown[0])
            window = lambda *_: lambda: (True, [{"title": "Ask Trollie", "has-focus": shown[0] is not None}])
            def once(check, _seconds):
                return check()[1]
            with patch.multiple(lanes.tp, serial=serial, front=window, until=once, page_of_trollie=lambda: shown[0]), patch.object(lanes.time, "sleep"):
                seen = lanes.pictures()
            self.assertEqual(sorted(k for k, row in seen.items() if row["page"] != k), bad)
            up = {"proof": {"pictures": seen}, "health": None}
            self.assertEqual(lanes_checks([up, {"proof": None}, {"proof": None}], True)["trollies_pages_open"], not bad)

    def test_every_page_button_has_its_own_key(self):
        """Two buttons with the same letter: GTK opens neither, Alt and the letter only moves between them."""
        here = Path(__file__).parent / "overlay/usr/libexec/hexgenie"
        labels = [m for f in ("troll-home.py", "troll_models_ui.py", "troll_safety_ui.py", "troll_senses.py")
                  for m in re.findall(r'button = Gtk\.Button\(label="([^"]*_[^"]*)"', (here / f).read_text("utf8"))]
        letters = [x[x.index("_") + 1].lower() for x in labels]
        self.assertEqual(sorted(letters), ["a", "c", "m", "s"])

    def test_only_a_try_that_ran_counts_as_a_refusal(self):
        from build import refused, worked
        self.assertTrue(refused(tried(1, "Permission denied"), (1,), "Permission denied"))
        for row in (None, {}, tried("timeout"), tried(127, "not found"), tried(1, "Permission denied", False), tried(1, "other"), tried(0, "Permission denied")):
            self.assertFalse(refused(row, (1,), "Permission denied"), row)
        self.assertTrue(worked(tried(0)))
        self.assertFalse(worked(tried(0, ran=False)) or worked(None))

    def test_the_live_search_is_never_passed_by_the_pretend_site(self):
        import build
        run = lambda row: [{"proof": {"update": {"door": {"real_search": row}}}}, {"proof": None}]
        self.assertEqual(build.live_search(run({"ok": True, "models": 25, "error": None}))["status"], "PASS")
        for row in ({"ok": False, "models": 0, "error": "no internet"}, {"ok": True, "models": 0}, {"ok": True, "models": 3, "error": "x"}, {"error": "x"}):
            self.assertEqual(build.live_search(run(row))["status"], "FAIL")
        self.assertEqual(build.live_search([{"proof": None}])["status"], "NOT_RUN")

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
            "token_only_for_the_person": lambda h: h["token"]["other"].update(core=tried(0)),
            "app_opens_by_id": lambda h: h["windows_app"][1].update({"has-focus": False}),
            "only_installed_apps_open": lambda h: h["open"]["refused"].__setitem__(2, {"ok": True}),
            "key_returns_to_trollie": lambda h: h.update(windows_key=h["windows_app"]),
            "app_opens_from_trollies_menu": lambda h: h.update(windows_menu=h["windows"]),
            "home_after_menu": lambda h: h.update(windows_key2=h["windows_menu"]),
            "ask_has_keyboard_focus": lambda h: h.update(windows_ask_from_app=h["windows_menu"]),
            "trollie_comes_back": lambda h: h["after_kill"].update(new=5),
            "crash_loop_leaves_desktop": lambda h: h["crash_loop"].update(shell=""),
            "message_goes_away_by_itself": lambda h: h["notice_gone"].update(messages=h["crash_loop"]["messages"]),
            "troll_os_look": lambda h: h["look"].update(name="Debian GNU/Linux 13 (trixie)"),
        }
        self.assertEqual(breaks.keys(), build.home_checks({}).keys())
        for spoil in (lambda h: h["net"].update(web=tried("timeout")), lambda h: h["net"].update(web=tried(127, "curl: not found")),
                      lambda h: h["net"].update(bus_inside=tried(1, "nsenter: cannot open", False)), lambda h: h["net"].update(bus_outside=tried(1))):
            d = copy.deepcopy(self.good())
            spoil(d["home"])
            self.assertFalse(build.home_checks(d)["trollie_has_no_network"], "a try that never ran proves nothing")
        self.assertFalse(build.home_checks({**self.good(), "web": [28, "000"]})["trollie_has_no_network"], "no internet at all proves nothing")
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
