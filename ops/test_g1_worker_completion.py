"""Offline adapter, grammar and refusal tests. Never issue a model grant."""
import base64
from datetime import date
from hashlib import sha256
from itertools import product
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if sys.platform == "win32":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ops import g1_worker as worker, g1_worker_completion as api


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Adapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        worker.guard()
        cls.day = date(2026, 12, 17)
        cls.packet = api.journey.synthetic_request()
        cls.key = cls.packet["request_id"]
        cls.prepared = {name: api.prepare(name, cls.packet, cls.key, cls.day) for name in api.ZERO}

    def reply(self, name, *, inputs=None, ids=None, digest=None):
        _, expected, choices, fingerprint, _ = self.prepared[name]
        return b" ".join((b"G1 IDS", base64.b64encode(api._ids(expected if inputs is None else inputs)),
                          base64.b64encode(fingerprint if digest is None else digest),
                          base64.b64encode(api._ids(next(iter(choices)) if ids is None else ids)),
                          b"10060 4096,4096,1,1,1,0 0,0,0,0,1,0 0\r\n"))

    def test_every_answer_reachable(self):
        expected = {api.journey.encode(dict(zip(("C1", "C2", "C3"), labels))).decode("ascii")
                    for labels in product(("changed", "removed", "added"), repeat=3)}
        for name, args in self.prepared.items():
            payload, ids, choices, _, _ = args
            self.assertLessEqual(len(payload), 4096)
            self.assertEqual(len(ids), 152 if name == "nanbeige" else 175)
            self.assertEqual(set(choices.values()), expected)
            for option, raw in choices.items():
                result = api.parse_reply(name, "complete", self.reply(name, ids=option), args)
                self.assertEqual(result["answer"], raw)
                self.assertEqual(result["output_ids"], list(option))
                self.assertEqual(result["classification_options"], 27)
                self.assertTrue(result["constrained"])

    def test_native_envelopes_are_mandatory(self):
        for name, args in self.prepared.items():
            prefix, end, start_ids, eos = api.FRAMES[name]
            ids, answer = next(iter(args[2].items()))
            self.assertEqual(ids[:len(start_ids)], start_ids)
            self.assertEqual(ids[-1], eos)
            decoded = args[4].decode(list(ids), skip_special_tokens=False)
            self.assertEqual(decoded, prefix + answer + end)
            self.assertNotIn("analysis", decoded)
            attacks = [ids[len(start_ids):], ids[:-1], ids[1:], (152343, *ids),
                       (*ids[:-1], 200007 if name == "incumbent" else 166100)]
            for unframed in attacks:
                with self.assertRaises((RuntimeError, ValueError)):
                    api.parse_reply(name, "complete", self.reply(name, ids=unframed), args)

    def test_reject_untrusted_ids_before_decoding(self):
        for name, args in self.prepared.items():
            spy = Mock()
            banned = api.gate.LIMITS[name]
            good = self.reply(name)
            corrupt = [b"", good+good, b"log\n"+good, good.replace(b"10060", b"0"),
                       good.replace(b"IDS", b"VOCAB"), self.reply(name, digest=b"x"*32),
                       good.replace(b"4096", b"8192"), good.replace(b"0,0,0,0,1,0", b"1,0,0,0,1,0"),
                       self.reply(name, inputs=[1]), self.reply(name, ids=[banned]),
                       self.reply(name, ids=[0]), self.reply(name, ids=[-1]),
                       self.reply(name, ids=[1]*129)]
            for data in corrupt:
                with self.assertRaises((RuntimeError, ValueError)):
                    api.parse_reply(name, "complete", data, (*args[:-1], spy))
                spy.decode.assert_not_called()

    def test_message_and_correlation_rejected(self):
        for name, packet, key in [
                ("alternate", self.packet, self.key),
                ("nanbeige", dict(self.packet, offload=1), self.key),
                ("incumbent", dict(self.packet, output_limit=129), self.key),
                ("nanbeige", self.packet, "0"*64),
                ("incumbent", dict(self.packet, messages=[dict(role="user", content="unlisted")]), self.key)]:
            with self.assertRaises((RuntimeError, ValueError)):
                api.prepare(name, packet, key, self.day)

    def test_non_grant_cannot_open_model_or_create_worker(self):
        # Never import or call a live broker. Only denials are exercised.
        for denied in [False, None, 1]:
            dispatch = SimpleNamespace(check_grant=Mock(return_value=denied), consume_grant=Mock())
            with patch.dict(sys.modules, {"ops.g1_dispatch": dispatch}), \
                 patch.object(worker, "stage") as stage, patch.object(api, "locked_file") as locked:
                with self.assertRaisesRegex(RuntimeError, "grant denied"):
                    api.complete("nanbeige", self.packet, self.key, self.day)
                dispatch.check_grant.assert_called_once()
                dispatch.consume_grant.assert_not_called()
                stage.assert_not_called()
                locked.assert_not_called()

    def test_locked_handle_denies_write_and_wrong_hash(self):
        worker.RUNTIME.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=worker.RUNTIME, prefix="g1-test-") as folder:
            file = Path(folder) / "fixture"
            data = b"unchanged"
            file.write_bytes(data)
            with self.assertRaisesRegex(RuntimeError, "content changed"):
                with api.locked_file(file, len(data), "0"*64):
                    self.fail("accepted modified input")
            with api.locked_file(file, len(data), sha256(data).hexdigest()) as handle:
                self.assertFalse(os.get_handle_inheritable(handle))
                with self.assertRaises(PermissionError):
                    with file.open("r+b"):
                        self.fail("file writable under broker lock")
            self.assertEqual(file.read_bytes(), data)

    def test_one_shot_transfer_and_limits(self):
        with self.assertRaises(RuntimeError):
            api.checked_transfer(None, "vocab")
        tx = api._Transfer("incumbent", "vocab", self.prepared["incumbent"][0], 123)
        with self.assertRaises(RuntimeError):
            api.checked_transfer(tx, "complete")
        self.assertEqual(api.checked_transfer(tx, "vocab")[2], 768 << 20)
        with self.assertRaises(RuntimeError):
            api.checked_transfer(tx, "vocab")
        with patch.object(api.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(RuntimeError, "disk floor"):
                api.headroom(0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
