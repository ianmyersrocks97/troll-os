"""Only stand-ins for the endpoints and sidecar. No sockets or child processes."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ops.g1_successor import test_driver as h

d, c = h.d, h.c


class Endpoint:
    def __init__(self, port):
        self.server_address = ("127.0.0.1", port)
        self.stop = threading.Event()
        self.exited = self.closed = False

    def __enter__(self):
        return self

    def serve_forever(self, poll):
        self.stop.wait(15)
        self.exited = True

    def shutdown(self):
        self.stop.set()

    def __exit__(self, *exc):
        c.need(self.exited and self.stop.is_set(), "endpoint survived shutdown")
        self.closed = True


class Sidecar:
    url = h.ENDPOINT[:-3]

    def __init__(self, backends, bad_teardown):
        self.backends = backends
        self.bad_teardown = bad_teardown
        self.active = False

    def __enter__(self):
        self.active = True
        return self

    def audit_network(self):
        return {"ok": self.active}

    def __exit__(self, *exc):
        self.active = False
        self.evidence = dict(tree_gone=True, port_closed=True, scratch_removed=True,
                             key_in_files=self.bad_teardown)


class TestService(unittest.TestCase):
    def driver(self, *, deny=None, bad_teardown=False):
        rig = h.Rig(self, "rehearse", deny=deny)
        nodes, sidecars = [], []

        def new_node(pair, handler):
            c.need(pair == ("127.0.0.1", 0) and handler is d.frozen.Handler, "unexpected listener")
            nodes.append(Endpoint(5007 + len(nodes)))
            return nodes[-1]

        def new_sidecar(backends):
            sidecars.append(Sidecar(backends, bad_teardown))
            return sidecars[-1]

        def control(active, gateway, name, job, packet, mode):
            c.need(active[name] in nodes and gateway is sidecars[0] and gateway.active
                   and mode in ("disabled", "smoke"), "bad control")
            return deepcopy(rig.controls[name][int(mode == "smoke")]), None

        side = SimpleNamespace(LOOPBACK="127.0.0.1", g1_backends=h.d.frozen.sc.g1_backends,
                               Sidecar=new_sidecar)
        for key, value in dict(_Endpoint=new_node, sc=side, control=control).items():
            rig.stack.enter_context(patch.object(d, key, value))
        return rig, nodes, sidecars

    def test_closed_even_on_failure(self):
        for phase in ("start", "ready", "rehearse", "finished", "body", "unused", "cleanup", "ok"):
            with self.subTest(phase=phase), ExitStack() as patches:
                rig, nodes, sidecars = self.driver(deny=phase, bad_teardown=phase == "cleanup")
                patches.callback(rig.stack.close)

                def run():
                    with d.service(rig.lease, mode="rehearse") as s:
                        self.assertIsNone(s.teardown)
                        if phase == "body":
                            raise ValueError("interrupted")
                        if phase != "unused":
                            self.assertEqual(s.rehearse(), h.rehearsal())
                    return s

                if phase == "ok":
                    session = run()
                    self.assertTrue(session.teardown["tree_gone"])
                    with self.assertRaises(ValueError):
                        session.rehearse()
                else:
                    with self.assertRaises((ValueError, RuntimeError)):
                        run()
                self.assertEqual(len(nodes), 0 if phase == "start" else 2)
                self.assertTrue(all(n.closed and n.exited for n in nodes))
                self.assertEqual(len(sidecars), 0 if phase == "start" else 1)
                self.assertTrue(all(not s.active for s in sidecars))


if __name__ == "__main__":
    unittest.main()
