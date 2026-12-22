"""The live gates hash only the pins.yaml entries they use. Offline; nothing is launched.

Run from the checkout root with the pinned S0-02 interpreter and -IB.
"""
import copy
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import g1_dispatch as dispatch, g1_worker as worker
from tools import scoped_collector as collector

PINS = json.loads((ROOT / "pins.yaml").read_bytes())


def worker_gate(folder):
    with patch.object(worker, "guard"), patch.object(worker, "ROOT", folder):
        worker.verify()


def dispatch_gate(folder):
    with patch.object(dispatch, "ROOT", folder):
        dispatch.ModelPins().read_text(encoding="utf-8-sig")


def collector_gate(folder):
    with open(collector._ARCHIVE, "rb") as archive, open(collector._BINARY, "rb") as binary:
        collector._verify(io.BytesIO((folder / "pins.yaml").read_bytes()), archive, binary)


class EntryPins(unittest.TestCase):
    def run_gate(self, gate, pins):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            (folder / "pins.yaml").write_text(json.dumps(pins, indent=4), encoding="utf-8")
            gate(folder)

    def test_unrelated_entry_may_change(self):
        pins = copy.deepcopy(PINS)
        pins["tools"]["pypdf"]["version"] = "0"
        pins["models"]["qwen4-35b-a3b-nvfp4-basalt"]["status"] = "changed"
        pins["added"] = True
        for gate in (worker_gate, dispatch_gate, collector_gate):
            with self.subTest(gate=gate.__name__):
                self.run_gate(gate, pins)

    def test_used_entry_is_refused(self):
        cases = (
            (worker_gate, ("tools", "llama.cpp", "version"), RuntimeError, "pin"),
            (collector_gate, ("tools", "otel-collector", "license"), ValueError, "collector pins"),
            (dispatch_gate, ("models", "nanbeige", "sha256"), ValueError, "model pins"),
            (dispatch_gate, ("models", "incumbent", "path"), ValueError, "model pins"),
            (dispatch_gate, ("storage_budget",), ValueError, "model pins"),
        )
        for gate, path, error, message in cases:
            with self.subTest(path=path):
                pins = copy.deepcopy(PINS)
                row = pins
                for key in path[:-1]:
                    row = row[key]
                row[path[-1]] = "changed"
                with self.assertRaisesRegex(error, message):
                    self.run_gate(gate, pins)


if __name__ == "__main__":
    unittest.main(verbosity=2)
