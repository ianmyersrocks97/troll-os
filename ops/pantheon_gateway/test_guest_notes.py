"""Host and guest refusal checks using public W28 data and disposable storage."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guest_notes
import notes_result as host
from notes_policy import requests


class ClosedNotes(unittest.TestCase):
    def setUp(self):
        self.row = requests()[0] | dict(decision=dict(inputs_sha256=guest_notes.PINS[0]))
        self.proof = dict(checks=dict(note0_inputs=71, note0_outputs=9, note0_date=20270119, note0_ms=50),
                          observation=dict(observation_sha256="a"*64))

    def test_guest_refuses_unverified_response(self):
        def answer(text):
            return [dict(message=dict(content=text), finish_reason="stop")]
        data = dict(model="local-second", _served_by="openai/a2-nanbeige", choices=answer("2027-01-19"),
                    usage=dict(prompt_tokens=71,completion_tokens=9))
        self.assertEqual(guest_notes.validate(self.row, data, 9)["date"], 20270119)
        for change in (dict(choices=answer("2027-01-12")), dict(choices=answer("2027-01-19 extra")),
                       dict(choices=[]), dict(model="unallocated"),dict(_served_by=None),
                       dict(usage=dict(prompt_tokens=193,completion_tokens=9))):
            with self.assertRaises(ValueError):
                guest_notes.validate(self.row, data | change, 9)
        with self.assertRaises(ValueError):
            guest_notes.validate(self.row, data, 8)

    def test_wrong_date_fails_before_publication(self):
        for bad in (True, 20270112, 20270408):
            with self.assertRaises(ValueError):
                host.render(self.row, self.proof | dict(checks=self.proof["checks"] | dict(note0_date=bad)))

    def test_replay_tamper_and_stop(self):
        with tempfile.TemporaryDirectory(dir=host.ROOT / "artifacts") as tmp:
            root = Path(tmp).resolve()
            with patch.object(host, "STORE", root):
                self.assertTrue(host.reconcile(self.row, self.proof, save=True)["created"])
                self.assertFalse(host.reconcile(self.row, self.proof, save=True)["created"])
                (root / "STOP").touch()
                with self.assertRaises(ValueError):
                    host.reconcile(self.row, self.proof)
                (root / "STOP").unlink()
                edited = root / self.row["work_id"] / "report.md"
                edited.write_bytes(b"manual edit")
                with self.assertRaises(ValueError):
                    host.reconcile(self.row, self.proof, save=True)
                self.assertEqual(edited.read_bytes(), b"manual edit")


if __name__ == "__main__":
    unittest.main()
