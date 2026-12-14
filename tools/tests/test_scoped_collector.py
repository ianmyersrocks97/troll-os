"""Local Windows checks using synthetic OTLP and the installed pinned collector."""
from contextlib import contextmanager, nullcontext
import datetime as dt
import hashlib
import http.client
import io
import json
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import time
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).absolute().parents[2]
PACKET = ROOT / "ledger/overseer/packets/REC-05-LAUNCH/a1"
sys.path.insert(0, str(ROOT / "scaffold/runner"))
with patch.dict(sys.modules, yaml=SimpleNamespace()):  # runner config parsing is unused
    import run_workorder as runner
    import scoped_collector as sc

t, rollup, sender = runner.telemetry, runner.ledger_rollup, sc.receipt_sender
assert t is sc.telemetry is sender.telemetry
WID = "REC-05-LAUNCH"
ROLES = ("builder", "verifier")
TOTAL = dict(input_tokens=40, output_tokens=16)
UNKNOWN = dict.fromkeys(TOTAL)


def fresh(label):
    return Path(tempfile.mkdtemp(prefix="builder-" + label + "-", dir=PACKET))


def listeners(*, port=None, pid=None):
    return sorted((addr, socket.ntohs(local & 65535), owner)
                  for state, addr, local, _, _, owner in sender._tcp_rows()
                  if state == 2 and (pid is None or owner == pid)
                  and (port is None or socket.ntohs(local & 65535) == port))


def route():
    endpoint = runner.child_env(WID, "BUILD", "probe")["OTEL_EXPORTER_OTLP_ENDPOINT"]
    args = t.codex_config_args(WID, "BUILD", "probe")
    otel = tomllib.loads("\n".join(args[1::2]))["otel"]
    for key, path in (("trace_exporter", "traces"), ("exporter", "logs"), ("metrics_exporter", "metrics")):
        assert otel[key]["otlp-http"]["endpoint"] == endpoint + "/v1/" + path
    return endpoint, t._receipt_sender.get()


def attempt(identity):
    steps = []
    for role in ROLES:
        event = dict(event="finish", state="WAITING_VERIFICATION", role=role, attempt_id=identity,
                     run_id=identity + "-" + role, work_id=WID)
        steps.append({"class": "A", "role": role, "events": [event], "exit_code": 0, "stop_reason": None})
    return runner._attempt_tokens(WID, identity, steps, True)


def export(active, proc, run, canary, *, span=False, late=False):
    def attr(key, value):
        return dict(key=key, value={"intValue" if type(value) is int else "stringValue": str(value)})

    resource = {"attributes": [attr("hive.run_id", run), attr("executor.class", "A"),
                               attr("work_id", WID), attr("prompt", canary)]}
    stamp = str(time.time_ns())
    if span:
        signal = "traces"
        record = dict(traceId=secrets.token_hex(16), spanId=secrets.token_hex(8), name=canary,
                      startTimeUnixNano=stamp, endTimeUnixNano=stamp,
                      attributes=[attr("gen_ai.usage.input_tokens", 17), attr("gen_ai.usage.output_tokens", 9),
                                  attr("prompt", canary)])
        payload = dict(resourceSpans=[dict(resource=resource, scopeSpans=[dict(spans=[record])])])
    else:
        signal = "logs"
        record = dict(timeUnixNano=stamp, body=dict(stringValue=canary),
                      attributes=[attr("event.name", "api_request"), attr("session.id", run),
                                  attr("event.sequence", 2 if late else 1), attr("prompt", canary),
                                  attr("input_tokens", 3 if late else 20), attr("output_tokens", 2 if late else 5)])
        payload = dict(resourceLogs=[dict(resource=resource, scopeLogs=[dict(logRecords=[record])])])

    assert canary in json.dumps(payload)
    deadline = time.monotonic() + 5
    assert sender._owned(active.port, proc.pid, deadline) and proc.poll() is None
    conn = http.client.HTTPConnection("127.0.0.1", active.port, timeout=5)
    try:
        conn.connect()
        conn.auto_open = 0
        address, client = conn.sock.getsockname()
        assert address == "127.0.0.1" and conn.sock.getpeername() == (address, active.port)
        assert sender._owned(active.port, proc.pid, deadline, client)
        assert sender.receipt_sender(proc, active.port)  # check original Windows handle
        conn.request("POST", "/v1/" + signal, json.dumps(payload),
                     {"Content-Type": "application/json", "Connection": "close"})
        reply = conn.getresponse()
        assert reply.status == 200 and json.loads(reply.read(4097)) in ({}, {"partialSuccess": {}})
        assert proc.poll() is None
    finally:
        conn.close()


def recompute(paths, identity, reverse, *, early=False):
    expected = [(17, 9), (20, 5) if early else (23, 7)]
    for role, counts in zip(ROLES, reversed(expected) if reverse else expected):
        report = rollup.rollup(WID, paths, "A", run_id=identity + "-" + role)
        if tuple(report["usage"][key] for key in TOTAL) != counts:
            return False
    return True


def released(root, proc, port):
    assert proc.returncode is not None and proc._handle.closed
    assert not listeners(port=port)
    # Reopen after process teardown. Keep all trials, including failed checks.
    for file in root.rglob("*"):
        if file.is_file():
            with file.open("rb") as stream:
                stream.read(1)


class Real(unittest.TestCase):
    def exercise(self, reverse):
        root = fresh("reverse" if reverse else "forward")
        day = dt.datetime.now(dt.timezone.utc).date()
        identity = secrets.token_hex(12)
        canary = "synthetic prompt " + secrets.token_hex(16)
        owner = listeners(port=4318)
        self.assertEqual(route(), (t.ENDPOINT, None))
        with patch.object(runner, "ROOT", root), patch.object(sc, "_ready", wraps=sc._ready) as ready:
            with sc.scoped_collector(root) as active:
                proc, port = ready.call_args.args
                self.assertEqual((active.pid, active.port), (proc.pid, port))
                self.assertEqual(listeners(pid=proc.pid), [(sender._IPV4, port, proc.pid)])
                self.assertEqual(active.ledger, root / "ledger/otel" / f"{day}.jsonl")
                self.assertEqual(active.config_sha256, t.sha(root / "scratch/collector.json"))
                self.assertEqual(route()[0], f"http://127.0.0.1:{port}")
                self.assertTrue(callable(route()[1]))
                for role in ROLES:
                    export(active, proc, identity + "-" + role, canary, span=(role == "builder") != reverse)
                deadline = time.monotonic() + 5
                while not recompute(runner._ledger_snapshot(), identity, reverse, early=True):
                    if time.monotonic() >= deadline:
                        self.fail("first two exports missing")
                    time.sleep(.05)
                export(active, proc, identity + ("-builder" if reverse else "-verifier"), canary, late=True)
                counts, reason = attempt(identity)
                self.assertEqual((counts, reason), (TOTAL, None))
                digest = t.sha(active.ledger)
                with t.collector_scope(port):
                    missing, reason = attempt(identity)
                    self.assertEqual(missing, UNKNOWN)
                    self.assertTrue(reason)
        released(root, proc, port)
        self.assertEqual(route(), (t.ENDPOINT, None))
        self.assertEqual(owner, listeners(port=4318))
        self.assertEqual(t.sha(active.ledger), digest)
        self.assertTrue(recompute([active.ledger], identity, reverse))
        self.assertEqual(list((root / "ledger/otel").iterdir()), [active.ledger])
        for path in root.rglob("*"):
            if path.is_file():
                self.assertFalse(canary.encode() in path.read_bytes(), "unredacted test payload")
        print("\n" + json.dumps(dict(synthetic=True, reverse_roles=reverse, attempt=identity, work_id=WID,
                              pid=proc.pid, port=port, validation=0, config_sha256=active.config_sha256,
                              pins=sc._PINS_SHA, archive=sc._ARCHIVE_SHA, binary=sc._BINARY_SHA,
                              path=active.ledger.relative_to(PACKET).as_posix(), sha256=digest,
                              owner_unchanged=True, reaped=True, reopened=True, canary_absent=True,
                              marker_snapshot=counts, recomputed=True, no_sender_unknown=True)))


class Pipeline(Real):
    def test_trace_builder(self):
        self.exercise(False)


class Contract(Real):
    def test_log_builder(self):
        self.exercise(True)


class Security(unittest.TestCase):
    def test_environment_and_workspace(self):
        root = fresh("unsafe")
        env = sc._environment(root)
        self.assertEqual(set(env), {"HOME", "TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA",
                                    "PROGRAMDATA", "USERPROFILE", "SYSTEMROOT", "WINDIR", "HOMEDRIVE", "HOMEPATH"})
        self.assertTrue(all(env[key] == str(root) for key in ("HOME", "USERPROFILE", "TEMP", "TMP")))
        original = root / "existing"
        original.write_bytes(b"preserve")
        linked = root / "alias"
        linked.hardlink_to(original)
        with self.assertRaises(ValueError):
            sc._plain(linked, file=True)
        for bad in (root, Path("relative"), root / "..", root / "bad$name", root / "unsafe:stream", original):
            with self.assertRaises(ValueError), sc.scoped_collector(bad):
                self.fail("unsafe root accepted")
        with patch.object(Path, "lstat", return_value=SimpleNamespace(st_file_attributes=0x400)):
            with self.assertRaises(ValueError):
                sc._plain(root)
        self.assertEqual(original.read_bytes(), b"preserve")

    def test_identity(self):
        with self.assertRaisesRegex(ValueError, "pins"):
            sc._verify(io.BytesIO(b"changed"), None, None)
        with sc._locked(sc._PINS) as pins, self.assertRaisesRegex(ValueError, "archive"):
            sc._verify(pins, io.BytesIO(b"changed"), None)
        with (sc._locked(sc._PINS) as pins, sc._locked(sc._ARCHIVE) as archive,
              self.assertRaisesRegex(ValueError, "installed")):
            sc._verify(pins, archive, io.BytesIO(b"changed"))

    def test_config(self):
        original = t.collector_config
        for change in (lambda c: c["receivers"].clear(), lambda c: c["exporters"].update(extra={}),
                       lambda c: c["processors"].pop("transform/privacy"),
                       lambda c: c["service"]["telemetry"]["metrics"].update(level="basic"),
                       lambda c: c["exporters"]["file"].update(path="elsewhere")):
            def altered(path):
                config = original(path)
                change(config)
                return config
            with (patch.object(t, "collector_config", altered), self.assertRaises((ValueError, KeyError)),
                  sc.scoped_collector(fresh("drift"))):
                self.fail("changed config accepted")
        self.assertEqual(route(), (t.ENDPOINT, None))

    def test_validation_rejection(self):
        with (patch.object(sc, "_child", return_value=nullcontext(SimpleNamespace(wait=lambda timeout: 1))) as child,
              self.assertRaisesRegex(RuntimeError, "validation"), sc.scoped_collector(fresh("invalid"))):
            self.fail("failed validation accepted")
        self.assertEqual(child.call_count, 1)
        self.assertTrue(child.call_args.kwargs["validate"])

    def test_disk_drift_after_validation(self):
        root = fresh("disk")
        original = sc._child

        @contextmanager
        def trial(*args, **kwargs):
            with original(*args, **kwargs) as process:
                yield process
            if kwargs["validate"]:
                # Harmless whitespace changes the exact bytes just validated.
                with (root / "scratch/collector.json").open("ab") as stream:
                    stream.write(b" ")

        with (patch.object(sc, "_child", trial), self.assertRaisesRegex(ValueError, "config changed"),
              sc.scoped_collector(root)):
            self.fail("modified config accepted")
        self.assertEqual(route(), (t.ENDPOINT, None))

    def test_startup_exception(self):
        root = fresh("startup")
        with (patch.object(sc, "_ready", wraps=sc._ready) as ready,
              patch.object(sender, "_owned", side_effect=OSError("injected listener failure")),
              self.assertRaisesRegex(OSError, "injected listener failure"), sc.scoped_collector(root)):
            self.fail("yielded without readiness")
        released(root, *ready.call_args.args)
        self.assertEqual(route(), (t.ENDPOINT, None))

    def test_lost_child(self):
        root = fresh("loss")
        with patch.object(runner, "ROOT", root), patch.object(sc, "_ready", wraps=sc._ready) as ready:
            with self.assertRaisesRegex(RuntimeError, "lost scoped collector"), sc.scoped_collector(root):
                proc, port = ready.call_args.args
                proc.kill()
                proc.wait(timeout=5)
                counts, reason = attempt("lost")
                self.assertEqual(counts, UNKNOWN)
                self.assertTrue(reason)
        released(root, proc, port)
        self.assertEqual(route(), (t.ENDPOINT, None))

    def test_scope_exception(self):
        root = fresh("exception")
        owner = listeners(port=4318)
        with (patch.object(runner, "ROOT", root), patch.object(sc, "_ready", wraps=sc._ready) as ready,
              self.assertRaises(KeyboardInterrupt), sc.scoped_collector(root) as active):
            proc, port = ready.call_args.args
            self.assertEqual(proc.pid, active.pid)
            with patch.object(sender, "_owned", return_value=False) as owned:
                counts, reason = attempt("uncertain")
                self.assertEqual(counts, UNKNOWN)
                self.assertTrue(reason)
                self.assertEqual(owned.call_count, 1)
            raise KeyboardInterrupt
        released(root, proc, port)
        self.assertEqual(owner, listeners(port=4318))
        self.assertEqual(route(), (t.ENDPOINT, None))
        print("\n" + json.dumps(dict(trial=root.name, pid=proc.pid, port=port, reaped=True, reopened=True,
                              owner_unchanged=True, restored=True)))
        with self.assertRaises(ValueError), sc.scoped_collector(root):
            self.fail("reused work root")


if __name__ == "__main__":
    sys.argv[1] = {"test": "Pipeline", "contract": "Contract", "security": "Security"}[sys.argv[1]]
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
