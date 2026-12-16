"""In-process virtual clients and relay, no guest or emulator claim."""
from dataclasses import replace
from time import perf_counter
import unittest

from cryptography.exceptions import InvalidTag

from virtual_relay import Client, Checkpoint, Relay, pair_out_of_band


class VirtualHandoff(unittest.TestCase):
    def setUp(self):
        self.host, self.guest, self.phone = (Client(n) for n in ("host", "guest", "emulator"))
        self.relay = Relay()
        self.session = pair_out_of_band(self.host, self.phone)
        pair_out_of_band(self.phone, self.guest)
        pair_out_of_band(self.guest, self.host)
        self.task = Checkpoint("fixture-private-job", 1, "review-private-checklist", "private-effect")
        self.packet = self.host.seal("emulator", self.task)

    def test_disconnect_resume_round_trip(self):
        self.relay.offer(self.packet)
        self.phone.connected = False
        with self.assertRaises(ConnectionError):
            self.relay.deliver(self.phone)
        self.assertEqual(len(self.relay.pending), 1)
        self.assertFalse(self.phone.checkpoints)
        self.phone.connected = True
        resumed = self.relay.deliver(self.phone)
        self.assertEqual(resumed, self.task)
        next_task = replace(resumed, revision=2, cursor="reviewed", effect_id="effect-2")
        self.relay.offer(self.phone.seal("guest", next_task))
        reviewed = self.relay.deliver(self.guest)
        self.relay.offer(self.guest.seal("host", reviewed))
        self.assertEqual(self.relay.deliver(self.host), next_task)
        self.assertFalse(self.relay.pending)

    def test_no_plaintext_task_in_queue(self):
        self.relay.offer(self.packet)
        self.assertEqual(set(vars(self.relay)), {"pending"})
        for value in (self.task.job, self.task.cursor, self.task.effect_id):
            self.assertNotIn(value.encode(), self.packet.sealed + self.packet.header())
        self.assertNotEqual(self.packet.sealed, self.host.seal("emulator", self.task).sealed)
        with self.assertRaises(TypeError):
            self.relay.offer(self.task)

    def test_corrupt_or_redirected(self):
        for delta in (dict(sequence=77), dict(sealed=self.packet.sealed[:-1]),
                      dict(nonce=bytes(12)), dict(destination="guest"), dict(source="guest")):
            with self.assertRaises((InvalidTag, PermissionError)):
                self.phone.resume(replace(self.packet, **delta))
        self.assertEqual(self.phone.resume(self.packet), self.task)

    def test_replay_and_duplicate_after_reconnect(self):
        self.phone.resume(self.packet)
        self.phone.connected = False
        self.phone.connected = True
        for duplicate in (self.packet, self.host.seal("emulator", self.task),
                          self.guest.seal("emulator", replace(self.task, revision=2)),
                          self.host.seal("emulator", replace(self.task, effect_id="other"))):
            with self.assertRaises(PermissionError):
                self.phone.resume(duplicate)
        self.assertEqual(self.phone.checkpoints, {self.task.job: self.task})

    def test_revoke_disconnected_peer(self):
        self.relay.offer(self.packet)
        self.phone.connected = False
        started = perf_counter()
        self.host.revoke("emulator")
        self.phone.revoke("host")
        self.relay.purge(self.session)
        self.assertLess(perf_counter() - started, 5, "default-a2 virtual revoke")
        self.assertFalse(self.relay.pending)
        self.phone.connected = True
        with self.assertRaises(PermissionError):
            self.host.seal("emulator", self.task)
        with self.assertRaises(PermissionError):
            self.phone.resume(self.packet)
        pair_out_of_band(self.host, self.phone)
        with self.assertRaises(PermissionError):
            self.phone.resume(self.packet)
        self.assertEqual(self.phone.resume(self.host.seal("emulator", self.task)), self.task)

    def test_wrong_out_of_band_code(self):
        receiver = Client("emulator")
        receiver.pair("host", self.session, bytes(32))
        with self.assertRaises(InvalidTag):
            receiver.resume(self.packet)
