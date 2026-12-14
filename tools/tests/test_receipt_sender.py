"""Exercise the real callback against disposable Windows child sockets only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
import receipt_sender as sender

t = sender.telemetry
LOCAL = "127.0.0.1"


def response(body=b"{}", headers=b"", status=b"200 OK"):
    return (b"HTTP/1.1 " + status + b"\r\nContent-Type: application/json\r\n" + headers
            + b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)


BAD = {
    "empty": b"",
    "invalid": response(b"{"),
    "partial": response(b'{"partialSuccess":{"rejectedSpans":"1"}}'),
    "warning": response(b'{"partialSuccess":{"errorMessage":"canary"}}'),
    "duplicate": response(b'{"partialSuccess":{"rejectedLogRecords":"1"},"partialSuccess":{}}'),
    "array": response(b"[]"),
    "extra": response(b'{"unexpected":true}'),
    "redirect": response(headers=b"Location: /v1/logs\r\n", status=b"307 Redirect"),
    "error": response(b"canary", status=b"503 Unavailable"),
    "length": response(headers=b"Content-length: 2\r\n"),
    "encoding": response(headers=b"Transfer-Encoding: chunked\r\n"),
    "oversize": response(b"{}" + b" " * 4095),
    "header": response(headers=b"X: " + b"x" * 8192 + b"\r\n"),
    "trailing": response() + b" ",
    "truncate": response(b"{} ")[:-1],
}
REPLIES = dict(BAD, ok=response(), ack=response(b'{"partialSuccess":{}}'))


def child(modes):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        server.bind((LOCAL, 0))
        port = server.getsockname()[1]
        assert 49152 <= port <= 65535
        server.listen()
        print(port, flush=True)
        seen = []
        for mode in modes:
            server.settimeout(3)
            conn, _ = server.accept()
            with conn, conn.makefile("rb") as stream:
                conn.settimeout(2)
                first = stream.readline(128)
                if not first:
                    seen.append(None)
                    continue
                method, path, version = first.split()
                assert method == b"POST" and version == b"HTTP/1.1"
                assert stream.readline(128) == f"Host: {LOCAL}:{port}\r\n".encode()
                assert stream.readline(128) == b"Content-Type: application/json\r\n"
                length = int(stream.readline(128).removeprefix(b"Content-Length: "))
                assert 0 < length <= 1024
                assert stream.readline(128) == b"Connection: close\r\n"
                assert stream.readline(128) == b"\r\n"
                body = stream.read(length)
                assert len(body) == length
                seen.append([path.decode(), hashlib.sha256(body).hexdigest()])
                try:
                    if mode == "slow":
                        for byte in response():
                            conn.sendall(bytes([byte]))
                            time.sleep(.04)
                    else:
                        conn.sendall(REPLIES[mode])
                except ConnectionError:
                    pass
        # Stay alive for the handle check. Any additional connect is a retry.
        server.settimeout(.25)
        try:
            extra, _ = server.accept()
        except TimeoutError:
            print(json.dumps(seen), flush=True)
        else:
            extra.close()
            raise AssertionError("unexpected connection")


@contextmanager
def peer(*modes):
    seen = []
    with ThreadPoolExecutor(1) as startup, subprocess.Popen(
            [sys.executable, "-IB", str(HERE), "--peer", *modes], env=t.os_environment(),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            port = int(startup.submit(proc.stdout.readline).result(5))
            yield proc, port, seen
            output, _ = proc.communicate(timeout=4)
            if proc.returncode:
                raise AssertionError("peer failed")
            seen.extend(json.loads(output))
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)


def marker():
    return t._marker_payload("logs", {"service.name": "hive.receipt", "hive.run_id": "a"*32},
                             {"event.name": "hive.receipt.logs", "request.id": "a"*32},
                             dict(traceId="a"*32, spanId="b"*16, timeUnixNano="1797000000000000000"))


class Pipeline(unittest.TestCase):
    def test_scoped_receipts(self):
        sys.path.insert(0, str(HERE.parent))
        import test_receipt_flush as flush

        for second, visible in (("ack", True), ("warning", True), ("ok", False)):
            with self.subTest(second=second, visible=visible), peer("ok", second) as (proc, port, seen):
                send = sender.receipt_sender(proc, port)
                rows, expected, deadlines = [], [], []

                def track(signal, payload, deadline):
                    rows.append(payload)
                    deadlines.append(deadline)
                    body = json.dumps(payload, separators=(",", ":")).encode()
                    expected.append(["/v1/" + signal, hashlib.sha256(body).hexdigest()])
                    return send(signal, payload, deadline)

                def snapshot():
                    return flush.days(*flush.EARLY, flush.LATE, *(rows if visible else rows[:1]))

                now = time.monotonic()
                clock = SimpleNamespace(monotonic=lambda: now, time_ns=time.time_ns)

                def advance(delay):
                    nonlocal now
                    now += delay

                clock.sleep = advance
                with patch.object(t, "time", clock), patch.object(flush.runner, "_ledger_snapshot", snapshot), \
                        t.collector_scope(port, receipt_sender=track):
                    counts, reason = flush.attempt()
                if second == "ack":
                    self.assertEqual((counts, reason), (dict(input_tokens=40, output_tokens=16), None))
                else:
                    self.assertEqual(counts, dict(input_tokens=None, output_tokens=None))
                    self.assertTrue(reason)
                    self.assertNotIn("canary", reason)
            self.assertEqual(seen, expected)
            self.assertEqual([entry[0] for entry in seen], ["/v1/traces", "/v1/logs"])
            self.assertEqual(deadlines[0], deadlines[1])


class Contract(unittest.TestCase):
    def test_reject_bad_responses(self):
        with peer(*BAD) as (proc, port, seen):
            send = sender.receipt_sender(proc, port)
            for name in BAD:
                with self.subTest(name=name):
                    self.assertIs(send("logs", marker(), time.monotonic() + 2), False)
        self.assertEqual(len(seen), len(BAD))
        self.assertTrue(all(seen))

    def test_slow_bytes_do_not_extend_deadline(self):
        with peer("slow") as (proc, port, seen):
            send = sender.receipt_sender(proc, port)
            start = time.monotonic()
            self.assertIs(send("logs", marker(), start + .3), False)
            self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(seen[0][0], "/v1/logs")


class Security(unittest.TestCase):
    def test_invalid_inputs_and_lost_handle(self):
        with peer() as (proc, port, seen):
            for bad in (49151, 65536, str(port), True):
                with self.assertRaises(ValueError):
                    sender.receipt_sender(proc, bad)
            with self.assertRaises(ValueError):
                sender.receipt_sender(SimpleNamespace(pid=proc.pid), port)
            send = sender.receipt_sender(proc, port)
            end = time.monotonic() + 2
            for value in (0, float("nan"), float("inf"), True):
                self.assertIs(send("logs", marker(), value), False)
            for signal in ("logs\r\nX: canary", "metrics", "traces"):
                self.assertIs(send(signal, marker(), end), False)
            self.assertIs(send("logs", dict(marker(), prompt="canary"), end), False)
            with patch.object(proc, "pid", proc.pid + 1):
                with self.assertRaises(ValueError):
                    sender.receipt_sender(proc, port)
                self.assertIs(send("logs", marker(), end), False)
            with patch.object(sender, "_tcp_rows", side_effect=OSError("canary")):
                self.assertIs(send("logs", marker(), end), False)
        self.assertEqual(seen, [])
        self.assertIs(send("logs", marker(), time.monotonic() + 2), False)
        with self.assertRaises(ValueError):
            sender.receipt_sender(proc, port)

    def test_wrong_accepted_owner_or_tuple_receives_no_bytes(self):
        real = sender._tcp_rows
        with peer("ok", "ok", "ok") as (proc, port, seen):
            send = sender.receipt_sender(proc, port)
            for mode in ("wrong", "duplicate", "missing"):
                def altered():
                    for row in real():
                        if row[0] == 5 and socket.ntohs(row[2] & 65535) == port:
                            if mode == "wrong":
                                yield (*row[:-1], proc.pid + 1)
                            elif mode == "duplicate":
                                yield row
                                yield row
                            else:
                                yield (*row[:4], 0, row[5])
                        else:
                            yield row

                with patch.object(sender, "_tcp_rows", altered):
                    self.assertIs(send("logs", marker(), time.monotonic() + 2), False)
        self.assertEqual(seen, [None, None, None])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--peer"]:
        child(sys.argv[2:])
    else:
        cases = {"test": "Pipeline", "contract": "Contract", "security": "Security"}
        if len(sys.argv) == 2 and sys.argv[1] in cases:
            sys.argv[1] = cases[sys.argv[1]]
        unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
