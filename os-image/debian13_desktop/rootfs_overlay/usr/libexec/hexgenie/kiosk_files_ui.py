"""Native GTK result preview, private export and explicit file selection for a fresh request."""
from __future__ import annotations

import threading

from kiosk_files import NativeFiles
from kiosk_intent import IntentError, SessionChanged
from kiosk_playback import Playback
from kiosk_preview import preview


class FilesPanel:
    def __init__(self, owner, Gtk, picking):
        self.owner = owner
        self.picking = picking
        self.files = NativeFiles(owner._intent)
        self.rows = ()
        self.selected = []
        self._playing = None
        self.model = self.drag = None
        self.revision = 0
        self.drawing = False
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.title = Gtk.Label(label="Checking this profile…", xalign=0)
        self.combo = Gtk.ComboBoxText()
        self.combo.connect("changed", self._choose)
        self.text = Gtk.TextView(editable=False, cursor_visible=False, accepts_tab=False,
                                 wrap_mode=Gtk.WrapMode.WORD_CHAR)
        scroll = Gtk.ScrolledWindow()
        scroll.add(self.text)
        for widget in (self.title, self.combo):
            self.box.pack_start(widget, False, False, 0)
        if not picking:
            self._setup_model(Gtk)
        self.box.pack_start(scroll, True, True, 0)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.back = Gtk.Button(label="Back to Trollie")
        self.show = Gtk.Button(label="Add to request" if picking else "Preview")
        self.review = Gtk.Button(label="Use selected files" if picking else "Review save")
        self.confirm = Gtk.Button(label="Confirm save", sensitive=False)
        self.play = Gtk.Button(label="Play WAV")
        self.play.set_tooltip_text("Play up to 30 seconds on this device. Choose Stop to end playback.")
        owner._bind(self.play, self._play)
        owner._bind(self.back, lambda _: owner._leave_library())
        owner._bind(self.show, self._show)
        owner._bind(self.review, self._review)
        owner._bind(self.confirm, self._confirm)
        actions.pack_start(self.back, False, False, 0)
        actions.pack_start(self.play, False, False, 0)
        if not picking:
            # Pack the new control at the far end to preserve the existing
            # keyboard order for preview and the two save steps.
            self.revise = Gtk.Button(label="New version", sensitive=False)
            self.revise.set_tooltip_text("Change the settings of this personal result. The original stays in Results.")
            owner._bind(self.revise, self._revise)
            actions.pack_end(self.revise, False, False, 0)
            actions.pack_end(self.confirm, False, False, 0)
        actions.pack_end(self.review, False, False, 0)
        actions.pack_end(self.show, False, False, 0)
        self.box.pack_end(actions, False, False, 0)
        self.box.show_all()
        self._reset()
        self.box.set_sensitive(False)

    def _setup_model(self, Gtk):
        from gi.repository import Gdk

        self.image = Gtk.Image()
        self.area = Gtk.EventBox()
        self.area.add(self.image)
        self.area.set_can_focus(True)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                             Gdk.EventMask.BUTTON1_MOTION_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        self.area.connect("button-press-event", self._start)
        self.area.connect("button-release-event", self._release)
        self.area.connect("motion-notify-event", self._move)
        self.area.connect("key-press-event", self._key)
        self.box.pack_start(self.area, False, False, 0)
        self.views = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for label in ("2D", "2.5D", "3D", "−", "+", "Reset view"):
            button = Gtk.Button(label=label)
            self.owner._bind(button, lambda _, name=label: self._view(name))
            self.views.pack_start(button, False, False, 0)
        self.box.pack_start(self.views, False, False, 0)

    def _message(self, message):
        self.text.get_buffer().set_text(message)

    def load(self):
        return self.files.inputs(projects=True) if self.picking else self.files.history()

    def display(self, rows):
        self.rows = rows
        selected = 0
        for i, row in enumerate(rows):
            if self.picking:
                label = ("Code folder · " + row.name if row.project else f"{row.name} · {row.stamp[2]:,} bytes")
            else:
                label = f"{row.name} · {row.size:,} bytes · {row.task[-8:]}"
                if row.task == self.owner.task_id:
                    selected = i
            self.combo.append_text(label)
        title = "Files or a code folder" if self.picking else "Results on this device"
        self.title.set_text(title + "  ·  " + self.files.folder)
        self.combo.set_active(selected if rows else -1)
        self._choose()
        self.owner._controls()
        (self.combo if rows else self.back).grab_focus()

    def _current(self):
        i = self.combo.get_active()
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def _reset(self):
        if self._playing is not None:
            self._playing.stop()
            self._playing = None
        self.play.hide()
        self.play.set_label("Play WAV")
        self.revision += 1
        self.model = self.drag = None
        self.files.pending = None
        self.confirm.set_sensitive(False)
        if not self.picking:
            self.revise.set_sensitive(False)
            self.revise.hide()
            self.views.hide()
            self.area.hide()
            self.image.clear()

    def _choose(self, *_):
        self._reset()
        item = self._current()
        self.show.set_sensitive(item is not None)
        self.review.set_sensitive(bool(self.selected) if self.picking else item is not None)
        if self.picking:
            if item and item.project:
                self.show.set_label("Use folder")
                self.show.set_sensitive(not self.selected)
                self._message("Remove the selected files before choosing a folder." if self.selected else
                              "Attach a local snapshot of source files in this folder and its subfolders. "
                              "Hidden files, links, dependencies and common credential files are skipped. "
                              "Check for embedded secrets first.\n"
                              "Up to 1,000 files, 512 KiB each and 8 MiB total. Try “Map this codebase”.")
                return
            if item and item.name.lower().endswith(".wav"):
                self.play.show()
            self.show.set_label("Remove file" if item in self.selected else "Add file")
            names = "\n".join(x.name for x in self.selected)
            self._message(("Choose up to 16 files totaling at most 32 MiB. Review the request separately.\n" + names)
                          if item else "Copy files or a code folder into the folder shown above, then reopen Add files.")
        elif item:
            message = f"{item.mime} · SHA-256  {item.digest}\nPreview verified bytes or save a private copy."
            if item.parent_id:
                message += f"\nBased on result {item.parent_id[-8:]}."
            if item.editable:
                self.revise.set_sensitive(True)
                self.revise.show()
                message += "\nNew version starts with " + " · ".join(item.editable[1]) + ". The original stays here."
            self._message(message)
        else:
            self._message("Completed files from this profile will appear here.")

    def _revise(self, modality):
        item, revision = self._current(), self.revision
        if self.picking or item is None or not item.editable or self.owner._library is not self:
            return
        self.confirm.set_sensitive(False)
        self._message("Checking your saved result…")

        def selected(version):
            if self.owner._library is self and self.revision == revision and self._current() is item:
                self.owner._start_version(version)

        self.owner._work(lambda: self.files.choose_version(item, modality), selected)

    def _show(self, _modality):
        item = self._current()
        if not item:
            return
        if self.picking:
            if item.project:
                if not self.selected:
                    self._project(item, _modality)
                return
            if item in self.selected:
                self.selected.remove(item)
            elif len(self.selected) >= 16 or sum(x.stamp[2] for x in self.selected) + item.stamp[2] > 32 << 20:
                self._message("Choose at most 16 files totaling 32 MiB. Remove a file to free space.")
                return
            else:
                self.selected.append(item)
            self._choose()
            return
        self._reset()
        self.review.set_sensitive(True)
        self._message("Checking this task and its file…")
        self.owner._work(lambda: preview(self.files, item), self._preview)

    def _project(self, item, modality):
        self._reset()
        revision = self.revision
        self._message("Preparing a private snapshot of the source files…")

        def collect():
            try:
                return self.files.select_project(item, modality)
            except SessionChanged:
                raise
            except IntentError as exc:
                # A size or eligibility problem must not erase the user's typed request.
                self.files.check()
                return str(exc)

        def ready(selection):
            if self.owner._library is not self or self.revision != revision or self._current() is not item:
                return
            if isinstance(selection, str):
                self._message(selection)
            else:
                self.owner._attach_files(selection)

        self.owner._work(collect, ready)

    def _play(self, modality):
        if self._playing is not None:
            self._playing.stop()
            return
        item = self._current()
        if item is None or self.confirm.is_sensitive() or modality not in ("pointer", "keyboard"):
            return
        playing = self._playing = Playback(self.files)
        self.play.set_label("Stop")
        self._message("Checking this WAV for local playback. Preview is limited to 30 seconds.")

        def finished(message, revoked=False):
            if self.owner._intent.closed.is_set() or self._playing is not playing:
                return False
            self._playing = None
            if revoked or not self.owner._current():
                self.owner._reset_document = True
                self.owner.dialog.destroy()
                return False
            self.play.set_label("Play WAV")
            self._message(message)
            return False

        def run():
            try:
                message = playing.play(item, self.picking, modality)
            except SessionChanged:
                self.owner._idle(finished, "", True)
            except IntentError as exc:
                self.owner._idle(finished, str(exc))
            except Exception:
                self.owner._idle(finished, "", True)
            else:
                self.owner._idle(finished, message)

        threading.Thread(target=run, daemon=True, name="genie-speaker").start()

    def _review(self, modality):
        if self.picking:
            chosen = tuple(self.selected)
            if chosen:
                self._reset()
                self.owner._work(lambda: self.files.select(chosen, modality), self.owner._attach_files)
            return
        item = self._current()
        if item:
            self._reset()
            self._message(self.files.review_export(item))
            self.confirm.set_sensitive(True)
            self.review.set_sensitive(False)
            self.combo.grab_focus()

    def _confirm(self, modality):
        item = self._current()
        self.confirm.set_sensitive(False)
        self._message("Verifying the original and saving a private copy…")

        def saved(message):
            self._choose()
            self._message(message)
            self.owner._controls()

        self.owner._work(lambda: self.files.export(item, modality), saved)

    def _preview(self, view):
        self._message(view.text)
        self.review.set_sensitive(True)
        if not self.picking and self._current() and self._current().editable:
            self.revise.set_sensitive(True)
            self.revise.show()
        if view.image:
            self._pixels(*view.image)
            if self._current() and self._current().mime == "audio/wav":
                self.play.show()
        if view.model:
            self.model = view.model
            self.views.show()
            self._view("3D")
        self.owner._controls()

    def _pixels(self, w, h, data):
        from gi.repository import GdkPixbuf, GLib
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4)
        self.image.set_from_pixbuf(pixbuf)
        self.area.show()

    def _view(self, name):
        if not self.model:
            return
        if name in ("−", "+"):
            self.zoom = min(2.6, max(.5, self.zoom * (1.2 if name == "+" else .833)))
        else:
            self.mode = self.mode if name == "Reset view" else name
            self.yaw, self.pitch, self.zoom = self.model.pose(self.mode)
        self._paint()

    def _rotate(self, dx, dy):
        self.yaw += dx
        self.pitch = min(1.56, max(-1.56, self.pitch + dy))
        self._paint()

    def _start(self, _, event):
        if self.model and event.button == 1:
            self.drag = (event.x, event.y)
            self.area.grab_focus()
            return True
        return False

    def _release(self, *_):
        self.drag = None
        return True

    def _move(self, _, event):
        if self.model and self.drag is not None:
            self._rotate((event.x - self.drag[0]) * .012, (event.y - self.drag[1]) * .012)
            self.drag = (event.x, event.y)
            return True
        return False

    def _key(self, _, event):
        from gi.repository import Gdk
        if not self.model:
            return False
        key = Gdk.keyval_name(event.keyval)
        angles = {"Left": (-.15, 0), "Right": (.15, 0), "Up": (0, -.15), "Down": (0, .15)}
        commands = {"plus": "+", "minus": "−", "KP_Add": "+", "KP_Subtract": "−", "Home": "Reset view"}
        if key in angles:
            self._rotate(*angles[key])
        elif key in commands:
            self._view(commands[key])
        else:
            return False
        return True

    def _paint(self):
        # Coalesce pointer motion. One bounded CPU projection may run at a time.
        self.revision += 1
        if self.drawing or not self.model:
            return
        self.drawing = True
        revision = self.revision
        args = (self.model, 600, 330, self.yaw, self.pitch, self.zoom, self.mode == "3D")

        def finish(data, stale):
            self.drawing = False
            if self.owner._library is not self or self.owner._intent.closed.is_set():
                return False
            if stale or not self.owner._current():
                self.owner._reset_document = True
                self.owner.dialog.destroy()
            elif revision != self.revision:
                if self.model:
                    self._paint()
            elif data is None:
                self._message("This model is too complex to preview. You can still save the verified file.")
            else:
                self._pixels(args[1], args[2], data)
            return False

        def run():
            try:
                from kiosk_model import project
                data = project(*args)
            except Exception:
                data = None
            try:
                self.files.check()
            except Exception:
                self.owner._idle(finish, None, True)
            else:
                self.owner._idle(finish, data, False)

        threading.Thread(target=run, daemon=True, name="genie-model").start()

    def clear(self):
        self._reset()
        self.selected.clear()
        self.rows = ()
        self.files.results = self.files.choices = ()
        self.combo.remove_all()
        self._message("")
        self.title.set_text("")
