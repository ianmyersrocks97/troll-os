"""Linux connector for a trusted launcher's dedicated, unprivileged child."""
import os
import re
import socket
import struct
import threading
import time
from contextlib import contextmanager
from subprocess import Popen

from exec_core import Rejected


def _remaining(deadline):
    now = time.monotonic()
    # ExecCore's maximum wall budget is 600 seconds. Reject NaN and infinity too.
    if type(deadline) not in (int, float) or not 0 <= deadline <= now + 600:
        raise Rejected("peer_deadline")
    if deadline <= now:
        raise Rejected("timeout")
    return deadline - now


def _check_child(child, pid):
    try:
        if child.pid != pid or child.poll() is not None:
            raise Rejected("peer_dead")
    except (AttributeError, OSError):
        raise Rejected("peer_capture") from None


def _live(fd):
    # Ask about this exact child without waiting for it or consuming its status.
    try:
        if os.waitid(os.P_PIDFD, fd, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
            return
    except (AttributeError, OSError):
        pass
    raise Rejected("peer_dead")


@contextmanager
def repair_peer(child, address):
    """Yield connector(deadline). Launcher owns the child, ExecCore owns each success."""
    pid = getattr(child, "pid", None) if type(child) is Popen else None
    if type(pid) is not int or pid <= 1:
        raise Rejected("peer_child")
    if type(address) is not bytes or not re.fullmatch(rb"\0hive-repair-[0-9a-f]{32}", address):
        raise Rejected("peer_address")

    lock = threading.Lock()
    closed = False
    try:
        uids, gids = os.getresuid(), os.getresgid()
        if min(uids + gids) <= 0 or len(set(uids)) != 1 or len(set(gids)) != 1:
            raise Rejected("peer_privilege")
        expected = struct.pack("=iII", pid, uids[0], gids[0])
        _check_child(child, pid)
        fd = os.pidfd_open(pid)
    except (AttributeError, OSError, OverflowError, struct.error):
        raise Rejected("peer_capture") from None

    def connect(deadline):
        if not lock.acquire(timeout=_remaining(deadline)):
            raise Rejected("timeout")
        try:
            if closed:
                raise Rejected("peer_closed")
            _remaining(deadline)
            _live(fd)
            stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                # Linux abstract sockets connect locally or fail immediately,
                # including EAGAIN on backlog saturation. Never retry.
                stream.setblocking(False)
                stream.connect(address)
                identity = stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, len(expected))
                if identity != expected or stream.getpeername() != address:
                    raise Rejected("peer_mismatch")
                _live(fd)
                _remaining(deadline)
                return stream
            except BaseException:
                stream.close()
                raise
        except (AttributeError, OSError):
            raise Rejected("peer_connect") from None
        finally:
            lock.release()

    try:
        _check_child(child, pid)
        _live(fd)
        yield connect
    finally:
        with lock:
            closed = True
            try:
                os.close(fd)
            except OSError:
                raise Rejected("peer_close") from None
