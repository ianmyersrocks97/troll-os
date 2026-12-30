"""The Safety page in Trollie's own window: backups, updates, the screen, remote help, and what went wrong. It only shows what
troll-safety.py says and passes on what the person chose. Runs as the person."""
import json
import socket
import threading
import time

SOCK = "/run/troll-safety/sock"
LOST = "Trollie cannot reach the safety services. Restart the PC. If that does not help, use the rescue screen from the start menu."


def ask(request, path=SOCK, patience=2 * 3600):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(60 if request["do"] in ("state", "help-off") else patience)
            s.connect(path)
            s.sendall(json.dumps(request).encode() + b"\n")
            got = b""
            while not got.endswith(b"\n") and len(got) < 1 << 20 and (more := s.recv(65536)):
                got += more
        row = json.loads(got)
        return row if isinstance(row, dict) else {"ok": False, "why": LOST}
    except (OSError, ValueError):
        return {"ok": False, "why": LOST}


def day(at):
    return time.strftime("%A %d %B %Y at %H:%M", time.localtime(at)) if at else "never"


# What STOP leaves alone on purpose, and what nobody outside ends for it.
LEAVES = ("STOP leaves these running on purpose: the apps you opened yourself, OBS, and the copy of Troll OS to the spare system. "
          "App installs, copies from Windows and the camera are not part of it either. They check for STOP themselves whenever they can. "
          "I do not wait for them, and one that is stuck can miss STOP.")


def stop_text(s):
    """Only what the STOP service itself confirmed is promised (troll-stop.py). No word about it is not a yes."""
    if s.get("stop_confirmed") is not True:
        return ("There is a sign of STOP, but the STOP service does not confirm it. So I cannot say whether everything has stopped, or whether STOP is saved. "
                "Press Super+Escape again and look here. If this stays, restart the PC and look here first, before you start any work. If STOP is off then, press it again.")
    ended, saved = s.get("stop_ended") is True, s.get("stop_durable") is True
    text = "All AI work has stopped, and nothing new starts." if ended else ("I am ending the AI work that was running and keeping new work from "
                                                                                 "starting. I cannot confirm yet that all of it has stopped.")
    if saved:
        text += " STOP is saved, so it is still on after a restart."
    else:
        text += (" I cannot confirm yet that STOP is saved on the drive. A restart or a power cut now could lose it. I keep trying. "
                 "If the PC restarts before this changes, look here first, before you start any work. If STOP is off then, press it again.")
    if saved and ended:
        if s.get("stop_back") is not False:
            return text + " Clear STOP in Trollie to continue. That asks for your password." + (" If that does not work, use the button here." if s.get("stop_late") else "")
        if not s.get("stop_late"):
            return text + " The AI is starting again, stopped. That can take a few minutes. Then clear STOP in Trollie."
        return text + ("\n\nTHE AI DOES NOT ANSWER after STOP, or it has only just begun again. Look here again in a minute. If this stays, it did not come back.\n\nYour desktop and your files are fine. You can clear STOP here without the AI. That asks for your password. "
                       "Then downloads, models and backups work again, but not the AI.\n\nTo get the AI back, restart the PC. If that does not help, look whether the drive is full and "
                       "make room. If it still does not come back, use the rescue screen from the start menu. It can check the drive and put a backup back.")
    return text + " STOP can only be cleared when both are confirmed." + (" If this stays, restart the PC." if saved else "")


def sections(s, now=None):
    """[(title, text, [(button, request)])] for the page. Every fact is from s, and what is not known is said."""
    now, out = time.time() if now is None else now, []
    if s.get("stopped"):
        out.append(("STOP is on" if s.get("stop_confirmed") is True else "STOP is not confirmed", stop_text(s) + "\n\n" + LEAVES,
                    [("Clear STOP without the AI", {"do": "clear-stop-alone"})] if s.get("stop_late") and s.get("stop_complete") else []))
    else:
        out.append(("STOP", "STOP is off. Super+Escape switches it on and ends all AI work, backups, updates and remote help.\n\n" + LEAVES, []))

    b, buttons = s["backup"], []
    on_paper = "I have the key on paper", {"do": "backup-written", "gen": b.get("key_gen") or ""}
    if not b.get("set_up"):
        text = "There is no backup of your files. If this drive breaks, they are gone. You need a second drive, for example a USB drive."
        buttons = [("Set up backups", {"do": "backup-drives"})]
    elif not b.get("key_confirmed"):
        text = ("Nothing is backed up yet: backups wait until you confirm your recovery key. Without that key nobody can bring your files back on a new PC. "
                "If you have it on paper, type it in. If not, make a new one. Keep every recovery key you have on paper until I say which one stays.")
        buttons = [on_paper, ("Make a new recovery key", {"do": "backup-newkey"})]
    else:
        full, stored = b.get("last_complete"), b.get("last_stored")
        text = f"Last complete backup: {day(full)}, on {b.get('drive') or 'your drive'}."
        if stored and stored != full:
            text += f" There is a newer one from {day(stored)}, but it has gaps."
        if stored and now - stored > 7 * 86400:
            text += " That is more than a week ago. Connect the backup drive."
        if b.get("running"):
            text += " A backup is running now." if not b.get("waits_for") else f" A backup has begun and waits, because {b['waits_for']}."
        elif b.get("queued"):
            text += " A backup is queued. " + (f"It waits, because {b['waits_for']}." if b.get("waits_for") else "I try it at least once an hour.")
        if not b.get("running") and b.get("result") not in (None, "ok", "partial"):
            text += " The last try: " + str(b["result"])
        n, m = b.get("skipped") or 0, b.get("databases_not_checked") or 0
        if n:
            text += f" In the newest one, {n} {'file' if n == 1 else 'files'} could not be read, so {'it is' if n == 1 else 'they are'} missing or not whole."
        if m:
            names = b.get("databases") or []
            which = (": " + ", ".join(names[:3]) + (f" and {m - 3} more" if m > 3 else "")) if names else ""
            text += (f" {m} {'database was' if m == 1 else 'databases were'} in use or damaged, or there was no room, so I could not make a checked copy{which}. "
                     "What is in the backup of them may not open. Close your programs and back up again.")
        text += {"ok": f" Once a month I read back a twelfth of what is stored. On {day(b.get('last_test'))} no damage was found in that part. The rest was not read then.", "damaged": " THE TEST FOUND DAMAGE. Use another drive soon."}.get(b.get("test"), " Nothing was read back to test the drive yet. That happens once a month, a twelfth at a time.")
        text += " AI models are not in the backup. You can download them again."
        buttons = [("Back up now", {"do": "backup-now"}), ("Use another drive", {"do": "backup-drives"}), ("Make a new recovery key", {"do": "backup-newkey"})]
        name = b.get("key_name")                       # it stands on the paper too
        if b.get("key_removing"):
            text += (f" The recovery key you confirmed is {name}: keep that paper. Your others are still being removed." if name else
                     " One recovery key is confirmed and others are still being removed. Keep all your papers until that is finished.") + " That is finished with the next backup."
        elif b.get("key_waiting"):
            text += (f" You asked for a new recovery key{', ' + b['key_asked'] + ',' if b.get('key_asked') else ''} and did not confirm it. The one you confirmed before{', ' + name + ',' if name else ''} still works. "
                     "Keep all your papers. Type in the key you want to keep to finish this.")
            buttons.insert(1, on_paper)
        else:
            text += f" Your recovery key is {name}." if name else " I do not know the number of your recovery key. Keep all your papers. 'Try my recovery key' tells you which one works."
            buttons.append(("Try my recovery key", on_paper[1]))
    out.append(("Backups", text, buttons))

    u = s["update"]
    text = f"This is version {u['version']}. " if u.get("version") not in (None, "0") else "The version of this system is not known. "
    if not u["on"]:
        text, buttons = text + str(u.get("why")), []
    else:
        text += {"installing": "A new version is being installed. You can go on working.",
                 "trying": f"Version {u.get('new')} is ready. It is used from the next start. If it does not work, the PC comes back to this one by itself.",
                 "needs-signing": "A new version is installed, but its NVIDIA driver needs your signature. Open Terminal and type  sudo troll-sign .",
                 "undone": f"Version {u.get('new')} did not start properly, so the PC went back.", "interrupted": "The last update was interrupted. You can try again.",
                 "failed": str(u.get("problem"))}.get(u.get("state"), "Save a new version in Downloads, or plug in the drive it is on.")
        buttons = [] if u.get("state") == "installing" else [("Look for a new version", {"do": "update-check"})]
        if u.get("ready") and u.get("checked") and u.get("state") != "installing":
            buttons.append((f"Install version {u['checked']}", {"do": "update-install"}))
    out.append(("Updates", text, buttons))

    g = s["graphics"]
    text = (g.get("why") or "The basic screen is chosen.") if g["basic"] else "The normal screen is used."
    if g.get("secure_boot") is not True:
        text += " Secure Boot is off in this PC, so the graphics driver needs no signature."
    elif g.get("signed"):
        text += " Secure Boot is on, and nothing is missing for it."
    else:
        text += " Secure Boot is on and the NVIDIA driver needs your own signature. Open Terminal and type  sudo troll-sign ."
    switch = [("Try the graphics card again", {"do": "graphics-card"}) if g["basic"] else ("Use the basic screen next time", {"do": "graphics-basic"})]
    if g.get("settled") is False:
        text, switch = text + " This start is still being checked. When that is done, you can change the screen here. It takes a few minutes.", []
    out.append(("Screen", text, [*switch, ("Use the safe screen next time", {"do": "safe-screen"})]))

    h = s["help"]
    if h["on"]:
        out.append(("Remote help is ON", f"Until {day(h.get('until'))}. Whoever is linked in your T3 Code can use this PC as you.", [("End remote help now", {"do": "help-off"})]))
    else:
        out.append(("Remote help", "Off. When you switch it on, you can reach this PC with your own T3 Code from your phone. It ends by itself. STOP ends it too.",
                    [(f"On for {n} hour" + "s" * (n > 1), {"do": "help-on", "hours": n}) for n in (1, 2, 4)]))

    events = s.get("events") or []
    out.append(("What went wrong", "\n\n".join(f"{day(e['at'])}\n{e['what']}. {e['meaning']}" for e in events) if events else "Nothing that I noticed.", []))
    return out


def drive_words(d):
    size = f"{d['name']}, {d['size'] / 10**9:.0f} GB"
    if d.get("problem"):
        return size + ": " + d["problem"]
    return size + (": Windows may be on it, so you must choose a folder yourself" if d.get("windows") else "")


def with_safety(base, send=ask):
    """Trollie's Ask window plus the Safety page."""

    class SafetyDialog(base):
        def __init__(self, Gtk, GLib, parent, *rest):
            super().__init__(Gtk, GLib, parent, *rest)
            self._safety = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            back = Gtk.Button(label="_Back", use_underline=True)
            back.connect("clicked", lambda *_: self._safety_back())
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.add(self._safety)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            page.pack_start(scroll, True, True, 0)
            page.pack_start(back, False, False, 0)
            page.show_all()
            self._stack.add_named(page, "safety")
            button = Gtk.Button(label="_Safety", use_underline=True, visible=True)
            button.connect("clicked", lambda *_: self._safety_show())
            self._profiles.get_parent().pack_end(button, False, False, 0)
            self._safety_main = False

        # ---- drawing
        def _safety_clear(self):
            for child in self._safety.get_children():
                child.destroy()

        def _safety_text(self, text, bold=False):
            label = self._gtk.Label(xalign=0, wrap=True, selectable=False, max_width_chars=70)
            label.set_text(text)
            if bold:
                label.set_markup("<b>" + text.replace("&", "&amp;").replace("<", "&lt;") + "</b>")
            self._safety.pack_start(label, False, False, 0)
            return label

        def _safety_buttons(self, buttons):
            line = self._gtk.Box(orientation=self._gtk.Orientation.HORIZONTAL, spacing=8)
            for name, do in buttons:
                b = self._gtk.Button(label=name)
                b.connect("clicked", lambda _, do=do: do() if callable(do) else self._safety_do(do))
                line.pack_start(b, False, False, 0)
            self._safety.pack_start(line, False, False, 0)
            return line

        def _safety_ask(self, request, done):
            """The answer can take as long as the person takes for their password, so it runs beside the window."""
            def run():
                got = send(request)
                self._idle(lambda: None if self._intent.closed.is_set() else done(got))
            threading.Thread(target=run, daemon=True, name="troll-safety").start()

        # ---- pages
        def _safety_back(self):
            if self._safety_main:
                self._stack.set_visible_child_name("ask")
            else:
                self._safety_show()

        def _safety_wait(self, text):
            self._safety_clear()
            self._safety_text(text)
            self._safety.show_all()

        def _safety_show(self, note=None):
            self._safety_main = True
            self._stack.set_visible_child_name("safety")
            self._safety_wait("Looking...")
            self._safety_ask({"do": "state"}, lambda got: self._safety_fill(got, note))

        def _safety_fill(self, got, note=None):
            self._safety_clear()
            if note:
                self._safety_text(note, bold=True)
            if not got.get("ok"):
                self._safety_text(str(got.get("why") or LOST))
            else:
                for title, text, buttons in sections(got):
                    self._safety_text(title, bold=True)
                    self._safety_text(text)
                    if buttons:
                        self._safety_buttons(buttons)
            self._safety.show_all()

        def _safety_do(self, request):
            self._safety_main = False
            if request["do"] == "backup-written" and "key" not in request:
                return self._safety_key(None, request["gen"])
            self._safety_wait("One moment. If a window asks for your password, that is this step.")
            self._safety_ask(request, lambda got: self._safety_done(request, got))

        def _safety_done(self, request, got):
            if not got.get("ok"):
                if request["do"] == "backup-written":
                    self._safety_wait("Looking...")
                    return self._safety_ask({"do": "state"}, lambda now: self._safety_not_sure(request, str(got.get("why") or LOST), now))
                return self._safety_show(str(got.get("why") or LOST))
            if request["do"] == "backup-drives":
                return self._safety_drives(got["drives"])
            if got.get("recovery_key"):
                return self._safety_key(got["recovery_key"], got.get("key_gen") or "", name=got.get("key_name") or "")
            self._safety_show(got.get("say") or {"update-check": f"Version {got.get('version')} is genuine and newer. It is not installed yet.",
                                                "update-install": "The new version is being installed beside this one. You can go on working.",
                                                "help-on": "Remote help is on. It ends by itself.", "help-off": "Remote help is off."}.get(request["do"]))

        def _safety_not_sure(self, request, why, now):
            """A no, or no answer at all: then the key may be confirmed all the same. Only what is written down counts."""
            b = now.get("backup") or {} if now.get("ok") else {}
            decided = b.get("key_confirmed") and (b.get("key_removing") or not b.get("key_waiting"))
            if b and (decided or b.get("key_gen") != request["gen"]):
                return self._safety_fill(now, why)                             # the page says which one stays
            self._safety_key(self._shown_key, request["gen"], why, self._shown_name)             # it stays on the screen, to try again

        def _safety_drives(self, drives):
            self._safety_clear()
            self._safety_text("Where should the backups go?", bold=True)
            self._safety_text("Nothing on the drive is erased. The backup is locked with a key, so a finder of the drive cannot read it." if drives else
                              "There is no other drive. Connect one, wait ten seconds and try again.")
            for d in drives:
                self._safety_text(drive_words(d))
                if d.get("problem"):
                    continue
                if not d.get("windows"):
                    self._safety_buttons([("Use this drive", {"do": "backup-setup", "uuid": d["uuid"]})])
                    continue
                folder = self._gtk.Entry(placeholder_text="Name of a folder that is on this drive", max_length=200)
                yes = self._gtk.CheckButton(label="Yes, put my backups in this folder on a drive with Windows")
                self._safety.pack_start(folder, False, False, 0)
                self._safety.pack_start(yes, False, False, 0)
                self._safety_buttons([("Use this folder", lambda d=d, folder=folder, yes=yes: self._safety_do(
                    {"do": "backup-setup", "uuid": d["uuid"], "folder": folder.get_text().strip(), "windows_yes": yes.get_active()}))])
            self._safety.show_all()

        def _safety_key(self, key, gen, note=None, name=""):
            """The only time this key is ever shown. It is stored nowhere. None: the person has one on paper already."""
            self._shown_key, self._shown_name = key, name
            self._safety_clear()
            if note:
                self._safety_text(note, bold=True)
            if key:
                self._safety_text("Your new recovery key. Write both lines on paper now: its name and the key.", bold=True)
                if name:
                    self._safety_text(name, bold=True)
                label = self._safety_text(key)
                label.set_markup('<span font_family="monospace" size="x-large">' + key + "</span>")
                self._safety_text("I show it only this once and keep no copy. If this PC breaks, this key is the only way to your files. Nobody else can help, not even MOM Inc. "
                                  "Do not keep it on this PC, and do not keep it with the backup drive.")
            self._safety_text("Now type it in from the paper. Capitals and dashes do not matter. Keep every recovery key you have on paper until I say which one stays.", bold=not key)
            typed = self._gtk.Entry(placeholder_text="The key on your paper", max_length=60)
            self._safety.pack_start(typed, False, False, 0)
            self._safety_buttons([("This is my key", lambda: self._safety_do({"do": "backup-written", "key": typed.get_text().strip(), "new": bool(key), "gen": gen}))])
            self._safety.show_all()

    return SafetyDialog
