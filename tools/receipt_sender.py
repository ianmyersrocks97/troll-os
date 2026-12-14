"""Bounded receipt marker transport for the trusted Windows collector owner."""
import ctypes as ct
import json
import math
import re
import socket
import struct
import subprocess
import sys
import time

if __package__:
    from . import telemetry
else:
    import telemetry

_LOCAL = "127.0.0.1"
_IPV4 = struct.unpack("<I", socket.inet_aton(_LOCAL))[0]


def _tcp_rows():
    # TCP_TABLE_OWNER_PID_ALL returns a count followed by MIB_TCPROW_OWNER_PID rows.
    table = ct.windll.iphlpapi.GetExtendedTcpTable
    size = ct.c_ulong()
    args = (False, socket.AF_INET, 5, 0)
    if table(None, ct.byref(size), *args) != 122 or not 4 <= size.value <= 16 << 20:
        raise OSError
    # Allow for a few new rows between the size probe and the single read.
    size.value = min(size.value + 1024, 16 << 20)
    buf = ct.create_string_buffer(size.value)
    if table(buf, ct.byref(size), *args):
        raise OSError
    count, = struct.unpack_from("<I", buf)
    if not 4 + count * 24 <= size.value <= len(buf):
        raise OSError
    return struct.iter_unpack("<6I", buf[4:4 + count * 24])


def _owned(port, pid, deadline, client=None):
    # Require a unique listener and, after connect, its exact ESTABLISHED tuple.
    listeners, peers = [], []
    for state, ip, local, remote, other, owner in _tcp_rows():
        if time.monotonic() >= deadline:
            return False
        if socket.ntohs(local & 65535) != port:
            continue
        if state == 2:
            listeners.append((ip, owner))
        elif state == 5 and ip == remote == _IPV4 and socket.ntohs(other & 65535) == client:
            peers.append(owner)
    return listeners == [(_IPV4, pid)] and (client is None or peers == [pid])


def _marker(signal, payload):
    # Rebuild the exact host marker. Never forward arbitrary caller data.
    groups, scopes, rows = telemetry._SIGNALS[signal]
    row = payload[groups][0][scopes][0][rows][0]
    nonce, span = row["traceId"], row["spanId"]
    stamp = row["timeUnixNano" if signal == "logs" else "startTimeUnixNano"]
    if not (re.fullmatch("[0-9a-f]{32}", nonce) and int(nonce, 16)
            and re.fullmatch("[0-9a-f]{16}", span) and int(span, 16)
            and re.fullmatch("[1-9][0-9]{18}", stamp)):
        raise ValueError("invalid marker")
    fields = dict(traceId=nonce, spanId=span)
    if signal == "logs":
        fields.update(timeUnixNano=stamp)
    else:
        fields.update(name="hive.operation", startTimeUnixNano=stamp, endTimeUnixNano=stamp)
    fixed = telemetry._marker_payload(signal, {"service.name": "hive.receipt", "hive.run_id": nonce},
                                      {"event.name": "hive.receipt." + signal, "request.id": nonce}, fields)
    if fixed != payload:
        raise ValueError("invalid marker")
    return json.dumps(fixed, separators=(",", ":")).encode("ascii")


def _accepted(reply):
    headers, separator, body = reply.partition(b"\r\n\r\n")
    status, *lines = headers.split(b"\r\n")
    if not separator or status not in (b"HTTP/1.1 200 OK", b"HTTP/1.0 200 OK") or len(body) > 4096:
        return False
    fields = {}
    for line in lines:
        key, colon, value = line.lower().partition(b":")
        if (not colon or not re.fullmatch(b"[a-z0-9-]+", key) or key in fields
                or not re.fullmatch(rb"[\t -~]*", value)):
            return False
        fields[key] = value.strip()
    if (fields.keys() & {b"transfer-encoding", b"content-encoding", b"trailer"}
            or fields.get(b"connection", b"close") != b"close"
            or fields.get(b"content-type") != b"application/json"
            or fields.get(b"content-length") != str(len(body)).encode()):
        return False
    # Preserve duplicate keys and distinguish JSON objects from arrays.
    return json.loads(body.decode("utf-8"), object_pairs_hook=tuple) in ((), (("partialSuccess", ()),))


def receipt_sender(process, port):
    """Bind to a launcher-verified, live Popen. The launcher retains ownership."""
    if (sys.platform != "win32" or type(process) is not subprocess.Popen
            or type(port) is not int or not 49152 <= port <= 65535):
        raise ValueError("expected a Windows child and ephemeral port")
    pid, handle = process.pid, process._handle
    if type(pid) is not int or pid <= 0 or type(handle) is not subprocess.Handle:
        raise ValueError("invalid collector handle")

    def alive():
        return (process._handle is handle and not handle.closed and process.pid == pid and process.poll() is None
                and ct.windll.kernel32.GetProcessId(ct.c_void_p(handle)) == pid
                and ct.windll.kernel32.WaitForSingleObject(ct.c_void_p(handle), 0) == 258)

    if not alive():
        raise ValueError("collector unavailable")

    def send(signal, payload, deadline):
        def set_timeout(sock):
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            sock.settimeout(left)

        try:
            if (type(signal) is not str or signal not in ("traces", "logs")
                    or type(deadline) not in (float, int) or not math.isfinite(deadline)
                    or time.monotonic() >= deadline):
                return False
            deadline = min(deadline, time.monotonic() + 5)
            body = _marker(signal, payload)
            if len(body) > 1024:
                return False
            request = (f"POST /v1/{signal} HTTP/1.1\r\nHost: {_LOCAL}:{port}\r\n"
                       f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                       "Connection: close\r\n\r\n").encode("ascii") + body
            if not alive() or not _owned(port, pid, deadline):
                return False
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                set_timeout(sock)
                sock.connect((_LOCAL, port))
                ip, client = sock.getsockname()
                if (ip != _LOCAL or sock.getpeername() != (_LOCAL, port)
                        or not _owned(port, pid, deadline, client) or not alive()):
                    return False
                set_timeout(sock)
                sock.sendall(request)
                reply = bytearray()
                while len(reply) <= 8192:
                    set_timeout(sock)
                    chunk = sock.recv(8193 - len(reply))
                    if not chunk:
                        break
                    reply.extend(chunk)
                else:
                    return False
            return _accepted(bytes(reply)) and alive() and time.monotonic() < deadline
        except Exception:
            # No payload, response or error text crosses the callback boundary.
            return False

    return send
