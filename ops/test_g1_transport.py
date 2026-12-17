"""Loopback-only transport tests. No model, credential, gateway or grant."""
from contextlib import contextmanager
from pathlib import Path
import socket
import struct
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ops import g1_dispatch as broker


class Local(broker.Endpoint):
    def run_once(self,data):
        if data != b"{}":
            raise ValueError("bad test payload")
        self.hits += 1
        if self.entered is not None:
            self.entered.set()
            if not self.resume.wait(5):
                raise TimeoutError("test synchronization")
        return {"answer":"public fixture"}


@contextmanager
def serving(hold=False):
    with Local((broker.sc.LOOPBACK,0),broker.Handler) as node:
        node.error = node.fault = None
        node.hits = node.unstarted_resets = node.denied_catalogues = node.closed_catalogues = 0
        node.sent, node.entered, node.resume = threading.Event(), threading.Event() if hold else None, threading.Event()
        t = threading.Thread(target=node.serve_forever, args=(.03,))
        t.start()
        try:
            yield node
        finally:
            node.resume.set()
            node.shutdown()
            t.join(5)
            if t.is_alive():
                raise AssertionError("stuck server")


POST = (b"POST /v1/chat/completions HTTP/1.0\r\nContent-Type: application/json\r\n"
        b"Content-Length: 2\r\n\r\n{}")


def connect(node):
    return socket.create_connection(node.server_address, timeout=5)


def drain(sock):
    chunks = []
    while chunk := sock.recv(256):
        chunks.append(chunk)
    return b"".join(chunks)


def reset(sock):
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH" if sys.platform=="win32" else "ii",1,0))
    sock.close()


class Transport(unittest.TestCase):
    def test_pre_http_resets_have_no_authority(self):
        with serving() as node, patch.object(broker,"peer_allowed") as allowed:
            for failure in (ConnectionResetError(),ConnectionAbortedError()):
                sock = Mock()
                sock.recv.side_effect = failure
                node.finish_request(sock,("127.0.0.1",12345))
                sock.recv.assert_called_once_with(1,socket.MSG_PEEK)
            self.assertEqual(node.unstarted_resets,2)
            self.assertFalse(node.sent.is_set())
            self.assertIsNone(node.error)
            self.assertEqual(node.hits,0)
            allowed.assert_not_called()
            for failure in (TimeoutError(),OSError(),BrokenPipeError(),RuntimeError()):
                sock = Mock()
                sock.recv.side_effect = failure
                with self.assertRaises(type(failure)):
                    node.finish_request(sock,("127.0.0.1",12345))

    def test_reset_after_one_byte_is_a_fault(self):
        with serving() as node, patch.object(broker.HTTPServer,"finish_request",side_effect=ConnectionResetError()):
            sock = Mock()
            sock.recv.return_value = b"P"
            with patch.object(node,"get_request",return_value=(sock,("127.0.0.1",12345))):
                node._handle_request_noblock()
            self.assertEqual(node.unstarted_resets,0)
            self.assertEqual((node.error,node.fault),("connection ended",)*2)
            self.assertFalse(node.sent.is_set())
            self.assertEqual(node.hits,0)

    def test_busy_then_unrelated_abort_and_empty_probe(self):
        # Hold the real single-threaded endpoint, queue a second socket, reset that socket,
        # release the handler, then synchronize via a third (empty) probe. No replay.
        with serving(True) as node, patch.object(broker,"peer_allowed") as allowed, connect(node) as active:
            active.sendall(POST)
            self.assertTrue(node.entered.wait(5))
            reset(connect(node))
            with connect(node) as end:
                end.shutdown(socket.SHUT_WR)
                node.resume.set()
                self.assertIn(b'{"answer":"public fixture"}',drain(active))
                self.assertEqual(drain(end),b"")
            self.assertTrue(node.sent.is_set())
            self.assertEqual(allowed.call_count,1)
            self.assertEqual(node.hits,1)
            self.assertIsNone(node.error)
            self.assertIsNone(node.fault)
            self.assertIn(node.unstarted_resets,(0,1))  # OS may discard the socket before accept

    def test_rejected_peer_is_sticky(self):
        with serving() as node, patch.object(broker,"peer_allowed",side_effect=ValueError("bad peer")):
            with connect(node) as client:
                client.sendall(POST)
                self.assertIn(b"503",drain(client))
            self.assertEqual(node.error,"bad peer")
            self.assertEqual(node.fault,"unverified HTTP request")
            self.assertEqual(node.hits,0)

    def test_malformed_and_unexpected_methods_fault(self):
        for raw in (b"bad\r\n\r\n",b"GET / HTTP/1.0\r\n\r\n"):
            with self.subTest(method=raw), serving() as node, connect(node) as client:
                client.sendall(raw)
                drain(client)
                self.assertEqual(node.fault,"rejected HTTP request")
                self.assertEqual(node.hits,0)
                self.assertFalse(node.sent.is_set())

    def test_rejected_catalogue_cannot_discharge_a_grant(self):
        with serving() as node, patch.object(broker,"peer_allowed") as peer:
            node.slot = original = object()
            with connect(node) as client:
                client.sendall(b"GET /v1/models HTTP/1.1\r\nHost: localhost\r\n\r\n")
                data = drain(client)
            self.assertEqual(data,b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            self.assertIs(node.slot,original)
            self.assertEqual((node.hits,node.denied_catalogues,node.closed_catalogues),(0,1,0))
            self.assertIsNone(node.fault)
            self.assertFalse(node.sent.is_set())
            peer.assert_not_called()

    def test_catalogue_disconnect_while_rejecting_only(self):
        with serving() as node, patch.object(broker.Handler,"end_headers",side_effect=ConnectionResetError()):
            with connect(node) as client:
                client.sendall(b"GET /v1/models HTTP/1.0\r\n\r\n")
                self.assertEqual(drain(client),b"")
            self.assertEqual((node.denied_catalogues,node.closed_catalogues),(1,1))
            self.assertIsNone(node.error)
            self.assertIsNone(node.fault)
            self.assertFalse(node.sent.is_set())

    def test_bad_catalogue_is_not_the_empty_probe(self):
        for header in (b"Transfer-Encoding: chunked", b"Content-Length: 2",
                       b"Content-Length: 0\r\nContent-Length: 0", b"Expect: 100-continue"):
            with self.subTest(header=header),serving() as node,connect(node) as client:
                client.sendall(b"GET /v1/models HTTP/1.0\r\n"+header+b"\r\n\r\n")
                self.assertIn(b"404",drain(client))
                self.assertEqual(node.fault,"rejected HTTP request")
                self.assertEqual(node.denied_catalogues,0)

    def test_reset_on_actual_request_never_reports_sent(self):
        with serving(True) as node, patch.object(broker,"peer_allowed"):
            active = connect(node)
            active.sendall(POST)
            self.assertTrue(node.entered.wait(5))
            reset(active)
            node.resume.set()
            with connect(node) as end:
                end.shutdown(socket.SHUT_WR)
                drain(end)
            self.assertEqual(node.hits,1)
            self.assertFalse(node.sent.is_set())
            self.assertEqual(node.fault,"connection ended")


if __name__=="__main__":
    unittest.main(verbosity=2)
