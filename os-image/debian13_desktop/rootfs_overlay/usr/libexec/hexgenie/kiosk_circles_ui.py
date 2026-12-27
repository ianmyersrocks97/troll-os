"""Native GTK controls for the local Circles directory and separate profile picker."""
from __future__ import annotations

from kiosk_circles import Library, badge_preview
from kiosk_intent import IntentError


class LibraryPanel:
    def __init__(self, owner, Gtk, profiles):
        self.owner = owner
        self.library = Library(owner._intent, profiles, owner._recovery)
        self.change = None
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.title = Gtk.Label(label="Checking the current profile…", xalign=0)
        self.folder = Gtk.ComboBoxText()
        self.action = Gtk.ComboBoxText()
        self.value = Gtk.Entry(max_length=40)
        self.badge = Gtk.Label(label="", xalign=0)
        self.files = None
        self.rows = ()
        self.chosen = []
        self.picker = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.file = Gtk.ComboBoxText()
        self.file.connect("changed", self._file_changed)
        self.toggle = Gtk.Button(label="Add file")
        owner._bind(self.toggle, self._toggle)
        self.picker.pack_start(self.file, True, True, 0)
        self.picker.pack_end(self.toggle, False, False, 0)
        self.summary = Gtk.Label(label="", xalign=0, yalign=0, selectable=True, wrap=True, max_width_chars=68)
        self.folder.connect("changed", self._section)
        self.action.connect("changed", self._selection)
        self.value.connect("changed", self._edit)
        for widget in (self.title, self.folder, self.action, self.value, self.badge, self.picker):
            self.box.pack_start(widget, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.add(self.summary)
        self.box.pack_start(scroll, True, True, 0)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.back = Gtk.Button(label="Back to Trollie")
        self.review = Gtk.Button(label="Review change")
        self.confirm = Gtk.Button(label="Confirm change", sensitive=False)
        owner._bind(self.back, lambda _: owner._leave_library())
        owner._bind(self.review, self._review)
        owner._bind(self.confirm, self._confirm)
        actions.pack_start(self.back, False, False, 0)
        actions.pack_end(self.confirm, False, False, 0)
        actions.pack_end(self.review, False, False, 0)
        self.box.pack_end(actions, False, False, 0)
        self.box.show_all()
        self.picker.hide()
        self.badge.hide()
        self.value.hide()
        self.box.set_sensitive(False)

    def display(self, receipt=None):
        if receipt and receipt.switched:
            self.owner._reset_document = True
            self.owner.dialog.destroy()
            return
        if receipt and receipt.plan:
            self.owner._leave_library(receipt.plan)
            return
        section = receipt.section if receipt else None
        self.change = None
        self.folder.remove_all()
        self.action.remove_all()
        self.value.set_text("")
        mode = "Profiles" if self.library.profiles else "Private Circles"
        self.title.set_text("   ·   ".join(s for s in (mode, self.library.identity, self.library.badge) if s))
        selected = 0
        for index, row in enumerate(self.library.sections):
            self.folder.append_text(row.title)
            if row.key == section:
                selected = index
        self.folder.set_active(selected)
        self.folder.set_visible(not self.library.profiles)
        if receipt:
            self.summary.set_text(receipt.message)
        self.box.set_sensitive(True)
        self.owner._controls()
        self.action.grab_focus()

    def _section(self, *_):
        self.action.remove_all()
        index = self.folder.get_active()
        if 0 <= index < len(self.library.sections):
            for item in self.library.sections[index].choices:
                self.action.append_text(item.label)
            self.action.set_active(0)

    def _selected(self):
        folder = self.folder.get_active()
        action = self.action.get_active()
        if 0 <= folder < len(self.library.sections):
            section = self.library.sections[folder]
            if 0 <= action < len(section.choices):
                return section, section.choices[action]
        return None, None

    def _selection(self, *_):
        self._reset_files()
        self.badge.hide()
        _, choice = self._selected()
        if choice is None:
            return
        self.value.set_text("")
        self.value.set_visibility(choice.action != "join")
        self.value.set_placeholder_text(choice.prompt or "")
        self.value.set_visible(bool(choice.prompt))
        self.review.set_label("Choose my files" if choice.slot else "Review tool" if choice.tool else
                              "View creator" if choice.action == "creator" else "Review change")
        self._edit()

    def _reset_files(self):
        self.files = None
        self.rows = ()
        self.chosen.clear()
        self.file.remove_all()
        self.picker.hide()

    def _pick(self, choice):
        from kiosk_files import NativeFiles
        files = NativeFiles(self.library.intent)

        def candidates():
            return tuple(row for row in files.inputs() if choice.slot.accepts(row.name))

        def display(rows):
            if self._selected()[1] is not choice:
                self.owner._controls()
                return
            if not rows:
                self.summary.set_text("No matching files in " + files.folder + ". Choose your files again to refresh.")
                self.owner._controls()
                return
            self.files = files
            self.rows = rows
            for item in rows:
                self.file.append_text(f"{item.name} · {item.stamp[2]:,} bytes")
            self.picker.show()
            self.review.set_label("Review with my files")
            self.file.set_active(0)
            self.owner._controls()
            self.file.grab_focus()

        self.summary.set_text("Checking this profile’s files…")
        self.owner._work(candidates, display)

    def _file_changed(self, *_):
        _, choice = self._selected()
        if not self.files or not choice or not choice.slot:
            return
        index = self.file.get_active()
        item = self.rows[index] if 0 <= index < len(self.rows) else None
        slot = choice.slot
        total = sum(row.stamp[2] for row in self.chosen)
        current = item in self.chosen
        self.toggle.set_label("Remove file" if current else "Add file")
        can_add = (item is not None and len(self.chosen) < slot.maximum
                   and total + item.stamp[2] <= 8 << 20
                   and all(row.name.casefold() != item.name.casefold() for row in self.chosen))
        self.toggle.set_sensitive(current or can_add)
        self.review.set_sensitive(slot.minimum <= len(self.chosen) <= slot.maximum)
        count = "one file" if slot.maximum == 1 else f"{slot.minimum}–{slot.maximum} files in order"
        names = "\n".join(f"{i}. {row.name}" for i, row in enumerate(self.chosen, 1))
        self.summary.set_text(f"Choose {count} from {self.files.folder} · {', '.join(slot.suffixes)}\n"
                              f"{total:,} bytes selected · 8 MiB maximum\n" + names)

    def _toggle(self, _modality):
        index = self.file.get_active()
        if not self.files or not 0 <= index < len(self.rows) or not self.toggle.get_sensitive():
            return
        item = self.rows[index]
        if item in self.chosen:
            self.chosen.remove(item)
        else:
            self.chosen.append(item)
        self._file_changed()

    def _edit(self, *_):
        self.change = None
        self.library.cancel()
        self.confirm.set_sensitive(False)
        self.review.set_sensitive(True)
        if self.library.recovery:
            self.summary.set_text("STOP stays active. Choose an existing adult profile for a separate review.")
        elif self.library.profiles:
            self.summary.set_text("Choose a local profile. Switching clears this room and locks open vaults.")
        else:
            section, choice = self._selected()
            info = [value for value in (section.info if section else "", choice.info if choice else "") if value]
            style = choice.preview if choice else None
            if choice and choice.action in ("style", "keep_badge"):
                style = dict(choice.fields)["glyph"], self.value.get_text().strip()
                info.append("Enter a six-digit hex color to preview the badge. " +
                            ("Only the glyph and color will be shared." if choice.action == "style"
                             else "This badge will stay private."))
            if choice and choice.slot:
                info.append("Use your own files on this device. Only the tool settings are shared.")
            mark = badge_preview(*style) if style else ""
            self.badge.set_visible(bool(mark))
            if mark:
                self.badge.set_markup(mark)
            self.summary.set_text("\n".join(info) or "On this device only. Choose your tools or a Circle, then review an action.")

    def _review(self, modality):
        section, choice = self._selected()
        if not choice:
            return
        if choice.slot:
            if self.files is None:
                self._pick(choice)
                return
            if not choice.slot.minimum <= len(self.chosen) <= choice.slot.maximum:
                return
        try:
            self.change = self.library.review(section, choice, self.value.get_text())
        except IntentError as exc:
            self.change = None
            self.summary.set_text(str(exc))
            self.confirm.set_sensitive(False)
            return
        if choice.tool or choice.action == "creator":
            # Viewing a creator is read-only. Tools still require a separate Genie approval.
            self._confirm(modality)
            return
        self.summary.set_text(self.change.summary)
        self.review.set_sensitive(False)
        self.confirm.set_sensitive(True)
        # Avoid double-taps or held Enter being accepted as confirmation.
        self.action.grab_focus()

    def _confirm(self, modality):
        change, self.change = self.change, None
        if change is None:
            return
        self.confirm.set_sensitive(False)
        self.summary.set_text("Preparing the plan…" if change.choice.tool else
                              "Opening creator…" if change.choice.action == "creator" else "Applying this change…")
        files, chosen = self.files, tuple(self.chosen)

        def apply():
            selection = files.select(chosen, modality) if change.choice.slot else None
            return self.library.apply(change, modality, selection)

        self.owner._work(apply, self.display)

    def clear(self):
        self._reset_files()
        self.badge.set_text("")
        self.badge.hide()
        self.change = None
        self.library.discard()
        self.folder.remove_all()
        self.action.remove_all()
        self.value.set_text("")
        self.summary.set_text("")
        self.title.set_text("")
