"""Compare-and-retire the standalone hardware Stop marker, without a caller-selected path.

The native session reads its own marker witness. The API never publishes that witness.
The writer and retirement operation serialize only the local rename/unlink, never a
Coordinator round trip, safety gate, job, SQLite wait or model call.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import stat
import sys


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
def _guard(path):
    if path is None:
        yield
        return
    fd = os.open(path.with_name("STOP.guard"), os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if os.name == "posix":
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:  # Disposable Windows test roots only. marker_for() never enables a Windows production path.
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        yield
    finally:
        os.close(fd)


def tell_system():
    """Troll OS ends what runs outside this process too. One word to one local socket; never a wait, never a failed Stop."""
    path = os.environ.get("HEXGENIE_STOP_SERVICE")
    if not path:
        return
    import socket
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as line:
            line.settimeout(0.5)
            line.connect(path)
            line.sendall(b"stop\n")
    except OSError as exc:
        import logging
        logging.getLogger(__name__).error("the STOP service did not answer: %s", type(exc).__name__)


def retire(path, expected):
    """Called only at the end of the private SQLite transaction. Any error vetoes release."""
    with _guard(path):
        if stamp(path) != expected:
            raise StaleStop()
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
    finally:
        os.close(fd)


def release(path, review, membrane, safe_mode, check_epoch):
    """Retire one reviewed marker and latch. Never hold a motion/profile lock for I/O."""
    before = membrane.control_state()
    expected = review["hardware_stamp"]
    generation = review["control_generation"]
    if (generation != before["generation"] or stamp(path) != expected or
            not before["stop_latched"] and expected is None):
        raise StaleStop()
    retired = validated = False

    def validate(_latched, read_generation):
        nonlocal retired, validated
        if read_generation != generation:
            raise StaleStop()
        check_epoch()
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
        return cs, safety
    except BaseException:
        try:
            if retired:
                restore(path)
        finally:
            if validated:
                try:
                    membrane.latch_stop_isolated(actor="user")
                finally:
                    safe_mode.enter_safe_mode(reason="stop_release_interrupted", actor="user")
        raise
