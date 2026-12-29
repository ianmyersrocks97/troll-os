"""Hands, head and eyes on the Home Room, and the only way a camera is ever opened for Trollie.

The camera belongs to one small page of its own (/usr/share/hexgenie/senses), shown as a little picture in the Home window while it is
on. That page is made when the person turns it on and ended, process and all, when it goes off. It has no network and
no files; only a dot's place and one word come out, and they are checked here. The Home Room itself never gets a camera or a microphone.

Off: until asked, and again at once on STOP, the lock screen, sleep, another app in front, or a camera that goes away.
A press made by hand or eyes is not a person's own press to the page, so it can look around but never approve anything.
"""
import json
import math
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from troll_apps import marked

SCHEME, PAGE = "trollie", "trollie://camera/index.html"
FILES = "/usr/share/hexgenie/senses/"
TYPES = {"html": "text/html", "mjs": "text/javascript", "js": "text/javascript", "wasm": "application/wasm", "task": "application/octet-stream"}
SEAT = "troll-seat-open"  # in the person's runtime folder: the desktop (extension.js) keeps it only while the screen is unlocked and awake
ACTS = ("move", "click", "scroll", "zoom_in", "zoom_out", "stop", "hide")
AWAY_S, START_S = 5, 60
WORLD = "troll-senses"
KEEP = " Mouse, keyboard and touch work as always."
WORDS = {
    "none": "I cannot find a camera. Plug one in and try again." + KEEP,
    "chosen_gone": "The camera you chose is not plugged in. Plug it in, or choose another one." + KEEP,
    "busy": "The camera gives no picture. Another app, such as OBS, may be using it, or the camera did not start. Close it there, or unplug the camera and plug it in again, then try again." + KEEP,
    "gone": "The camera stopped. It was unplugged, or another app took it." + KEEP,
    "refused": "The camera was not allowed, so it stays off." + KEEP,
    "tracking": "Hand and head tracking stopped working, so I turned the camera off." + KEEP,
    "failed": "The camera did not start." + KEEP,
    "stop": "STOP is on, so the camera is off.",
    "locked": "The screen was locked, so I turned the camera off.",
    "seat": "I cannot tell whether the screen is locked, so the camera stays off." + KEEP,
    "slept": "The PC slept, so I turned the camera off.",
    "away": "You went to another app, so I turned the camera off.",
    "off": "The camera is off.",
}


def phrase(request):
    """on, off, choose or None."""
    low = re.sub(r"^(?:(?:hey|yo),? )?(?:trollie,? )?(?:(?:can|could|would) you )?(?:please )?|(?: please| now)?[.?!]*$", "",
                 " ".join(request.casefold().split()))
    what = r"(?:(?:the|my) )?(?:camera|(?:hand|finger|head|eye)(?: and (?:hand|finger|head|eye))? (?:control|tracking)s?)"
    if re.fullmatch(rf"(?:turn|switch) off {what}|(?:turn|switch) {what} off|stop {what}", low):
        return "off"
    if re.fullmatch(rf"(?:turn|switch) on {what}|(?:turn|switch) {what} on|start {what}|use my (?:hands?|head|eyes?)", low):
        return "on"
    return "choose" if re.fullmatch(r"(?:change|choose|pick|switch) (?:(?:the|my|another|a) )?camera|which camera", low) else None


def parse(text):
    """One message from the camera page, or None. Everything that is not exactly one of the known shapes is dropped."""
    try:
        row = json.loads(text) if isinstance(text, str) and len(text) < 20000 else None
    except ValueError:
        return None
    if not isinstance(row, dict):
        return None
    if row == {"ready": True}:
        return row
    if set(row) == {"problem"} and isinstance(row["problem"], str):
        return row if row["problem"] in WORDS else {"problem": "failed"}
    if set(row) in ({"cameras"}, {"on", "id", "cameras"}):
        got = row["cameras"]
        fine = isinstance(got, list) and len(got) <= 16 and all(
            isinstance(c, dict) and set(c) == {"id", "label"} and all(isinstance(v, str) and len(v) <= 200 for v in c.values()) for c in got)
        if fine and row.get("on", True) is True and isinstance(row.get("id", ""), str) and len(row.get("id", "")) <= 200:
            return row
        return None
    if set(row) in ({"x", "y", "act"}, {"x", "y", "act", "dy"}) and row["act"] in ACTS:
        numbers = [row["x"], row["y"], row.get("dy", 0)]
        if all(type(n) in (int, float) and math.isfinite(n) for n in numbers) and 0 <= row["x"] <= 1 and 0 <= row["y"] <= 1 and abs(numbers[2]) <= 1:
            return {"x": float(row["x"]), "y": float(row["y"]), "dy": float(numbers[2]), "act": row["act"]}
    return None


def names(cameras):
    """Two cameras of the same make still need two names."""
    out, seen = [], {}
    for c in cameras:
        name = c["label"] or "Camera"
        seen[name] = seen.get(name, 0) + 1
        out.append((name if seen[name] == 1 else f"{name} ({seen[name]})", c["id"]))
    return out


def slept(since):
    """since: an earlier slept() value or None. The boot clock runs on while the PC sleeps, the other one does not."""
    gap = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    return gap, since is not None and gap - since > 1


class Senses:
    def __init__(self, home, run, state, files=FILES, pages=()):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2
        self.Gdk, self.Gio, self.GLib, self.Gtk, self.WebKit = Gdk, Gio, GLib, Gtk, WebKit2
        self.home, self.pages, self.files = home, pages, files
        self.seat, self.state = os.path.join(run, SEAT), os.path.join(state, "senses.json")
        self.view = self.timer = self.context = None
        self.on = self.sending = self.choosing = False
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "troll_dot.js"), encoding="utf-8") as f:
            self.dot = f.read()
        self.data = os.path.join(state, "senses")  # only the key that keeps a camera's name the same from day to day
        self.saved = {"camera": None, "hands": True, "face": False}
        try:
            with open(self.state, encoding="utf-8") as f:
                got = json.load(f)
            self.saved.update({k: got[k] for k, kind in (("camera", str), ("hands", bool), ("face", bool)) if isinstance(got.get(k), kind)})
        except (OSError, ValueError, AttributeError):
            pass
        # The Home Room asks for no camera, microphone or anything else, and would not get it.
        home.connect("permission-request", lambda _view, request: (request.deny(), True)[1])
        self.strip = Gtk.Box(spacing=12, margin=6, no_show_all=True)
        self.words = Gtk.Label(xalign=0, wrap=True)
        self.words.get_accessible().set_name("Camera")
        self.buttons = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        self.strip.pack_start(self.words, True, True, 0)
        self.strip.pack_end(self.buttons, False, False, 0)
        home.get_parent().pack_start(self.strip, False, False, 0)
        home.get_parent().reorder_child(self.strip, 0)

    # ---- what the person sees

    def say(self, text, *buttons, seconds=0):
        self.words.set_text(text)
        for child in self.buttons.get_children():
            child.destroy()
        for label, action in buttons:
            button = self.Gtk.Button(label=label)
            button.connect("clicked", lambda _b, action=action: action())
            self.buttons.pack_start(button, False, False, 0)
        for part in (self.words, self.buttons):
            part.show_all()
        self.strip.show()
        self.said = said = object()
        if seconds:
            self.GLib.timeout_add_seconds(seconds, lambda: self.said is said and self.strip.hide() and False)

    def _on_words(self):
        turn = lambda key: lambda: (self.save(**{key: not self.saved[key]}), self.turn_on())
        buttons = [("Turn off", self.turn_off)]
        if self.saved["face"]:
            buttons.append(("Set the middle", lambda: self._js("senses.centre()")))
        if self.saved["hands"] != self.saved["face"]:  # never both off
            buttons.append(("Head and eyes too", turn("face")) if self.saved["hands"] else ("Hands too", turn("hands")))
        else:
            buttons += [("Hands only", turn("face")), ("Head and eyes only", turn("hands"))]
        if len(self.cameras) > 1:
            buttons.append(("Another camera", self.choose))
        how = []
        if self.saved["hands"]:
            how.append("Point to move the dot. Pinch to press. Hold your palm open to stop.")
        if self.saved["face"]:
            how.append("Turn your head to move the dot. Shut both eyes for half a second to press.")
        self.say("●  The camera is on. Nothing is recorded or sent.\n" + " ".join(how), *buttons)

    # ---- on and off

    def save(self, **change):
        self.saved.update(change)
        try:
            with open(self.state + ".new", "w", encoding="utf-8") as f:
                json.dump(self.saved, f)
            os.replace(self.state + ".new", self.state)
        except OSError:
            pass  # it is only not remembered

    def blocked(self):
        """Why the camera and the microphone may not be used now, or None."""
        return "stop" if marked() else None if os.path.isfile(self.seat) else "locked" if self.view else "seat"

    def choose(self):
        """Names come only from an opened camera, so this opens the usual one for a moment."""
        self.choosing = True
        self.turn_on()

    def turn_on(self):
        self._end()
        why = self.blocked()
        if why:
            self.choosing = False
            return self.say(WORDS[why], seconds=12)
        W = self.WebKit
        if self.context is None:
            keep = W.WebsiteDataManager(base_data_directory=self.data, base_cache_directory=self.data + "/cache")
            self.context = W.WebContext(website_data_manager=keep)
            self.context.set_cache_model(W.CacheModel.DOCUMENT_VIEWER)
            self.context.register_uri_scheme(SCHEME, self._serve)
            self.context.get_security_manager().register_uri_scheme_as_secure(SCHEME)
        manager = W.UserContentManager()
        manager.register_script_message_handler("senses")
        manager.connect("script-message-received::senses", self._heard)
        self.view = view = W.WebView(web_context=self.context, user_content_manager=manager,
                                     settings=W.Settings(enable_developer_extras=False, enable_media_stream=True))
        view.set_size_request(160, 120)
        view.connect("permission-request", self._asked)
        view.connect("decide-policy", self._policy)
        view.connect("context-menu", lambda *_: True)
        view.connect("web-process-terminated", lambda gone, _why: gone is self.view and self.turn_off("tracking"))
        self.strip.pack_start(view, False, False, 0)
        self.strip.reorder_child(view, 0)
        view.show()
        self.cameras, self.started, self.active = [], time.monotonic(), time.monotonic()
        self.gap, _ = slept(None)
        self.say("Starting the camera. The first time can take a minute.", ("Cancel", self.turn_off))
        view.load_uri(PAGE)
        self.timer = self.GLib.timeout_add(250, self._tick)

    def turn_off(self, why="off"):
        was = self.view is not None
        self._end()
        self.choosing = False
        again = [("Try again", self.turn_on)] if why in ("none", "busy", "gone", "failed", "tracking") else []
        if why == "chosen_gone":
            again = [("Choose another", lambda: (self.save(camera=None), self.turn_on()))]
        if was or why != "off":
            self.say(WORDS[why], *again, seconds=30 if again else 8)

    def _end(self):
        """The camera goes off whatever the page does: its whole process ends."""
        view, self.view, self.on = self.view, None, False
        if self.timer:
            self.GLib.source_remove(self.timer)
            self.timer = None
        if view is None:
            return
        view.set_camera_capture_state(self.WebKit.MediaCaptureState.NONE)
        view.terminate_web_process()
        view.destroy()
        self._step({"x": .5, "y": .5, "dy": 0., "act": "hide"})

    def _tick(self):
        now = time.monotonic()
        _, asleep = slept(self.gap)
        why = "slept" if asleep else self.blocked()
        # The desktop's own word for the window in front. GTK's is_active() needs a keyboard, and a touch PC may have none.
        if any(w.get_window() and w.get_window().get_state() & self.Gdk.WindowState.FOCUSED for w in self.Gtk.Window.list_toplevels()):
            self.active = now
        elif now - self.active > AWAY_S:
            why = why or "away"
        if not self.on and now - self.started > START_S:
            why = why or "busy"
        if not why:
            return True
        self.timer = None
        self.turn_off(why)
        return False

    # ---- the camera page

    def _serve(self, request):
        name = request.get_path().lstrip("/")
        kind = TYPES.get(name.rpartition(".")[2])
        try:
            if not re.fullmatch(r"[a-z_-]+\.[a-z]+", name) or not kind:
                raise OSError
            with open(self.files + name, "rb") as f:
                raw = f.read()
        except OSError:
            Gio = self.Gio
            request.finish_error(self.GLib.Error.new_literal(Gio.io_error_quark(), "not here", Gio.IOErrorEnum.NOT_FOUND))
            return
        request.finish(self.Gio.MemoryInputStream.new_from_bytes(self.GLib.Bytes.new(raw)), len(raw), kind)

    def _asked(self, view, request):
        W = self.WebKit
        video_only = isinstance(request, W.UserMediaPermissionRequest) and W.user_media_permission_is_for_video_device(request) \
            and not W.user_media_permission_is_for_audio_device(request)
        fine = video_only and view is self.view and view.get_uri() == PAGE and not self.blocked()
        (request.allow if fine else request.deny)()
        return True

    def _policy(self, _view, decision, kind):
        if kind == self.WebKit.PolicyDecisionType.RESPONSE:
            return False
        if kind == self.WebKit.PolicyDecisionType.NAVIGATION_ACTION and decision.get_navigation_action().get_request().get_uri() == PAGE:
            return False
        decision.ignore()
        return True

    def _js(self, code):
        if self.view:
            self.view.evaluate_javascript(code, -1, None, None, None, None, None)

    def _heard(self, manager, result):
        if self.view is None or manager is not self.view.get_user_content_manager() or self.view.get_uri() != PAGE:
            return
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        row = parse(value.to_string())
        if row is None:
            return
        if "ready" in row:
            self._js("senses.start(%s)" % json.dumps({"id": None if self.choosing else self.saved["camera"],
                                                      "hands": self.saved["hands"], "face": self.saved["face"]}))
        elif "problem" in row:
            self.turn_off(row["problem"])
        elif "act" in row:
            if self.on:
                self._step(row)
        elif "on" in row and not (self.choosing and len(row["cameras"]) > 1):
            self.on, self.choosing, self.cameras = True, False, row["cameras"]
            if row["id"] and row["id"] != self.saved["camera"]:
                self.save(camera=row["id"])
            self._on_words()
        else:  # several, and none chosen yet: the page has closed the camera again
            self._end()
            self.choosing = False
            pick = lambda camera: lambda: (self.save(camera=camera), self.turn_on())
            self.say("Which camera should I use? I will remember it.", *[(name, pick(i)) for name, i in names(row["cameras"])],
                     ("Cancel", self.turn_off))

    # ---- the dot on the Home Room

    def _step(self, row):
        if self.home.get_uri() not in self.pages or (self.sending and row["act"] == "move"):
            return  # the last move is still on its way; the next one is newer anyway
        V = self.GLib.Variant
        self.sending = True
        self.home.call_async_javascript_function(
            self.dot, -1, V("a{sv}", {k: V("s" if k == "act" else "d", v) for k, v in row.items()}), WORLD, None, None, self._stepped, None)

    def _stepped(self, view, result, _data):
        self.sending = False
        try:
            view.call_async_javascript_function_finish(result)
        except self.GLib.Error as exc:
            print("the dot could not move:", exc.message[:200], file=sys.stderr)


def with_senses(base, senses):
    """senses(): the Senses of the Home window. base: Trollie's dialog with the desk page."""

    class SensesDialog(base):
        def __init__(self, Gtk, GLib, parent, *rest):
            super().__init__(Gtk, GLib, parent, *rest)
            self._note_said = False
            button = Gtk.Button(label="_Camera", use_underline=True, visible=True)
            button.set_tooltip_text("Use your hands, or your head and eyes, on the Home Room.")
            button.connect("clicked", lambda *_: self._senses_page())
            self._profiles.get_parent().pack_end(button, False, False, 0)

        def _app_review(self, request, modality):
            word = phrase(request)
            if word is None:
                return super()._app_review(request, modality)
            self._senses_do(word)
            return True

        def _senses_do(self, word):
            act = {"on": senses().turn_on, "off": senses().turn_off, "choose": senses().choose}[word]
            self.dialog.destroy()  # the picture, the words and the choices are in the Home window
            act()

        def _senses_page(self):
            on = senses().view is not None
            self._stack.set_visible_child_name("desk")
            self._desk_page(
                "The camera is on. Nothing is recorded or sent." if on else
                "Move around the Home Room with your hands, or with your head and eyes. The camera is off until you turn it on here. While it "
                "is on you see its picture in the Home window. The picture stays inside this PC's memory: nothing is recorded or sent.\n\n"
                "It goes off by itself on STOP, when the screen locks, when the PC sleeps and when you go to another app. "
                "Hands and eyes can look around. To approve something, use the keyboard, mouse or touch.",
                [("Turn the camera off", lambda: self._senses_do("off"))] if on else
                [("Turn the camera on", lambda: self._senses_do("on")), ("Choose another camera", lambda: self._senses_do("choose"))])
            self._desk_back.grab_focus()

        # "I went back to Windows": the reason can be said as well as pressed.

        def _desk_answer(self, got):
            super()._desk_answer(got)
            if any(line.startswith("note ") for _label, line in got.get("choices", ())) and self._can_speak and not self._stopped:
                button = self._gtk.Button(label="Say it in your own words")
                button.connect("clicked", lambda *_: self._say_note())
                self._desk_buttons.pack_start(button, False, False, 0)
                self._desk_buttons.show_all()

        def _say_note(self):
            self._note_said = True
            self._stack.set_visible_child_name("ask")
            self._show("Choose Dictate and say why you went back to Windows. Then check the words and choose Review plan.")
            self._speak.grab_focus()

        def _dictated(self, result):
            text, *rest = result
            if self._note_said and text:
                self._note_said = False
                told = text.casefold().startswith(("i went back to windows", "why i went back to windows"))
                result = (text if told else "I went back to Windows because " + text, *rest)
            super()._dictated(result)

    return SensesDialog


def private_record(record, blocked):
    """The kiosk's recorder, which also ends (and keeps nothing) when the screen locks."""

    class Closed:
        def __init__(self, closed):
            self.closed = closed

        def is_set(self):
            return self.closed.is_set() or bool(blocked())

    return lambda finished, closed, allowed, **kw: record(finished, Closed(closed), allowed, **kw)
