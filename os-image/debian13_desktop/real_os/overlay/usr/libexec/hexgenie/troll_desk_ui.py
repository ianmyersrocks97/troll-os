"""One more page in Ask Trollie for troll_desk.py: words, and a button for each thing that may be done next."""
import troll_desk

OFFLINE = "/api/system/offline-switch"


def with_desk(base):
    """base: Trollie's dialog with the Apps page, whose _ask_opener(line, done) reaches troll-open.socket."""

    class DeskDialog(base):
        def __init__(self, Gtk, GLib, parent, *rest):
            super().__init__(Gtk, GLib, parent, *rest)
            self._desk_names = {}
            self._desk_text = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=False)
            self._desk_buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            back = self._desk_back = Gtk.Button(label="_Back", use_underline=True)
            back.connect("clicked", lambda *_: self._stack.set_visible_child_name("ask"))
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            inner.pack_start(self._desk_text, False, False, 0)
            inner.pack_start(self._desk_buttons, False, False, 0)
            scroll = Gtk.ScrolledWindow()
            scroll.add(inner)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            page.pack_start(scroll, True, True, 0)
            page.pack_start(back, False, False, 0)
            page.show_all()
            self._stack.add_named(page, "desk")
            self._ask_opener("list", self._desk_listed)
            self._desk_header()

        def _desk_listed(self, got):
            self._desk_names = {a["name"]: a["id"] for a in got.get("apps", ())}

        def _desk_header(self):
            """The header always says which it is: Online, Offline or not known."""
            state = troll_desk.switch_state()
            word = {"online": "Online", "offline": "Offline", None: "Offline switch not running"}[state]
            for child in self._profiles.get_parent().get_children():
                if isinstance(child, self._gtk.Label):
                    child.set_text(f"Ask Trollie   ·   {word}   ·   AI is private")

        def _app_review(self, request, modality):
            line = troll_desk.match(request, self._desk_names)
            if line is None:
                return super()._app_review(request, modality)
            if line.startswith("find "):  # the existing Apps page: a separate action opens it
                self._apps_wait_release = modality == "keyboard"
                self._apps_find.set_text(line[5:])
                self._show_apps()
            else:
                self._desk_go(line)
            return True

        def _desk_go(self, line):
            self._stack.set_visible_child_name("desk")
            self._desk_page("One moment…", [])
            self._desk_back.grab_focus()
            if line == "offline on":
                self._desk_switch(True)
            elif line == "offline off":
                self._desk_page("Go online? Apps and websites can use the network again. The AI stays private.",
                                [("Yes, go online", lambda: self._desk_switch(False))])
            else:
                self._ask_opener("desk " + line, self._desk_answer)

        def _desk_answer(self, got):
            self._desk_page(got.get("say") or "I could not reach your desktop. Nothing was changed.",
                            [(label, lambda line=line: self._desk_go(line)) for label, line in got.get("choices", ())])

        def _desk_switch(self, offline):
            def done(row):
                if row.get("offline_switch") is not offline:
                    self._desk_page("The Offline Switch did not confirm. Check the header before you rely on it.", [])
                else:
                    self._desk_page("Offline. Nothing on this PC can reach the network." if offline
                                    else "Online again. The AI stays private.", [])
                self._desk_header()

            self._work(lambda: self._intent._exchange(OFFLINE, {"enabled": offline}), done)

        def _desk_page(self, text, buttons):
            self._desk_text.set_text(text)
            for child in self._desk_buttons.get_children():
                child.destroy()
            for label, action in buttons:
                button = self._gtk.Button(label=label)
                button.connect("clicked", lambda *_, action=action: action())
                self._desk_buttons.pack_start(button, False, False, 0)
            self._desk_buttons.show_all()

    return DeskDialog
