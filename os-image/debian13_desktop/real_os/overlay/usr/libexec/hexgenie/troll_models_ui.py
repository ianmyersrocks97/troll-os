"""The Models page of the Ask Trollie window: which local model is in use and where it runs, Stop, Remove, and
"Use a model I already have". The window opens the file the person picks and hands over the opened file, so the keeper
never sees a folder of theirs. The copy starts only after a yes to the name, size and SHA-256.
"""
import array
from datetime import datetime
import json
import os
import re
import socket
import threading

PRIVATE_CHAT = "/usr/share/troll-os/private-chat/Nanbeige4.3-3B-Q4_K_M.gguf"
CHAT_SHA = "13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8"
KEEPER = "/run/troll-models/keep.sock"
NOBODY = "The keeper of the models does not answer. Everything else keeps working."
STOP = {"text": "stop the answer", "data_class": "P0"}   # the core's own words for it (local_models/desk.py)


def hive_text(row, stopped):
    state = "Off" if not row["enabled"] else "Paused" if stopped else "Running" if row["running"] else "On"
    message = "STOP is on. You can turn HIVE off or clear its history without restarting the AI." if stopped else row["message"]
    lines = [f"HIVE background workers  ·  {state}", message, f"Waiting for review: {row['pending']}"]
    if row["last_run"]:
        when = datetime.fromisoformat(row["last_run"]).astimezone().strftime("%d %b %Y, %H:%M")
        lines.append(f"Last review: {when}  ·  Failures reviewed: {row['processed']}")
    if row["briefing"]:
        lines.extend(("", "Briefing", row["briefing"]))
    if row["drafts"]:
        lines.extend(("", "Suggestions", *("• " + draft for draft in row["drafts"])))
    lines.extend(("", "When you turn HIVE on, it looks for repeated tool failures while this PC is quiet. "
                  "It keeps up to 128 records on this PC for up to 7 days. Each records the tool and kind of failure, "
                  "never your prompts. Suggestions are drafts. HIVE never applies them. "
                  "Clearing or expiring records here leaves older backups unchanged."))
    return "\n".join(lines)


def size(count):
    return f"{count / (1 << 30):.1f} GB" if count >= 1 << 30 else f"{max(1, count >> 20)} MB"


def keeper(asked, file=None, offer=lambda row: False, progress=lambda row: None, path=KEEPER):
    """One question to the keeper. file: an opened file. offer(row): True copies it. Returns the last answer."""
    try:
        with socket.socket(socket.AF_UNIX) as line:
            line.settimeout(900)
            line.connect(path)
            extra = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [file.fileno()]))] if file else []
            line.sendmsg([json.dumps(asked).encode() + b"\n"], extra)
            with line.makefile("rb") as rows:
                for raw in rows:
                    row = json.loads(raw)
                    if "ok" in row:
                        return row
                    if "offer" in row:
                        yes = offer(row["offer"])
                        line.sendall(json.dumps({"yes": row["offer"]["sha256"] if yes else ""}).encode() + b"\n")
                    else:
                        progress(row)
    except (OSError, ValueError):
        pass
    return {"ok": False, "error": NOBODY}


def now_text(got):
    """What the page says at the top."""
    if not got.get("ok"):
        return got.get("error") or NOBODY
    now = got["now"]
    if now.get("stopped"):
        return "STOP is on, so the local model is off. Clear STOP to use it again."
    if now.get("running"):
        place = f"the graphics card ({now['card']})" if now["where"] == "card" else "the processor"
        return f"In use: {now['model']}, on {place}. {now['why']}"
    if not got["models"]:
        return "You have no local model yet. Add one you already have, or ask Trollie to look for new models."
    return "No model is running now. Trollie starts one when you ask something and stops it after five quiet minutes."


def included_chat(got):
    return (got.get("ok") and not got["now"].get("stopped")
            and not any(r.get("sha256") == CHAT_SHA for r in got["models"])
            and os.path.isfile(PRIVATE_CHAT))


def offer_text(row):
    return (f"{row['name']}\n{size(row['size'])} ({row['size']:,} bytes)\nSHA-256 {row['sha256']}\n\n{row['note']}\n\n"
            "Copy it to Troll OS? Your own file stays where it is.")


def with_models(base):
    """The Ask Trollie window plus Models and HIVE. The Home Room renderer cannot send these requests."""

    class ModelsDialog(base):
        def __init__(self, Gtk, GLib, parent, *rest):
            super().__init__(Gtk, GLib, parent, *rest)
            self._models_note = Gtk.Label(xalign=0, wrap=True, selectable=True)
            self._models_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            self._models_add = Gtk.Button(label="_Use a model I already have", use_underline=True)
            self._models_add.connect("clicked", lambda *_: self._pick_model())
            stop = Gtk.Button(label="_Stop", use_underline=True)
            stop.set_tooltip_text("End the answer and give the graphics card back.")
            stop.connect("clicked", lambda *_: self._stop_model())
            hive = Gtk.Button(label="_HIVE", use_underline=True)
            hive.set_tooltip_text("Review background work and suggestions")
            hive.connect("clicked", lambda *_: self._show_hive())
            back = Gtk.Button(label="_Back", use_underline=True)
            back.connect("clicked", lambda *_: self._stack.set_visible_child_name("ask"))
            scroll = Gtk.ScrolledWindow()
            scroll.add(self._models_list)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            for child in (back, stop, self._models_add, hive):
                row.pack_start(child, False, False, 0)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            for child, grow in ((self._models_note, False), (scroll, True), (row, False)):
                page.pack_start(child, grow, grow, 0)
            page.show_all()
            self._stack.add_named(page, "models")
            button = Gtk.Button(label="_Models", use_underline=True, visible=True)
            button.connect("clicked", lambda *_: self._show_models())
            self._profiles.get_parent().pack_end(button, False, False, 0)
            self._hive_note = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=True)
            scroll = Gtk.ScrolledWindow()
            scroll.add(self._hive_note)
            self._hive_back = Gtk.Button(label="_Back", use_underline=True)
            self._hive_back.connect("clicked", lambda *_: self._stack.set_visible_child_name(self._hive_from))
            self._hive_controls = {}
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(self._hive_back, False, False, 0)
            for action, label in (("", "Refresh"), ("enable", "Turn on"), ("disable", "Turn off"),
                                  ("run", "Run when quiet"), ("clear", "Clear history")):
                button = self._hive_controls[action] = Gtk.Button(label=label, sensitive=False)
                button.connect("clicked", lambda *_, action=action: self._show_hive(action))
                row.pack_start(button, False, False, 0)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            page.pack_start(scroll, True, True, 0)
            page.pack_start(row, False, False, 0)
            page.show_all()
            self._stack.add_named(page, "hive")
            self._hive_busy = False

        def _app_review(self, request, modality):
            if re.fullmatch(r"(?:(?:show|open)(?: me)? )?hive(?: background workers| workers| briefing)?[.?!]?",
                            " ".join(request.casefold().split())):
                self._show_hive()
                return True
            return super()._app_review(request, modality)

        def _show_hive(self, action=""):
            if self._intent.closed.is_set():
                return
            entering = self._stack.get_visible_child_name() != "hive"
            if entering:
                if action:
                    return
                self._hive_from = self._stack.get_visible_child_name()
                self._stack.set_visible_child_name("hive")
                self._hive_back.grab_focus()
            if self._hive_busy:
                return
            if action == "clear" and not self._sure("Forget the recorded HIVE failures, suggestions and briefing?", "Clear history"):
                return
            self._hive_busy = True
            stopped = self._stopped
            self._hive_note.set_text("Checking HIVE…")
            for button in self._hive_controls.values():
                button.set_sensitive(False)

            def exchange():
                from kiosk_intent import IntentError
                try:
                    return self._intent.hive(action, stopped)
                except IntentError as exc:
                    return {"ok": False, "error": str(exc)}
                except Exception:
                    return {"ok": False, "error": "The AI core did not answer. Wait a moment and refresh."}

            def show(row):
                self._hive_busy = False
                buttons = self._hive_controls
                buttons[""].set_sensitive(True)
                if row.get("ok") is not True:
                    self._hive_note.set_text("HIVE could not confirm its status. " + (row.get("error") or "Refresh to check again."))
                else:
                    self._hive_note.set_text(hive_text(row, stopped))
                    buttons["enable"].set_visible(not row["enabled"])
                    buttons["disable"].set_visible(row["enabled"])
                    buttons["enable"].set_sensitive(not stopped and not row["enabled"])
                    buttons["disable"].set_sensitive(row["enabled"])
                    buttons["run"].set_sensitive(not stopped and row["enabled"] and not row["running"])
                    buttons["clear"].set_sensitive(True)
                if not entering and self._stack.get_visible_child_name() == "hive":
                    used = buttons[action]
                    (used if used.get_visible() and used.get_sensitive() else buttons[""]).grab_focus()

            self._aside(exchange, show)

        def _aside(self, work, done):
            """work() beside the window, then done(its answer) in it."""
            def run():
                try:
                    got = work()
                except Exception as exc:   # noqa: BLE001 - the window must hear about it either way
                    got = {"ok": False, "error": str(exc) or NOBODY}
                self._idle(lambda: None if self._intent.closed.is_set() else done(got))
            threading.Thread(target=run, daemon=True, name="troll-models").start()

        def _in_window(self, ask):
            """ask() in the window's own thread, for a question in the middle of _aside. Its answer; False when the window is gone."""
            said, ready = [False], threading.Event()

            def run():
                if not self._intent.closed.is_set():
                    said[0] = ask()
                ready.set()
            self._idle(run)
            while not ready.wait(0.5):
                if self._intent.closed.is_set():
                    return False
            return said[0]

        def _show_models(self, note=""):
            self._stack.set_visible_child_name("models")
            self._models_note.set_text(note or "Looking...")
            self._aside(lambda: keeper({"list": True}), lambda got: self._fill_models(got, note))

        def _fill_models(self, got, note=""):
            self._models_note.set_text((note + "\n" if note else "") + now_text(got))
            for row in self._models_list.get_children():
                row.destroy()
            self._included = None
            if included_chat(got):
                self._included = self._gtk.Button(label="Set up included offline chat (Nanbeige, 2.79 GB)")
                self._included.connect("clicked", lambda *_: self._add_model(PRIVATE_CHAT))
                self._models_list.add(self._included)
            for model in got.get("models", ()):
                row = self._gtk.Box(orientation=self._gtk.Orientation.HORIZONTAL, spacing=8, margin=6)
                row.pack_start(self._gtk.Label(label=f"{model['name']}, {size(model['size'])}. {model['note']}", xalign=0, wrap=True), True, True, 0)
                gone = self._gtk.Button(label="Remove")
                gone.get_accessible().set_name("Remove " + model["name"])
                gone.connect("clicked", lambda _, m=model: self._remove_model(m))
                row.pack_end(gone, False, False, 0)
                self._models_list.add(row)
            self._models_list.show_all()

        def _sure(self, text, yes):
            box = self._gtk.MessageDialog(transient_for=self.dialog, modal=True, message_type=self._gtk.MessageType.QUESTION, text=text)
            box.add_button("Cancel", self._gtk.ResponseType.CANCEL)
            box.add_button(yes, self._gtk.ResponseType.OK)
            box.set_default_response(self._gtk.ResponseType.CANCEL)
            said = box.run()
            box.destroy()
            return said == self._gtk.ResponseType.OK

        def _after(self, good):
            return lambda got: self._show_models(good if got.get("ok") else got.get("error") or NOBODY)

        def _remove_model(self, model):
            if self._sure(f"Remove {model['name']} from Troll OS? This frees {size(model['size'])}. A copy you have elsewhere stays.", "Remove"):
                self._aside(lambda: keeper({"remove": model["id"]}), self._after(model["name"] + " is removed."))

        def _stop_model(self):
            self._aside(lambda: {"ok": True, "said": self._intent._exchange("/api/comp/intent/plan", STOP).get("why_line", "")},
                        lambda got: self._show_models(got.get("said") or got.get("error", "")))

        def _pick_model(self):
            box = self._gtk.FileChooserDialog(title="Choose model files, including matching picture readers", transient_for=self.dialog, modal=True)
            box.add_button("Cancel", self._gtk.ResponseType.CANCEL)
            box.add_button("Choose", self._gtk.ResponseType.OK)
            box.set_select_multiple(True)
            kinds = self._gtk.FileFilter()
            kinds.set_name("Models (GGUF, safetensors)")
            for ending in ("gguf", "GGUF", "safetensors"):
                kinds.add_pattern("*." + ending)
            box.add_filter(kinds)
            paths = box.get_filenames() if box.run() == self._gtk.ResponseType.OK else []
            box.destroy()
            if paths:
                self._add_model(*paths)

        def _add_model(self, *paths):
            self._models_add.set_sensitive(False)
            if getattr(self, "_included", None):
                self._included.set_sensitive(False)
            words = [""]
            kind = None

            def progress(row):
                self._idle(lambda: None if self._intent.closed.is_set() else
                           self._models_note.set_text(f"{words[0]}: {100 * row['read'] // max(1, row['of'])}%"))

            def offer(row):
                nonlocal kind
                if paths == (PRIVATE_CHAT,) and (row.get("sha256") != CHAT_SHA or row.get("kind") != "chat"):
                    return False
                kind = row["kind"]
                words[0] = words[0].replace("Reading", "Copying")
                return self._in_window(lambda: self._sure(offer_text(row), "Copy"))

            def work():
                # Each opened file gets its own offer and explicit yes. Never
                # start the next copy after a refusal, closed dialog or STOP.
                for i, path in enumerate(paths):
                    if self._intent.closed.is_set():
                        return {"ok": False, "error": "Model import cancelled."}
                    words[0] = f"Reading file {i + 1} of {len(paths)}"
                    try:
                        with open(path, "rb") as f:
                            got = keeper({"add": os.path.basename(path)}, f, offer, progress)
                    except OSError:
                        got = {"ok": False, "error": "That file could not be opened."}
                    if not got.get("ok"):
                        prefix = f"Kept {i} of {len(paths)}. " if len(paths) > 1 else ""
                        return {"ok": False, "error": prefix + (got.get("error") or NOBODY)}
                return got

            def done(got):
                self._models_add.set_sensitive(True)
                single = "The model is ready." if kind == "chat" else "File saved."
                self._after(single if len(paths) == 1 else f"Saved all {len(paths)} files.")(got)
            self._aside(work, done)

    return ModelsDialog
