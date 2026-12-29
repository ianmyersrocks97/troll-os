"""Trollie reads the answer on screen aloud, once, when asked. The included voice speaks it on this PC.

The same button stops it. So do STOP, the lock screen, closing the window and starting anything else, such as Dictate.
"""
import base64
import re
import threading
from types import SimpleNamespace

import kiosk_playback
from kiosk_intent import IntentError

SPEAK, HEAR, QUIET = "/api/voice/speak", "_Hear it", "_Stop voice"
WHY = {"quiet_mode": "Quiet mode is on, so I stay silent.", "stop_latched": "STOP is on, so I stay silent.",
       "mic_off_or_quiet": "The voice is turned off, so I stay silent.", "voice_unavailable": "The included voice is not working on this PC."}


def pieces(text, most=280):
    """Short enough to start soon and to fit one 30-second player. Every line ends as a sentence, so the voice pauses there."""
    lines = [re.sub(r"[<>\[\]{}|_*#·•]+", " ", line).strip() for line in text.splitlines()]
    words = " ".join(line if line[-1] in ".!?:;," else line + "." for line in lines if re.search(r"\w", line)).split()
    out = [""]
    for word in words:
        word = word[:most]
        full = len(out[-1]) + len(word) + 1 > most
        out[-1:] = [out[-1], word] if full or (out[-1][-1:] in tuple(".!?") and len(out[-1]) > most // 2) else [(out[-1] + " " + word).strip()]
    return [p for p in out if p]


def say(intent, text, stopped):
    """None when it was all said or stopped, else why not. The words go to the core and come back as sound, in memory only."""
    player = kiosk_playback.Playback(SimpleNamespace(intent=SimpleNamespace(closed=SimpleNamespace(is_set=stopped)), check=intent.check))
    for piece in pieces(text):
        if player.stopped():
            return None
        got = intent._exchange(SPEAK, {"text": piece, "max_sentences": 10})
        if got.get("cancelled"):
            return None
        if got.get("spoken_audio") is not True:
            return WHY.get(got.get("skipped"), "I could not read that aloud.")
        try:
            sound = base64.b64decode(got["audio_b64"], validate=True)
        except (KeyError, TypeError, ValueError):
            return "I could not read that aloud."
        player.sound(sound)
    return None


def with_voice(base, blocked):
    """blocked(): why the microphone and the voice may not be used now (STOP, the lock screen), or None."""

    class VoiceDialog(base):
        def __init__(self, Gtk, GLib, parent, *rest):
            self._quiet = None  # set while a voice is speaking: set() ends it
            super().__init__(Gtk, GLib, parent, *rest)
            self._hear = Gtk.Button(label=HEAR, use_underline=True, visible=True)
            self._hear.set_tooltip_text("Trollie reads what is on this page aloud. Press again to stop.")
            self._hear.connect("clicked", lambda *_: self._hear_it())
            self._profiles.get_parent().pack_end(self._hear, False, False, 0)

        def _on_screen(self):
            if self._stack.get_visible_child_name() == "desk":
                return self._desk_text.get_text()
            words = self.readback.get_buffer()
            return words.get_text(words.get_start_iter(), words.get_end_iter(), False)

        def _hush(self):
            if self._quiet is not None:
                self._quiet.set()
                self._quiet = None
                self._hear.set_label(HEAR)

        def _hear_it(self):
            if self._quiet is not None:
                return self._hush()
            if self._busy or self._recording is not None:  # never talk into the person's own recording
                return None
            quiet = self._quiet = threading.Event()
            self._hear.set_label(QUIET)
            text = self._on_screen()

            def done(why):
                if self._quiet is quiet and not self._intent.closed.is_set():
                    self._hush()
                    if why:
                        self._hear.set_tooltip_text(why)
                        self._stack.set_visible_child_name("ask")
                        self._show(why)
                return False

            def run():
                try:
                    why = say(self._intent, text, lambda: quiet.is_set() or self._intent.closed.is_set() or bool(blocked()))
                except IntentError as exc:
                    why = str(exc)
                except Exception:
                    why = "I could not read that aloud."
                self._idle(done, why)

            threading.Thread(target=run, daemon=True, name="troll-voice").start()

        def _work(self, action, done):
            self._hush()
            super()._work(action, done)

        def _dictated(self, result):
            if result[0] and blocked():
                result = (None, "The screen was locked or STOP was pressed, so I threw that recording away.")
            super()._dictated(result)

    return VoiceDialog
