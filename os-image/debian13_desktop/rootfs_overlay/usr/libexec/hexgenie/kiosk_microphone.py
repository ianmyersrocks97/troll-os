"""A single explicit native recording. No DOM handler, auto-listen, audio file or shell."""
from __future__ import annotations

import os
import selectors
import subprocess
import threading
import time

from kiosk_contract import HARDWARE_STOP


# PipeWire's pw-record sends raw PCM to stdout when the destination is "-".
RECORD = ("/usr/bin/pw-record", "--channels=1", "--rate=16000", "--format=s16", "-")
MAX_SECONDS = 15
MAX_BYTES = 2 * 16000 * MAX_SECONDS


class CaptureError(Exception):
    pass


def record(finished, closed, allowed, *, seconds=MAX_SECONDS) -> bytes:
    """Read in memory until Finish, close, STOP, permission loss or a hard time/size limit."""
    if type(seconds) is not int or not 1 <= seconds <= MAX_SECONDS:
        raise CaptureError("Invalid recording length.")
    limit = 2 * 16000 * seconds

    def cancelled():
        return closed.is_set() or os.path.lexists(HARDWARE_STOP)

    if finished.is_set() or cancelled() or not allowed() or finished.is_set() or cancelled():
        raise CaptureError("Speech input is disabled. Type your request instead.")
    try:
        child = subprocess.Popen(RECORD, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, bufsize=0, close_fds=True, shell=False)
    except OSError:
        raise CaptureError("PipeWire could not open the microphone.") from None
    captured = bytearray()
    deadline = time.monotonic() + seconds
    done = threading.Event()

    def watch():
        # A slow health read must never hold the microphone open after Finish or close.
        while not done.wait(0.05):
            if finished.is_set() or cancelled() or time.monotonic() >= deadline:
                if child.poll() is None:
                    child.terminate()
                    if not done.wait(1) and child.poll() is None:
                        child.kill()
                return

    try:
        threading.Thread(target=watch, daemon=True, name="genie-mic-limit").start()
        next_check = time.monotonic() + 1
        with selectors.DefaultSelector() as sel:
            sel.register(child.stdout, selectors.EVENT_READ)
            while not finished.is_set() and time.monotonic() < deadline and len(captured) < limit:
                if cancelled():
                    raise CaptureError("Recording cancelled.")
                if time.monotonic() >= next_check:
                    if not allowed():
                        raise CaptureError("Speech input was disabled. Recording discarded.")
                    next_check = time.monotonic() + 1
                if sel.select(0.1):
                    block = child.stdout.read(min(8192, limit - len(captured)))
                    if not block:
                        if finished.is_set() or time.monotonic() >= deadline:
                            break
                        raise CaptureError("The microphone disconnected. Type your request instead.")
                    captured.extend(block)
    finally:
        done.set()
        if child.poll() is None:
            child.terminate()
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        child.stdout.close()
    if cancelled() or len(captured) < 3200 or not allowed() or cancelled():
        raise CaptureError("No recording was kept. Try speaking again.")
    return bytes(captured[:len(captured) // 2 * 2])
