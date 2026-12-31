#!/usr/bin/python3 -B
"""Trollie's Home Room as the logged-in person's home screen on GNOME (troll-home.service).

This is the kiosk itself: hexgenie-kiosk.py and every kiosk_*.py module, unchanged. Only four things differ here:
its flag, state and proof files live in the person's own runtime folder, its Downloads are the person's,
the Ask Trollie window has an Apps page and a Models page (troll_models_ui.py), and a yes to a model download is also told to the download service.
"""
import glob
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
NAME = "troll-home"  # the Wayland app ID: GNOME matches the window to troll-home.desktop with it


def load_kiosk(run, home, runtime):
    """The kiosk module, with its own-account paths moved to this person's folders before anything reads them."""
    import kiosk_contract
    kiosk_contract.RELOAD_FLAG = run + "/kiosk-reload"
    kiosk_contract.INTENT_FOCUS_FLAG = run + "/kiosk-focus-intent"
    import kiosk_files
    import kiosk_gate_ipc
    import kiosk_playback
    kiosk_files._HOME = Path(home)
    kiosk_gate_ipc.GATE_SOCK = run + "/kiosk-gate.sock"

    def play(*args, env=None, **kw):
        return subprocess.Popen(*args, env={**(env or {}), "XDG_RUNTIME_DIR": runtime}, **kw)

    kiosk_playback.subprocess = types.SimpleNamespace(**{**vars(subprocess), "Popen": play})
    spec = importlib.util.spec_from_file_location("hexgenie_kiosk", HERE + "/hexgenie-kiosk.py")
    kiosk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kiosk)
    kiosk.STATE_FILE = run + "/kiosk-state.json"
    return kiosk


def opener(line, path):
    """One request to troll-open.socket. It starts apps outside this sealed window."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(45)
        s.connect(path)
        s.sendall(line.encode() + b"\n")
        with s.makefile("rb") as f:
            return json.loads(f.readline(1 << 20))


def stop_line(Gtk, win):
    """A line above the room for as long as STOP is on. It needs no AI core, which is away just then. The desktop shows no message over a full screen."""
    from kiosk_contract import STOP_WORDS, stop_marked
    line = Gtk.Label(label=STOP_WORDS + " Choose Safety in Ask Trollie to see whether everything has ended.")
    line.set_line_wrap(True)
    line.set_no_show_all(True)
    box = win.get_child()
    box.pack_start(line, False, False, 6)
    box.reorder_child(line, 0)

    def look():
        line.set_visible(stop_marked())
        return True

    look()
    return look


DOOR = "/run/troll-scout/door.sock"


def tell_scout(confirm):
    """The person's yes to a model search or download also goes to the download service, as exactly the words they saw.
    It cannot come from the AI core: the service sees which account is calling. For a download the system then asks for the password, which
    takes as long as the person takes; this runs beside the window, never in it."""

    def confirmed(self, review, modality):
        if review is self._review and modality in ("keyboard", "pointer"):
            for text in getattr(review, "steps", ()):
                if text.startswith(("Download ", "Look for new models ")):
                    try:
                        with socket.socket(socket.AF_UNIX) as s:
                            s.settimeout(180)
                            s.connect(DOOR)
                            s.sendall(json.dumps({"yes": text}).encode() + b"\n")
                            s.recv(64)
                    except OSError as exc:   # the job then says in plain words that no yes arrived
                        print("the download service did not take the yes:", type(exc).__name__, file=sys.stderr)
        return confirm(self, review, modality)

    return confirmed


def app_query(request):
    """Search only. A separate user action in Apps is required for every launch."""
    if re.fullmatch(
            r"(?:(?:hey|yo),? )?(?:trollie,? )?(?:(?:can|could|would) (?:you|i) )?(?:please )?"
            r"(?:open|launch|pull up|take me to|bring up|start|test|try|practice) (?:the |my )?"
            r"(?:(?:hand )?(?:gesture lab|gesture test(?:ing)?(?: page)?|gestures|hand signs)"
            r"(?: with (?:the |my )?camera)?|controller(?: settings)?|xbox controller(?: settings)?|gamepad(?: settings)?)"
            r"(?: please| real quick)?[.?!]?", " ".join(request.casefold().split())):
        low = request.casefold()
        return "Settings" if any(w in low for w in ("controller", "xbox", "gamepad")) and "gesture" not in low else "Gesture Lab"
    match = re.fullmatch(
        r"(?:(?:hey|yo),? )?(?:trollie,? )?(?:(?:can|could|would) you )?(?:please )?"
        r"(?:open|launch|pull up|take me to|bring up|start) (?:the )?"
        r"(?:system |my )?(settings|files|terminal|firefox|text editor|system monitor|"
        r"disk utility|disks|web browser|file manager|apps|applications|(?:troll os )?sandbox|box world|"
        r"haunt(?: companion)?)(?: app)?(?: please| real quick)?[.?!]?",
        " ".join(request.casefold().split()))
    if not match:
        return None
    name = match[1]
    return {"sandbox": "Troll OS Sandbox", "troll os sandbox": "Troll OS Sandbox", "box world": "Troll OS Sandbox",
            "haunt": "HAUNT Companion", "haunt companion": "HAUNT Companion",
            "apps": "", "applications": "", "file manager": "Files", "web browser": "Firefox",
            "disk utility": "Disks"}.get(name, name.title())


def with_apps(base, sock):
    """The kiosk's own Ask Trollie window plus one page: the installed apps."""

    class TrollDialog(base):
        def __init__(self, Gtk, GLib, parent, *rest):
            super().__init__(Gtk, GLib, parent, *rest)
            self._apps_note = Gtk.Label(label="Finding your apps...", xalign=0, wrap=True)
            self._apps_find = Gtk.SearchEntry(placeholder_text="Find an app")
            self._apps_wait_release = False
            self._apps_find.connect("key-release-event", self._app_key_up)
            self._apps_list = Gtk.ListBox(activate_on_single_click=True)
            self._apps_list.set_filter_func(lambda row: self._apps_find.get_text().casefold() in row.app["name"].casefold())
            self._apps_find.connect("changed", lambda *_: self._apps_list.invalidate_filter())
            self._apps_find.connect("activate", lambda *_: self._open_first())
            self._apps_list.connect("row-activated", lambda _, row: self._open_app(row.app))
            back = Gtk.Button(label="_Back", use_underline=True)
            def _back_to_ask(*_):
                self._stack.set_visible_child_name("ask")
                self._controls()
                self.entry.grab_focus()
            back.connect("clicked", _back_to_ask)
            scroll = Gtk.ScrolledWindow()
            scroll.add(self._apps_list)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            for child, grow in ((self._apps_find, False), (self._apps_note, False), (scroll, True), (back, False)):
                page.pack_start(child, grow, grow, 0)
            page.show_all()
            self._stack.add_named(page, "apps")
            button = Gtk.Button(label="_Apps", use_underline=True, visible=True)
            button.connect("clicked", lambda *_: self._show_apps())
            self._profiles.get_parent().pack_end(button, False, False, 0)

        def _ask_opener(self, line, done):
            def run():
                try:
                    got = opener(line, sock)
                except (OSError, ValueError):
                    got = {"ok": False}
                self._idle(lambda: None if self._intent.closed.is_set() else done(got))

            threading.Thread(target=run, daemon=True, name="troll-open").start()

        def _app_key_up(self, entry, event):
            from gi.repository import Gdk
            if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
                self._apps_wait_release = False
            return False

        def _open_apps_picker(self, query, modality):
            self._apps_wait_release = modality == "keyboard"
            self._apps_find.set_text(query)
            self._show_apps()
            return True

        def _app_review(self, request, modality):
            query = app_query(request)
            if query is None:
                return False
            return self._open_apps_picker(query, modality)

        def _show_apps(self):
            self._stack.set_visible_child_name("apps")
            self._apps_find.grab_focus()
            self._ask_opener("list", self._fill)

        def _fill(self, got):
            for row in self._apps_list.get_children():
                row.destroy()
            for app in got.get("apps", ()):
                row = self._gtk.ListBoxRow()
                row.app = app
                row.add(self._gtk.Label(label=app["name"], xalign=0, margin=8))
                self._apps_list.add(row)
            self._apps_list.show_all()
            self._apps_note.set_text("Choose an app. Super+Home brings you back to Trollie." if got.get("ok")
                                     else "Trollie cannot reach your apps. Press the Super key to open them from the desktop.")

        def _open_first(self):
            """Enter in the search box: a name that starts with the text wins over one that only contains it."""
            if getattr(self, "_apps_wait_release", False):
                return
            text = self._apps_find.get_text().casefold()
            found = [r.app for r in self._apps_list.get_children() if text in r.app["name"].casefold()]
            if text and found:
                self._open_app(min(found, key=lambda app: not app["name"].casefold().startswith(text)))

        def _open_app(self, app):
            self._apps_note.set_text("Opening " + app["name"] + "...")
            self._ask_opener("open " + app["id"], lambda got: self._opened(got, app["id"]))

        def _opened(self, got, desktop_id):
            if got.get("ok"):
                # Closing Ask restores full screen. Get Home out of the way afterwards,
                # including when the new app takes a while to draw its first window.
                home = self.dialog.get_transient_for()
                self.dialog.destroy()
                home.iconify()
                # A single-instance app can already be behind another window. Let
                # GNOME raise that window without starting another process.
                try:
                    folder = os.path.join(os.path.dirname(sock), "troll-home")
                    with tempfile.NamedTemporaryFile(dir=folder, prefix="present-" + desktop_id + "-"):
                        pass
                except OSError:
                    pass  # App launch already succeeded. The overview remains available.
            else:
                self._apps_note.set_text("That app did not open. Try it from the desktop: press the Super key.")

    return TrollDialog


def main():
    run, runtime = os.environ["RUNTIME_DIRECTORY"], os.environ["XDG_RUNTIME_DIR"]
    # The session bus is closed to this window. Screen readers use their own bus.
    for bus in sorted(glob.glob(runtime + "/at-spi/bus*"))[:1]:
        os.environ["AT_SPI_BUS_ADDRESS"] = "unix:path=" + bus
    from gi.repository import GLib
    GLib.set_prgname(NAME)
    sys.argv[0] = NAME
    kiosk = load_kiosk(run, os.path.expanduser("~"), runtime)
    from kiosk_intent import NativeIntent
    NativeIntent.confirm = tell_scout(NativeIntent.confirm)
    from troll_desk_ui import with_desk
    from troll_models_ui import with_models
    from troll_safety_ui import with_safety
    import kiosk_intent
    import troll_senses
    senses = []
    pages = with_safety(with_models(with_desk(with_apps(kiosk.IntentDialog, runtime + "/troll-open.sock"))))
    from troll_voice_ui import with_voice
    kiosk.IntentDialog = with_voice(troll_senses.with_senses(pages, lambda: senses[0]), lambda: senses[0].blocked())
    kiosk_intent.record = troll_senses.private_record(kiosk_intent.record, lambda: senses[0].blocked())
    build = kiosk.build

    def build_here(*args, **kw):
        win, view, load = build(*args, **kw)
        win.maximize()  # what is left when the kiosk leaves full screen to show Ask Trollie
        win.set_icon_name("troll-os")
        GLib.timeout_add_seconds(1, stop_line(args[0], win))
        senses[:] = [troll_senses.Senses(view, runtime, os.environ["STATE_DIRECTORY"], pages=(kiosk.URI, kiosk.FALLBACK_URI))]

        def alive():   # the running watchdog (troll-watch.py) reads when this window last did anything
            Path(run, "alive").touch()
            return True

        alive()
        GLib.timeout_add_seconds(10, alive)
        return win, view, load

    kiosk.build = build_here

    def today():  # one request at login, so a day on Troll OS counts even when nothing is asked
        try:
            opener("list", runtime + "/troll-open.sock")
        except (OSError, ValueError):
            pass

    threading.Thread(target=today, daemon=True, name="troll-day").start()
    if os.environ.get("HX_DISABLE_GAMEPAD") != "1" and Path("/dev/input").is_dir():
        import kiosk_contract
        import troll_gamepad

        def _gamepad_action(ev):
            action = ev.get("action")
            if (action == "voice_ptt_hold" and ev.get("phase") == "down") or action == "clarify_or_readback":
                try:
                    Path(kiosk_contract.INTENT_FOCUS_FLAG).touch()
                except OSError:
                    pass

        def _gamepad_stop_ack(_ev):
            # Only the confined troll-stop-keys service can assert privileged STOP.
            # Never confuse a fail-closed disk timeout with a verified STOP mark, and
            # never stall the evdev poll loop waiting for disk checks.
            if kiosk_contract.stop_verified(wait=0.05):
                return True

            def _watch_ack():
                deadline = time.monotonic() + 0.6
                while time.monotonic() < deadline:
                    if kiosk_contract.stop_verified(wait=0.05):
                        return
                    time.sleep(0.05)

            threading.Thread(target=_watch_ack, daemon=True, name="troll-gamepad-stop-ack").start()
            return False

        threading.Thread(
            target=lambda: troll_gamepad.watch(
                on_action=_gamepad_action,
                on_stop=_gamepad_stop_ack,
                is_stopped=kiosk_contract.stop_marked,
            ),
            daemon=True,
            name="troll-gamepad",
        ).start()
    # At login the door may open a moment after this starts. Without the core the room still opens and says so.
    end = time.monotonic() + 15
    while not os.access(kiosk.READY_FILE, os.R_OK) and time.monotonic() < end:
        time.sleep(0.25)
    return kiosk.main([])


if __name__ == "__main__":
    sys.exit(main())
