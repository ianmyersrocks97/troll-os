"""Exercise the successor worker orchestration with inert aliases and local fixture bytes."""
from base64 import b64encode
from contextlib import contextmanager, nullcontext
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ops.g1_successor import test_driver as h

d, c = h.d, h.c
ORIGINAL = d.worker.complete


class InertBox:
    """No OS handle, listener, network, subprocess, GGUF, or real launch."""
    CPU = 2000

    def __init__(self, rig, folder, fault):
        self.rig, self.RUNTIME, self.fault = rig, folder, fault
        self.box = self
        self.checked = 0
        self.locked = False

    def install(self):
        cpu = SimpleNamespace(prepare=d.cpu.prepare, MEMORY=d.cpu.MEMORY, headroom=lambda n: None,
                              locked_file=self.lock, _Transfer=d.cpu._Transfer, parse_reply=d.cpu.parse_reply)
        for key, value in dict(complete=ORIGINAL, box=self, cpu=cpu, socket=self,
                               select=SimpleNamespace(select=lambda *args: ([], [], [])),
                               secrets=SimpleNamespace(token_bytes=lambda n: b"x"*n)).items():
            self.rig.stack.enter_context(patch.object(d.worker, key, value))

    def verify(self):
        name = self.rig.trial._model
        return {}, {"models": {name: dict(sha256=c.MODELS[name], path="inert.gguf", size_bytes=123)}}

    def guard(self, work):
        c.need(work.parent == self.RUNTIME and work.name.startswith("g1-worker-"), "scratch")

    def environment(self, work):
        self.guard(work)
        return {}

    def digest(self, outside):
        return c.sha(outside.read_bytes())

    def stage(self, work, manifest, env):
        self.guard(work)
        return {"worker.exe": h.sample.WORKER}

    @contextmanager
    def lock(self, path, size, sha):
        c.need(self.rig.events[-1] == "grant" and str(path) == "inert.gguf" and size == 123
               and sha == c.MODELS[self.rig.trial._model], "fake lock")
        self.locked = True
        try:
            yield 12345
        finally:
            self.locked = False

    def profile(self, work, env):
        return nullcontext("inert")

    def socket(self):
        return nullcontext(self)

    def bind(self, peer):
        c.need(peer == ("127.0.0.1", 0), "loopback")

    def listen(self, backlog):
        c.need(backlog == 2, "backlog")

    def settimeout(self, timeout):
        c.need(timeout == 2, "timeout")

    def getsockname(self):
        return "127.0.0.1", 5019

    def positive(self, listener):
        c.need(listener is self, "loopback fixture")

    def verify_stage(self, work, staged):
        self.checked += 1
        c.need(self.locked and staged["worker.exe"] == h.sample.WORKER, "wrong fixture")
        if self.checked == 2:
            c.need(self.rig.events[-1] == "endorse", "observer did not run first")
            if self.fault == "changed":
                raise ValueError("changed executable")

    def launch(self, work, sid, env, staged, mode, port, *, transfer):
        c.need(self.locked and self.checked == 2 and self.rig.events[-1] == "launch"
               and mode == "complete" and port == 5019, "premature launch")
        payload, handle, memory = d.cpu.checked_transfer(transfer, mode)
        trial = self.rig.trial
        c.need(payload and handle == 12345 and memory == d.cpu.MEMORY[trial._model], "wrong transfer")
        self.rig.events.append("inert-handoff")
        inputs, choices, fingerprint = h.sample.token_data(trial._model, trial.binding)
        ids, = [path for path, answer in choices if answer.encode() == self.rig.fake.answer]
        options = b"4096,4096,1,1,1,0 0,0,0,0,1,0 0"
        if self.fault == "offload":
            options = b"4096,4096,1,1,1,1 1,0,0,0,1,0 0"
        line = b" ".join((b"G1 IDS", b64encode(d.cpu._ids(inputs)), b64encode(bytes.fromhex(fingerprint)),
                          b64encode(d.cpu._ids(ids)), b"10013", options)) + b"\n"
        return dict(peak_bytes=1 << 30), line


class TestWorker(unittest.TestCase):
    def test_prelaunch_fence_and_reply(self):
        for fault in ("none", "changed", "offload"):
            with self.subTest(fault=fault):
                path = h.TestDriver.folder(self)
                rig = h.Rig(self).setup(path, recipe=h.sample.ORCHARD)
                box = InertBox(rig, path, fault)
                box.install()
                if fault == "none":
                    staged = rig.stage()
                    self.assertEqual(staged["answer_sha256"], c.sha(rig.fake.answer))
                    self.assertEqual(box.checked, 3)
                    self.assertEqual(rig.events[-2:], ["inert-handoff", "finished"])
                else:
                    reason = "changed executable" if fault == "changed" else "native options changed"
                    with self.assertRaisesRegex((ValueError, RuntimeError), reason):
                        rig.stage()
                    self.assertEqual("inert-handoff" in rig.events, fault == "offload")
                    with self.assertRaisesRegex(ValueError, "absent"):
                        rig.trial._store.deliver(rig.host.job)
                self.assertFalse(box.locked)
                self.assertEqual(list(path.glob("g1-worker-*")), [])


if __name__ == "__main__":
    unittest.main()
