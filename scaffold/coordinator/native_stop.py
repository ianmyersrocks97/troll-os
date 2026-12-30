"""Compare-and-retire the standalone hardware Stop marker, without a caller-selected path.

The native session reads its own marker witness. The API never publishes that witness.
The writer and retirement operation serialize only the local rename/unlink, never a
Coordinator round trip, safety gate, job, SQLite wait or model call.
"""
from __future__ import annotations

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import stat
import sys
import threading
import time


class StaleStop(Exception):
    """A newer Stop or a changed profile superseded this particular review."""


def marker_for(state_root: Path) -> Path | None:
    if sys.platform == "linux" and state_root == Path("/var/lib/hexgenie/coordinator"):
        return state_root.parent / "STOP"
    return None


def stamp(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 256
            or (os.name == "posix" and (st.st_uid != os.geteuid() or st.st_mode & 0o022))):
        raise StaleStop()
    return f"{st.st_dev}:{st.st_ino}:{st.st_mtime_ns}:{st.st_size}"


@contextmanager
def _guard(path, patience=0.0):
    """patience: how long to wait for whoever makes or takes away a mark right now. It takes them one rename."""
    if path is None:
        yield
        return
    fd = os.open(path.with_name("STOP.guard"), os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        end = time.monotonic() + patience
        while True:
            try:
                if os.name == "posix":
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:  # Disposable Windows test roots only. marker_for() never enables a Windows production path.
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise
                time.sleep(0.001)
        yield
    finally:
        os.close(fd)


# In memory, so they are there and can be read when the drive hangs or takes no mark.
NOW_STOP = Path("/run/hexgenie/STOP")            # this process is at a STOP, or could not write it down
KEYS_STOP = Path("/run/troll-stop-keys/STOP")    # the STOP keys, until the STOP service has said that all is done
CLEARING = Path("/run/hexgenie/STOP.clearing")   # troll_safe.CORE_CLEARING: this process is in the middle of a clear. It is not a STOP
_begun, _begun_lock = 0, threading.Lock()


def in_memory() -> bool:
    """STOP is on, as far as the marks in memory say. It touches no drive. A mark that cannot be read counts."""
    for path in (NOW_STOP, KEYS_STOP):
        try:
            path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            pass
        return True
    return False


def clearing() -> bool:
    """A clear is under way, or was cut off. Until it is done STOP counts for all work here."""
    return bool(os.environ.get("HEXGENIE_STOP_SERVICE")) and os.path.lexists(CLEARING)


def begin(mark: Path | None) -> None:
    """The first thing of every STOP, before any lock and any drive. troll-stop-fallback.py sees this mark, ends what runs outside
    this process at once, and ends this process too if finish() has not taken the mark away a few seconds later."""
    global _begun
    if mark is None or not os.environ.get("HEXGENIE_STOP_SERVICE"):
        return
    with _begun_lock:
        _begun += 1
        try:
            restore(NOW_STOP)
        except OSError as exc:
            logging.getLogger(__name__).error("STOP has no mark in memory: %s", type(exc).__name__)


def finish(mark: Path | None, confirmed: bool, ended: bool) -> None:
    """ended: the work in this process stopped. If it did not, or STOP is not on the drive, the mark in memory stays."""
    global _begun
    if mark is None or not os.environ.get("HEXGENIE_STOP_SERVICE") or not ended:
        return
    try:
        if not confirmed:
            restore(mark)
        with _begun_lock:
            _begun -= 1
            if _begun <= 0:                      # another STOP is still at it, or failed
                _begun = 0
                NOW_STOP.unlink(missing_ok=True)
    except OSError:
        pass


def _ask(path: str, word: bytes, patience: float) -> dict:
    """One word to the STOP service, and its answer. OSError or ValueError: there was none."""
    import json
    import socket
    end, raw = time.monotonic() + patience, b""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as line:
        line.settimeout(patience)
        line.connect(path)
        line.sendall(word + b"\n")
        while not raw.endswith(b"\n") and len(raw) < 4096:
            line.settimeout(max(0.01, end - time.monotonic()))
            more = line.recv(256)
            if not more:
                break
            raw += more
    return json.loads(raw)


def has_yes(review: dict) -> None:
    """On Troll OS a STOP of this program ends only with the owner's password, also when STOP is off for everything else. The STOP
    service holds that yes (troll-stop.py). It is for this very review and works once. OSError: there is none. It is asked while the
    database is locked for the release, so not for long. That service never waits for this program. The sealed image has no such
    service, and there the review in its own window is enough."""
    path = os.environ.get("HEXGENIE_STOP_SERVICE")
    if not path:
        return
    import hashlib
    import json
    name = hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest()[:32]       # as in kiosk_intent.py
    try:
        yes = _ask(path, b"use " + name.encode(), 2).get("ok") is True
    except (ValueError, AttributeError):
        yes = False
    if not yes:
        raise OSError("the owner has not said yes to this")


def tell_system(mark: Path | None, patience: float = 2.0) -> str | None:
    """Troll OS ends what runs outside this process too, and keeps that over a power cut (troll-stop.py). None: it has just
    said that this STOP is on the drive and that what was running has ended. A mark that is there already says neither.
    Otherwise the reason, and this process has left its own mark, which that service, its fallback and everything they guard
    look for. A silent STOP service is never waited for longer than patience."""
    path = os.environ.get("HEXGENIE_STOP_SERVICE")
    if not path:
        return None
    try:
        said = _ask(path, b"stop", patience)
        if said.get("durable") is True and said.get("ended") is True:
            return None
        why = "a mark could not be written" if said.get("durable") is not True else "what it ends is still running"
    except TimeoutError:
        why = "no answer"
    except (OSError, ValueError, AttributeError) as exc:
        why = type(exc).__name__
    if mark is not None:
        try:
            restore(mark)
        except OSError as exc:
            why += f", own mark: {type(exc).__name__}"
            try:
                restore(NOW_STOP)
            except OSError as exc:
                why += f", mark in memory: {type(exc).__name__}"
    logging.getLogger(__name__).error("the STOP service did not confirm: %s", why)
    return "stop_service: " + why


def settle(mark: Path | None, pending: bool) -> None:
    """At the start, before any work: a STOP that was cut off becomes a whole one. If it cannot be written down anywhere, the
    program does not start. With the mark there it is no news to anybody: every word about it would count as one more STOP."""
    if not pending:
        if mark is not None and clearing():
            CLEARING.unlink(missing_ok=True)     # the core's own STOP (STOP.left) is still there and says all of it
        return
    if mark is None or not os.path.lexists(mark):
        tell_system(mark)
    if mark is not None:
        try:
            restore(mark)        # also when no STOP service made one: clearing STOP reviews exactly this mark
            if clearing():
                CLEARING.unlink(missing_ok=True)
        except OSError as exc:
            raise RuntimeError("an unfinished STOP could not be written down") from exc


def retire(path, expected):
    """Called only at the end of the private SQLite transaction. Any error vetoes release."""
    with _guard(path):
        if stamp(path) != expected:
            raise StaleStop()
        if path is not None:
            # First, and in memory: the mark is gone from here on, but the clear is only done when release() is. The note about it on the
            # drive comes seconds later when that is busy, and the STOP service took the clear for done meanwhile. The late note was then a new STOP.
            if os.environ.get("HEXGENIE_STOP_SERVICE"):
                CLEARING.touch()
            NOW_STOP.unlink(missing_ok=True)        # the same STOP. A new one makes a new mark
        if expected is not None:
            path.unlink()
            return True
    return False


def restore(path):
    """Fail closed on a later rollback. Never replace a newer marker."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    try:
        os.write(fd, b"Stop release interrupted\n")
        os.fsync(fd)
    finally:
        os.close(fd)
    sync(path.parent)


def sync(folder):
    """The names in it are on the drive."""
    if os.name == "posix":
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def release(path, review, membrane, safe_mode, check_epoch, last=lambda: None):
    """Retire one reviewed marker and latch. Never hold a motion/profile lock for I/O. last: what else has to be gone. If it fails, STOP is
    latched again."""
    before = membrane.control_state()
    expected = review["hardware_stamp"]
    generation = review["control_generation"]
    if (generation != before["generation"] or stamp(path) != expected or
            not before["stop_latched"] and expected is None):
        raise StaleStop()
    retired = validated = ours = False

    def validate(_latched, read_generation):
        nonlocal retired, validated, ours
        if read_generation != generation:
            raise StaleStop()
        check_epoch()
        has_yes(review)
        ours = True
        retired = retire(path, expected)
        check_epoch()
        validated = True

    try:
        # BEGIN IMMEDIATE serializes all Stop writers, including the isolated watchdog.
        cs = membrane.clear_stop(actor="user", validate_release=validate)
        check_epoch()
        if cs["stop_latched"] or stamp(path) is not None:
            raise StaleStop()
        safety = safe_mode.exit_safe_mode(actor="user")
        check_epoch()
        if membrane.control_state()["stop_latched"] or stamp(path) is not None:
            raise StaleStop()
        last()
        if clearing():
            CLEARING.unlink(missing_ok=True)
        return cs, safety
    except BaseException:
        try:
            if retired:
                restore(path)
            if ours and clearing():
                CLEARING.unlink(missing_ok=True)     # not when the mark could not come back: then the yes runs out and STOP stays on
        finally:
            if validated:
                try:
                    membrane.latch_stop_isolated(actor="user")
                finally:
                    safe_mode.enter_safe_mode(reason="stop_release_interrupted", actor="user")
        raise
