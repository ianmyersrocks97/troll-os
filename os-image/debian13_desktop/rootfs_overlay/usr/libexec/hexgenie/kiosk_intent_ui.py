"""GTK-only Genie review surface. No DOM, script evaluation, automation or IPC methods."""
from __future__ import annotations

import threading
import time

from kiosk_circles_ui import LibraryPanel
from kiosk_files_ui import FilesPanel
from kiosk_contract import STOP_WORDS
from kiosk_intent import IntentError, NativeIntent, SessionChanged


def activation(event, Gdk):
    """Require a native device event. GTK programmatic activations carry no authority."""
    if event is None or event.send_event or event.get_device() is None:
        return None
    if event.type == Gdk.EventType.BUTTON_RELEASE and event.get_button() == (True, 1):
        return "pointer"
    if event.type == Gdk.EventType.TOUCH_END:
        return "pointer"
    if event.type == Gdk.EventType.KEY_PRESS and event.get_keyval()[1] in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
        return "keyboard"
    return None


CLEARING = ("Clearing STOP. It stays on until this is done. If you are asked for your password, type it first. On a busy drive this can take "
            "three minutes. Closing this window does not cancel it. This window closes when STOP is off, or tells you what went wrong.")


def _set_cancel_clarification_visible(dialog, visible):
    btn = getattr(dialog, "_cancel_clarification", None)
    if btn is not None:
        btn.show() if visible else btn.hide()


def _set_cancel_clarification_sensitive(dialog, sensitive):
    btn = getattr(dialog, "_cancel_clarification", None)
    if btn is not None:
        btn.set_sensitive(sensitive)


class IntentDialog:
    _clearing = 0        # since when STOP is being cleared

    def __init__(self, Gtk, GLib, parent, text, current, on_close):
        from gi.repository import Gdk

        self._current = current
        self._idle = GLib.idle_add
        self._gtk = Gtk
        self._intent = NativeIntent()
        self._library = None
        self._selection = None
        self._version = None
        self._reset_document = False
        self._busy = False
        self._checking = False
        self._review = None
        self._clarification = None
        self._clarification_message = None
        self._poll_job = False
        self.task_id = self.task_state = None
        self._ready = False
        self._can_speak = False
        self._can_guide = False
        self._can_shortcut = False
        self._stopped = False
        self._recovery = None
        self._recording = None
        self._record_button = None
        self.dialog = Gtk.Dialog(title="Ask Trollie", transient_for=parent, modal=True, destroy_with_parent=True)
        self.dialog.set_default_size(640, 380)
        self.dialog.set_border_width(16)
        self._stack = Gtk.Stack()
        self.dialog.get_content_area().pack_start(self._stack, True, True, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._stack.add_named(box, "ask")
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Ask Trollie   ·   Private on this device", xalign=0)
        self._circles = Gtk.Button(label="Circles", sensitive=False)
        self._profiles = Gtk.Button(label="Profiles", sensitive=False)
        self._results = Gtk.Button(label="Results", sensitive=False)
        self._attach = Gtk.Button(label="Add files", sensitive=False)
        self._attach.set_tooltip_text("Choose files or a project folder from this profile’s Downloads/HIVE folder.")
        header.pack_start(title, True, True, 0)
        header.pack_end(self._profiles, False, False, 0)
        header.pack_end(self._circles, False, False, 0)
        header.pack_end(self._results, False, False, 0)
        self.entry = Gtk.Entry(placeholder_text="What would you like to create?", max_length=4096)
        self.entry.set_sensitive(False)
        self.entry.connect("changed", self._edited)
        self.readback = Gtk.TextView(editable=False, cursor_visible=False, accepts_tab=False,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR)
        panel = Gtk.ScrolledWindow()
        panel.add(self.readback)
        self._alternative = Gtk.Button(label="Use guided alternative", no_show_all=True)
        self._cancel_clarification = Gtk.Button(label="Start over", no_show_all=True)
        self._show("Checking the active profile…")
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._plan = Gtk.Button(label="Review plan", sensitive=False)
        self._confirm = Gtk.Button(label="Approve and run", sensitive=False)
        self._speak = Gtk.Button(label="Dictate", sensitive=False)
        self._guided = Gtk.Button(label="Guided", sensitive=False, no_show_all=True)
        self._guided.set_tooltip_text("Try a calculation, a rose, a game or film with a rose, music, or an example of tool 1 to 720.")
        self._read = Gtk.Button(label="Read aloud", sensitive=False)
        close = self._close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: self.dialog.destroy())
        actions.pack_start(close, False, False, 0)
        actions.pack_start(self._speak, False, False, 0)
        actions.pack_start(self._guided, False, False, 0)
        actions.pack_start(self._read, False, False, 0)
        actions.pack_end(self._confirm, False, False, 0)
        actions.pack_end(self._plan, False, False, 0)
        box.pack_start(header, False, False, 0)
        request_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        request_line.pack_start(self.entry, True, True, 0)
        request_line.pack_start(self._attach, False, False, 0)
        box.pack_start(request_line, False, False, 0)
        shortcuts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        shortcuts.pack_start(Gtk.Label(label="Voice shortcuts · until closed", xalign=0), True, True, 0)
        self._teach = Gtk.Button(label="Teach shortcut", sensitive=False)
        self._recall = Gtk.Button(label="Use shortcut", sensitive=False)
        self._forget = Gtk.Button(label="Forget", sensitive=False)
        self._teach.set_tooltip_text("Type a request and record a short phrase twice. No audio file is saved.")
        self._recall.set_tooltip_text("Speak a taught phrase to recall an editable draft. This never runs it.")
        self._forget.set_tooltip_text("Forget all voice shortcuts in this dialog.")
        for button in (self._teach, self._recall, self._forget):
            shortcuts.pack_start(button, False, False, 0)
        box.pack_start(shortcuts, False, False, 0)
        box.pack_start(panel, True, True, 0)
        box.pack_start(self._alternative, False, False, 0)
        box.pack_start(self._cancel_clarification, False, False, 0)
        box.pack_start(actions, False, False, 0)

        def activate(button, event):
            modality = activation(event, Gdk)
            if not modality or not self._ready or not self._current() or self._library is not None:
                return False
            if button is self._record_button and self._recording is not None:
                self._recording.set()
                button.set_sensitive(False)
                self._show("Transcribing on this device…" if button in (self._speak, self._guided)
                           else "Checking the shortcut…")
                return True
            if self._busy or self._poll_job:
                return False
            if button in (self._teach, self._recall):
                if (not self._can_shortcut or self._stopped or self._selection is not None or self._version is not None
                        or not button.is_sensitive() or not button.get_mapped()):
                    return False
                request = self.entry.get_text() if button is self._teach else None
                self._review = None
                self._intent.dismiss_review()
                self._record_button = button
                finished = self._recording = threading.Event()
                button.set_label("Finish")
                self._show("Say a short phrase now. Listening for up to 4 seconds. Close to discard.")
                self._work(lambda: self._intent.shortcut(finished, request), self._dictated)
            elif button in (self._speak, self._guided) and self._can_speak and not self._stopped:
                guided = button is self._guided
                if guided and (not self._can_guide or self._selection is not None or self._version is not None):
                    return False
                if not button.is_sensitive() or not button.get_mapped():
                    return False
                self._review = None
                self._intent.dismiss_review()
                self._intent.shortcuts.discard_pending()
                self._record_button = button
                finished = self._recording = threading.Event()
                version = self._version
                button.set_label("Finish speaking")
                self._show("Listening for up to 15 seconds. Choose Finish speaking or close to discard.")
                self._work(lambda: self._dictate(finished, version, guided), self._dictated)
            elif button is self._confirm and self._review is not None:
                review, self._review = self._review, None
                self._selection = None
                self._attach.set_label("Add files")
                self._clearing = time.monotonic() if self._stopped else 0
                self._show(CLEARING if self._stopped else "Submitting the approved plan…")
                self._work(lambda: self._intent.confirm(review, modality), self._result)
            elif button is self._plan and self._review is None and self._recovery is None:
                if self._stopped:
                    self._work(self._intent.review_stop, self._result)
                    return True
                request = self.entry.get_text()
                selection, version, clar = self._selection, self._version, self._clarification
                if selection is None and version is None and clar is None and self._app_review(request, modality):
                    return True
                self._last_plan_modality = modality
                self._show("Preparing the plan…")
                self._work(lambda: self._intent.plan(request, selection, version=version, clarification_context=clar), self._result)
            return True

        def bind(button, action):
            def trigger(_, event):
                modality = activation(event, Gdk)
                if (not modality or self._busy or not self._ready or not self._current()
                        or not button.is_sensitive() or not button.get_mapped()):
                    return False
                action(modality)
                return True

            button.connect("key-press-event", trigger)
            button.connect("clicked", lambda b: trigger(b, Gtk.get_current_event()))

        self._bind = bind
        bind(self._circles, lambda _: self._open_library(False))
        bind(self._profiles, lambda _: self._open_library(True))
        bind(self._results, lambda _: self._open_files(False))
        bind(self._attach, lambda _: self._open_files(True))
        bind(self._forget, self._forget_shortcuts)
        bind(self._read, self._read_aloud)
        bind(self._alternative, self._use_alternative)
        bind(self._cancel_clarification, self._clear_clarification)

        for button in (self._plan, self._confirm, self._speak, self._guided, self._teach, self._recall):
            # GTK may finish keyboard activation on a timer with no event. Consume the real key press here.
            button.connect("key-press-event", activate)
            button.connect("clicked", lambda b: activate(b, Gtk.get_current_event()))
        self.entry.connect("activate", lambda _: activate(self._plan, Gtk.get_current_event()))

        def entry_key(_entry, event):
            if self._review is not None and event.keyval == Gdk.KEY_Tab and not event.state & Gdk.ModifierType.SHIFT_MASK:
                self._confirm.grab_focus()
                return True
            return False

        self.entry.connect("key-press-event", entry_key)

        def destroyed(*_):
            self._selection = None
            self._version = None
            self._clarification = None
            self._clarification_message = None
            self._intent.close()
            on_close(self._reset_document)

        def opened(status):
            speech, stop = status
            self._ready = True
            self._stopped = stop is not None
            if self._stopped:
                self._plan.set_label("Review STOP")
                self._confirm.set_label("Clear STOP")
                if self._intent.profile_kind == "child":
                    self._recovery = stop
                    self._profiles.set_label("Switch to adult")
                    self._show("STOP is active. An adult must switch to their profile and review STOP separately.")
                else:
                    self._show("STOP is active. Keep it in place by closing this window, or review it here.")
                self._controls()
                self._close.grab_focus()
                GLib.timeout_add(1000, self._refresh)
                return
            # A local STOP must hide a draft even with a Coordinator check in flight.
            if not self._watch_stop():
                return
            GLib.timeout_add(150, self._watch_stop)
            self._can_speak = speech.get("ready") is True
            self._can_guide = self._can_speak and speech.get("creator_guide") is True
            self._guided.set_visible(self._can_guide)
            self._can_shortcut = bool(speech.get("shortcut_generation"))
            self._read.set_tooltip_text(self._intent.speech_output.get("reason")
                                        or "Review a narration job. Play the WAV from Results after approval.")
            self._speak.set_tooltip_text(speech.get("reason") or "Record up to 15 seconds for review.")
            self.entry.set_text(text)
            self._edited()
            if not self._can_speak and not text:
                message = speech.get("reason") or "Dictation is unavailable. Type your request instead."
                if self._can_shortcut:
                    message += "\nFor a voice shortcut, type a request and teach a short phrase twice."
                self._show(message)
            self.entry.grab_focus()
            GLib.timeout_add(1000, self._refresh)

        self.dialog.connect("destroy", destroyed)
        self.dialog.connect("response", lambda *_: self.dialog.destroy())
        self.dialog.show_all()
        self._work(self._intent.status, opened)

    def _show(self, message):
        self._suggested = None
        self._alternative.hide()
        self.readback.get_buffer().set_text(message)

    def _clear_clarification(self, _modality=None):
        self._clarification = None
        self._clarification_message = None
        _set_cancel_clarification_visible(self, False)
        self.entry.set_text("")
        self._edited()
        self.entry.grab_focus()

    def _use_alternative(self, _modality):
        if (self._suggested and not self._stopped and not self._review
                and self._selection is None and self._version is None and not self._poll_job):
            self._clarification = None
            self._clarification_message = None
            _set_cancel_clarification_visible(self, False)
            self.entry.set_text(self._suggested)
            self._show("Check the guided wording before choosing Review plan.")
            self.entry.grab_focus()

    def _forget_shortcuts(self, _modality):
        self._intent.shortcuts.clear()
        self._edited()
        context = "Based on " + self._version.summary + "\n" if self._version else ""
        self._show(context + "All voice shortcuts forgotten. Your typed draft is unchanged.")

    def _read_aloud(self, _modality):
        text = self.entry.get_text()
        self._intent.shortcuts.discard_pending()
        self._review = None
        self._clarification = None
        self._clarification_message = None
        _set_cancel_clarification_visible(self, False)
        self._show("Preparing a local narration job. Approve to save a WAV, then play it from Results.")
        self._work(lambda: self._intent.read_aloud(text), self._result)

    def _open_library(self, profiles):
        if self._library is not None or self._recording is not None or self._poll_job:
            return
        self._review = None
        self._clarification = None
        self._clarification_message = None
        _set_cancel_clarification_visible(self, False)
        self._selection = None
        self._clear_version()
        self._attach.set_label("Add files")
        self._intent.dismiss_review()
        self.entry.set_text("")
        self._edited()
        panel = self._library = LibraryPanel(self, self._gtk, profiles)
        self._stack.add_named(panel.box, "library")
        self._stack.set_visible_child(panel.box)
        self._work(panel.library.load, lambda _: panel.display())

    def _open_files(self, picking):
        if self._library is not None or self._recording is not None or self._poll_job or self._stopped:
            return
        self._intent.shortcuts.discard_pending()
        self._review = None
        self._clarification = None
        self._clarification_message = None
        _set_cancel_clarification_visible(self, False)
        self._intent.dismiss_review()
        clear = picking and (self._selection is not None or self._version is not None)
        self._selection = None
        self._clear_version()
        self._attach.set_label("Add files")
        if clear:
            self._edited()
            self.entry.grab_focus()
            return
        self._show("Review the next request before approving.")
        panel = self._library = FilesPanel(self, self._gtk, picking)
        self._stack.add_named(panel.box, "files")
        self._stack.set_visible_child(panel.box)
        self._work(panel.load, panel.display)

    def _attach_files(self, selection):
        self._clarification = None
        self._clarification_message = None
        _set_cancel_clarification_visible(self, False)
        self._selection = selection
        if selection.project:
            self._attach.set_label("Clear folder")
            if not self.entry.get_text().strip():
                self.entry.set_text("Map this codebase")
        else:
            self._attach.set_label(f"Clear files ({len(selection.copies)})")
        self._leave_library()
        self._edited()

    def _start_version(self, version):
        self._clarification = None
        self._clarification_message = None
        _set_cancel_clarification_visible(self, False)
        self._selection = None
        self._version = version
        self._attach.set_label("Start fresh")
        self.entry.set_placeholder_text("What would you like to change?")
        self.entry.set_text("")
        self._leave_library()
        self._edited()

    def _clear_version(self):
        if self._version is not None:
            self._version = None
            self.entry.set_placeholder_text("What would you like to create?")
            self.entry.set_text("")

    def _leave_library(self, plan=None):
        if self._library is not None:
            panel, self._library = self._library, None
            self._stack.set_visible_child_name("ask")
            panel.clear()
            panel.box.destroy()
        if plan is not None:
            self._result(plan)
        else:
            self._controls()
            self.entry.grab_focus()

    def _controls(self):
        ready = self._ready and not self._busy and not self._poll_job
        if self._library is not None:
            self._library.box.set_sensitive(ready)
            ready = False
        self._circles.set_sensitive(ready and not self._stopped)
        self._results.set_sensitive(ready and not self._stopped)
        self._attach.set_sensitive(ready and not self._stopped)
        self._profiles.set_sensitive(ready and (not self._stopped or self._recovery is not None))
        saved, repeat = self._intent.shortcuts.state()
        plain = self._selection is None and self._version is None
        available = ready and self._can_shortcut and not self._stopped and plain
        self._forget.set_sensitive(ready and bool(saved or repeat))
        self._speak.set_sensitive(ready and self._can_speak and not self._stopped)
        self._guided.set_sensitive(ready and self._can_guide and not self._stopped and plain)
        self._read.set_sensitive(ready and not self._stopped and self._review is None and plain
                                 and self._intent.speech_output.get("ready") is True
                                 and bool(self.entry.get_text().strip()))
        self._teach.set_sensitive(available and bool(self.entry.get_text().strip()))
        self._recall.set_sensitive(available and bool(saved) and not repeat)
        if self._record_button is not self._teach:
            self._teach.set_label("Repeat shortcut" if repeat else "Teach shortcut")
        if self._record_button is not None and self._ready:
            self._record_button.set_sensitive(not self._recording.is_set())
        self.entry.set_sensitive(ready and not self._stopped)
        _set_cancel_clarification_sensitive(self, ready and not self._stopped and self._clarification is not None)
        self._plan.set_sensitive(ready and self._recovery is None and self._review is None
                                 and (self._stopped or bool(self.entry.get_text().strip())))
        self._confirm.set_sensitive(ready and self._review is not None)

    def _app_review(self, request, modality):
        """Only the GNOME desktop has a trusted installed-app picker."""
        return False

    def _open_apps_picker(self, query, modality):
        """Only the GNOME desktop has a trusted installed-app picker."""
        return False

    def _edited(self, *_):
        self._review = None
        self._intent.dismiss_review()
        self._intent.shortcuts.discard_pending()
        self.task_id = self.task_state = None
        if self._clarification is not None and self._clarification_message:
            self._show(self._clarification_message)
            _set_cancel_clarification_visible(self, True)
            self._controls()
            return
        message = "Review the steps here before approving. Super+Escape stops work."
        if self._can_guide and not self.entry.get_text().strip() and not self._selection and not self._version:
            message += ("\nFor a calculation, rose, music or tool example, try Guided first. "
                        "Say “What is six times four?” or “Make a game with a blue rose”. "
                        "For other requests, use Dictate. Check the draft before review.")
        if self._selection:
            message += "\nSelected on this device · " + self._selection.summary
        if self._version:
            message = ("Based on " + self._version.summary + "\n" + self._version.hint
                       + "\nThe original stays in Results. " + message)
        self._show(message)
        self._controls()

    def _dictate(self, finished, version, guided=False):
        if version is not None:
            version.check(self._intent)
        result = self._intent.dictate(finished, guided=True) if guided else self._intent.dictate(finished)
        if version is not None:
            version.check(self._intent)
        return result

    def _dictated(self, result):
        text, message, *alternative = result
        self._record_button = None
        self._recording = None
        self._speak.set_label("Dictate")
        self._guided.set_label("Guided")
        self._recall.set_label("Use shortcut")
        if text:
            self.entry.set_text(text)
        if alternative and (self._selection is not None or self._version is not None):
            message = "Check the dictated words before choosing Review plan."
            alternative = []
        if self._version:
            message = "Based on " + self._version.summary + "\n" + message
        self._show(message)
        if alternative and self._can_guide and not self._stopped:
            self._suggested = alternative[0]
            self._alternative.show()
        self._controls()
        self.entry.grab_focus()

    def _result(self, result):
        if self._stopped and not result.review:
            self._reset_document = True
            self.dialog.destroy()
            return
        if result.task_id is not None:
            self._clear_version()
        if result.desktop_picker_query is not None and not self._stopped:
            self._review = None
            self._clarification = None
            self._clarification_message = None
            _set_cancel_clarification_visible(self, False)
            self._poll_job = False
            self._show(result.message)
            self._controls()
            if self._open_apps_picker(result.desktop_picker_query, getattr(self, "_last_plan_modality", "pointer")):
                return
        self._review = result.review
        if result.review is None and result.clarification is not None:
            self._clarification = result.clarification
            self._clarification_message = result.message
        else:
            self._clarification = None
            self._clarification_message = None
        self.task_id, self.task_state = result.task_id, result.state
        self._poll_job = result.pending_id is not None
        self._show(result.message + ("\nChoose Results to preview or save this file." if result.state == "done" else ""))
        _set_cancel_clarification_visible(self, self._clarification is not None)
        self._controls()
        if self._stopped:
            self._close.grab_focus()
        elif not self._poll_job:
            # Never move focus to Approve. Another Enter in the text field cannot approve.
            self.entry.grab_focus()

    def _watch_stop(self):
        if self._intent.closed.is_set() or self._stopped:
            return False
        if self._intent.hardware_stop_pending():
            self._clarification = None
            self._clarification_message = None
            self._reset_document = True
            self.dialog.destroy()
            return False
        return True

    def _refresh(self):
        if self._intent.closed.is_set() or not self._ready:
            return False
        if not self._current():
            self.dialog.destroy()
            return False
        if self._clearing:
            # The core may answer nothing else on a busy drive. The clear itself checks the profile and STOP when it ends.
            self._show(f"{CLEARING}\n\nWorking for {time.monotonic() - self._clearing:.0f} seconds.")
            return True
        if self._poll_job and not self._busy:
            self._work(self._intent.refresh_job, self._result)
        if not self._checking:
            # A slow action must not leave profile data visible after a switch.
            # The identity check never disables controls or swallows the user's next key press.
            self._checking = True
            files, selection = getattr(self._library, "files", None), self._selection or self._version

            def checked(valid):
                self._checking = False
                if not self._intent.closed.is_set() and not valid:
                    self._reset_document = True
                    self.dialog.destroy()
                return False

            def verify():
                try:
                    if files is not None:
                        files.check()
                    elif selection is not None:
                        selection.check(self._intent)
                    elif self._stopped:
                        # The recovery screen itself must stay available during STOP.
                        self._intent.check()
                    else:
                        # Ordinary drafts need the same STOP fencing as selections.
                        # A profile check alone misses STOP and STOP-then-clear.
                        self._intent.status(live_epoch=True)
                    if self._intent.shortcuts.generation is not None:
                        self._intent.check_shortcuts()
                except Exception:
                    self._idle(checked, False)
                else:
                    self._idle(checked, True)

            threading.Thread(target=verify, daemon=True, name="genie-profile").start()
        return True

    def _work(self, action, done):
        # Never stall GTK or the kiosk recovery path waiting for the Coordinator.
        self._busy = True
        self._controls()

        def finish(value, error):
            self._clearing = 0
            if self._intent.closed.is_set():
                return False
            if not self._current():
                self.dialog.destroy()
                return False
            self._busy = False
            if isinstance(error, SessionChanged) and self._intent._profile is not None:
                self._reset_document = True
                self.dialog.destroy()
            elif error:
                self._ready = False
                self._intent.shortcuts.clear()
                self._review = None
                self._clarification = None
                self._clarification_message = None
                _set_cancel_clarification_visible(self, False)
                self._selection = None
                self._clear_version()
                self._leave_library()
                self.entry.set_text("")
                self._controls()
                self._show(str(error))
            else:
                done(value)
            return False

        def run():
            try:
                value = action()
            except IntentError as exc:
                self._idle(finish, None, exc)
            except Exception:
                self._idle(finish, None, STOP_WORDS + " Close this window and open it again in a moment."
                           if self._intent.hardware_stop_pending() else "The local connection failed. Check your tasks before retrying.")
            else:
                self._idle(finish, value, None)

        threading.Thread(target=run, daemon=True, name="genie-intent").start()
