"""Independent synthetic observer and negative controls for offline W34 replay."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/rollback_drill.py"
spec = importlib.util.spec_from_file_location("rollback_drill", SCRIPT)
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)

RUN, A, B, C, OLD = (c * 32 for c in "abcde")
ONE, TWO, BAD, OTHER = ("sha256:" + c * 64 for c in "1234")
ARGS = [RUN, ONE, TWO, BAD]
IMAGE = "ghcr.io/ianmyersrocks97/hexgenieos-image@"
UNIT = "hive-gateway.service"
SCOPE = dict(scope="development-replay", live_vm="NOT_RUN",
             signature_verification="NOT_RUN", release="BLOCKED")
EXPECTED = dict(run=RUN, sequence=[ONE, TWO, ONE], unsigned=BAD, boots=[A, B, C])


def capture():
    healthy = dict(status=dict(exit=0, booted=ONE, staged=None), health_exit=0,
                   health=dict(healthy=True, release="v1", booted_digest=ONE, failures=[]),
                   gateway=dict(unit=UNIT, state="active"))
    return [
        dict(run=RUN, phase="baseline", transport="ok", boot=A, **deepcopy(healthy)),
        dict(run=RUN, phase="switch-unsigned", transport="ok", boot=A, remote_exit=1,
             target=IMAGE + BAD, policy=dict(subject=IMAGE + BAD, action="switch",
                                             decision="deny", reason="missing-signature")),
        dict(run=RUN, phase="after-refusal", transport="ok", boot=A, **deepcopy(healthy)),
        dict(run=RUN, phase="switch-v2", transport="ok", boot=A, remote_exit=0,
             target=IMAGE + TWO, staged=TWO),
        dict(run=RUN, phase="drill", transport="ok", boot=B, health_exit=1,
             status=dict(exit=0, booted=TWO, staged=None),
             gateway=dict(unit=UNIT, state="failed", failed_command="ExecStartPre=/bin/false", exit=1),
             health=dict(healthy=False, release="v2-drill", booted_digest=TWO,
                         failures=[UNIT + " not active", "gateway liveness"])),
        dict(run=RUN, phase="rollback", transport="ok", boot=B, remote_exit=0,
             target=IMAGE + ONE, staged=ONE),
        dict(run=RUN, phase="restored", transport="ok", boot=C, **healthy),
    ]


def wire(value):
    return json.dumps(value, separators=(",", ":")).encode()


class Replay(unittest.TestCase):
    def test_complete(self):
        self.assertEqual(drill.evaluate(ARGS, wire(capture())), EXPECTED)

    def test_legacy_false_positive(self):
        events = capture()
        events[1].update(transport="ssh-failed", remote_exit=255)
        del events[1]["policy"]
        # Synthetic projection through the historical shell's two predicates.
        start, switch, _, _, bad, _, end = events
        unsigned_switch_rejected = switch["remote_exit"] != 0
        legacy = (start["status"]["booted"] != bad["status"]["booted"]
                  and end["status"]["booted"] == start["status"]["booted"]
                  and start["health"]["healthy"] is True and bad["health"]["healthy"] is False
                  and end["health"]["healthy"] is True and unsigned_switch_rejected is True)
        self.assertTrue(legacy)
        with self.assertRaisesRegex(drill.Mismatch, "^switch-unsigned$"):
            drill.evaluate(ARGS, wire(events))
        print("Synthetic SSH 255 without policy evidence: legacy PASS, replay rejected")


class Contract(unittest.TestCase):
    def cli(self, data, args=ARGS, error=None):
        proc = subprocess.run([sys.executable, "-IB", str(SCRIPT), *args], input=data,
                              capture_output=True, check=False, timeout=10)
        expected = dict(SCOPE, matched=error is None, **(EXPECTED if not error else {"error": error}))
        self.assertEqual(proc.returncode, int(error is not None))
        self.assertEqual(proc.stderr, b"")
        self.assertEqual(proc.stdout, json.dumps(expected, sort_keys=True).encode() + b"\n")

    def test_wire(self):
        data = wire(capture())
        self.cli(data)
        self.cli(json.dumps(capture(), indent=2, sort_keys=True).encode())
        self.cli(data.ljust(16384), error=None)
        self.cli(data.ljust(16385), error="size")
        self.cli(data, ARGS[:-1], "expectations")
        self.cli(data, [OLD, ONE, TWO, BAD], "baseline")
        self.cli(data.replace(b'"staged":null', b'"staged":null,"sta\\u0067ed":null', 1),
                 error="duplicate-key")
        self.cli(data.replace(b'"missing-signature"', b'"denied"'), error="switch-unsigned")
        self.cli(data[:-1], error="input")
        self.cli(wire({"verdict": "PASS"}), error="sequence")


class Security(unittest.TestCase):
    def reject(self, events, phase=None):
        with self.assertRaises(drill.Mismatch) as error:
            drill.evaluate(ARGS, wire(events))
        if phase:
            self.assertEqual(str(error.exception), phase)

    def test_independent_expectations(self):
        data = wire(capture())
        for i in range(4):
            for value in ("", "latest", ARGS[i] + "\n", OLD if i == 0 else OTHER, *ARGS[1:]):
                if value != ARGS[i]:
                    with self.assertRaises(drill.Mismatch):
                        drill.evaluate(ARGS[:i] + [value] + ARGS[i + 1:], data)
            # Substitute consistently across every observed field in a complete attempt.
            replacement = OLD if i == 0 else OTHER
            with self.assertRaises(drill.Mismatch):
                drill.evaluate(ARGS, data.replace(ARGS[i].encode(), replacement.encode()))

    def test_consistent_but_invalid(self):
        data = wire(capture())
        for i, value in [(0, ""), (0, "A" * 32), (1, TWO), (2, BAD), (3, ONE),
                         (1, "sha256:" + "A" * 64), (2, TWO[:-1]), (3, "unsigned-test")]:
            args = ARGS[:i] + [value] + ARGS[i + 1:]
            with self.assertRaisesRegex(drill.Mismatch, "^expectations$"):
                drill.evaluate(args, data.replace(ARGS[i].encode(), value.encode()))
        with self.assertRaisesRegex(drill.Mismatch, "^baseline$"):
            drill.evaluate(ARGS, data.replace(A.encode(), b"unknown"))

    def test_interrupted_duplicate_reordered_stale(self):
        events = capture()
        for i in range(len(events)):
            self.reject(events[:i], "sequence")
            self.reject(events[:i] + events[i + 1:], "sequence")
            self.reject(events[:i] + [events[i]] + events[i:], "sequence")
            self.reject(events[:i] + [events[i - 1]] + events[i + 1:])
            mixed = capture()
            mixed[i]["run"] = OLD
            self.reject(mixed, events[i]["phase"])
        self.reject(events[::-1])
        for i, boot in [(2, C), (4, A), (6, A), (6, B)]:
            mixed = capture()
            mixed[i]["boot"] = boot
            self.reject(mixed, mixed[i]["phase"])

    def test_semantic_faults(self):
        for index, path, value in [
            (1, "transport", "ssh-failed"), (1, "remote_exit", 255), (1, "remote_exit", 0),
            (1, "policy.subject", IMAGE + TWO), (1, "policy.action", "pull"),
            (1, "policy.reason", "registry-auth"), (1, "policy.decision", "allow"),
            (2, "status.staged", BAD), (2, "status.booted", BAD), (2, "health.healthy", False),
            (3, "staged", ONE), (4, "health.booted_digest", ONE), (4, "status.booted", ONE),
            (4, "gateway.state", "active"), (4, "gateway.failed_command", "ExecStart=/bin/false"),
            (4, "health.failures", ["llama-swap health"]), (4, "gateway.exit", 2),
            (4, "health.failures", capture()[4]["health"]["failures"] + ["fixture missing"]),
            (5, "remote_exit", 1), (6, "status.staged", TWO), (6, "health.release", "v2-drill"),
            (6, "health.failures", ["gateway liveness"]), (6, "gateway.state", "failed"),
        ]:
            events = capture()
            parts = path.split(".")
            node = events[index] if len(parts) == 1 else events[index][parts[0]]
            node[parts[-1]] = value
            self.reject(events, events[index]["phase"])

    def test_exact_fields_and_types(self):
        events = capture()

        def mutate(node, phase):
            node["verdict"] = "PASS"
            self.reject(events, phase)
            del node["verdict"]
            for key, original in list(node.items()):
                del node[key]
                self.reject(events, phase)
                if isinstance(original, int):
                    node[key] = int(original) if type(original) is bool else bool(original)
                    self.reject(events, phase)
                node[key] = original
                if type(original) is dict:
                    mutate(original, phase)

        for event in events:
            mutate(event, event["phase"])

    def test_malformed(self):
        data = wire(capture())
        for number in (b"0.0", b"-0", b"NaN", b"Infinity", b"1e999"):
            with self.assertRaisesRegex(drill.Mismatch, "^number$"):
                drill.evaluate(ARGS, data.replace(b'"exit":0', b'"exit":' + number, 1))
        for raw in (b"", b"\xff", data + data, data + b"\0", b"[" * 2000, b"null", b"[1]" * 7):
            with self.assertRaises((ValueError, RecursionError)):
                drill.evaluate(ARGS, raw)


if __name__ == "__main__":
    modes = {"test": Replay, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit("expected test, contract or security")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(modes[sys.argv[1]])
    sys.exit(0 if unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite).wasSuccessful() else 1)
