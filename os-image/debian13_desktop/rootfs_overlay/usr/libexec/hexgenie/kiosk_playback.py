"""One explicitly requested native WAV preview. No file names or credentials reach PipeWire."""
from __future__ import annotations

import io
import os
import subprocess
import threading
import time
import wave

from kiosk_contract import HARDWARE_STOP
from kiosk_intent import IntentError


_LIMIT = 30
_NOT_WAV = "Preview accepts 16-bit mono or stereo PCM WAV. You can still save other formats."
_STOPPED = "Playback stopped."
_FAILED = "PipeWire could not play this preview."


def _stream(data):
    if type(data) is not bytes or not 44 < len(data) <= 32 << 20:
        raise IntentError(_NOT_WAV)
    try:
        with wave.open(io.BytesIO(data), "rb") as src:
            channels, rate, frames = src.getnchannels(), src.getframerate(), src.getnframes()
            if (src.getsampwidth() != 2 or src.getcomptype() != "NONE" or channels not in (1, 2)
                    or not 8000 <= rate <= 192000 or not 0 < frames * channels * 2 <= len(data) - 44):
                raise IntentError(_NOT_WAV)
            count = min(frames, _LIMIT * rate)
            samples = src.readframes(count)
            if len(samples) != count * channels * 2:
                raise IntentError(_NOT_WAV)
    except (EOFError, ValueError, OSError, wave.Error):
        raise IntentError(_NOT_WAV) from None
    return samples, channels, rate, count < frames


class Playback:
    def __init__(self, files):
        self.files = files
        self.cancel = threading.Event()

    def stop(self):
        self.cancel.set()

    def stopped(self):
        return self.cancel.is_set() or self.files.intent.closed.is_set() or os.path.lexists(HARDWARE_STOP)

    def play(self, item, picking, modality):
        if modality not in ("keyboard", "pointer") or self.stopped():
            return _STOPPED
        if picking:
            if not item.name.lower().endswith(".wav"):
                raise IntentError(_NOT_WAV)
            data = self.files.select((item,), modality).copies[0][1]
        else:
            if item.mime != "audio/wav":
                raise IntentError(_NOT_WAV)
            data = self.files.fetch(item)
        return self.sound(data)

    def sound(self, data):
        pcm, channels, rate, clipped = _stream(data)
        self.files.check()
        if self.stopped():
            return _STOPPED

        # pw-play's "-" accepts raw PCM only. Never ask a player to interpret a
        # file, container, path, URL, metadata, playlist or arbitrary codec.
        command = ("/usr/bin/pw-play", f"--channels={channels}", f"--rate={rate}",
                   "--format=s16", "--latency=40ms", "-")
        try:
            child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, close_fds=True, shell=False,
                                     env={"LANG": "C.UTF-8", "XDG_RUNTIME_DIR": "/run/hexgenie/xdg"})
        except OSError:
            raise IntentError(_FAILED) from None
        done = threading.Event()
        deadline = time.monotonic() + _LIMIT + 4
        heartbeat = time.monotonic()

        def watch():
            # A slow or lost Coordinator must not leave private speech playing.
            while not done.wait(0.04):
                now = time.monotonic()
                if self.stopped() or now >= deadline or now - heartbeat > 1.5:
                    self.stop()
                    if child.poll() is None:
                        child.terminate()
                    if not done.wait(0.4) and child.poll() is None:
                        child.kill()
                    return

        try:
            threading.Thread(target=watch, daemon=True, name="genie-speaker-limit").start()
            while not self.stopped():
                try:
                    child.communicate(input=pcm, timeout=0.35)
                    break
                except subprocess.TimeoutExpired:
                    pcm = None  # communicate resumes the bounded write without sending any bytes twice
                    self.files.check()
                    heartbeat = time.monotonic()
            if self.stopped():
                return _STOPPED
            self.files.check()
            if child.returncode:
                raise IntentError(_FAILED)
            return "Played the first 30 seconds." if clipped else "Playback complete."
        except OSError:
            raise IntentError(_FAILED) from None
        finally:
            done.set()
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdin.close()
