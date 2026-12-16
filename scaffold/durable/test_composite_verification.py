"""Synthetic W03 composite checks. Use /usr/bin/python3 -IB in the dedicated distro."""
import contextlib
from functools import partial
import io
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().with_name("composite_verification.py")
v = types.ModuleType("composite_verification")
v.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(v))
host = v._host
KEY = secrets.token_bytes(32)


def target(quote, start):
    span = dict(value=quote, quote=quote, start=start, end=start + len(quote))
    return dict(name=None, city=dict(status="value", spans=[span]), code=None)


# Literal slices and complete expected indexes, independent of both algorithms.
A = v.Source("D3", "🔹\ncity: 東京\nopen")
B = v.Source("D1", "city: Åbo\nnotes")
C = v.Source("D2", "tag\ncity: 東京\n")
D = v.Source("D3", "x🍂\ncity: Łódź\n")
JOB = v.Job("batch-1", "HIVE-429", "1", "city-index-v1", (A, B, C))
FACTS = dict(D3=target("東京", 8), D1=target("Åbo", 6), D2=target("東京", 10))
ONE = v.City("Åbo", 1, (v.Citation("D1", 6, 9),))
TWO = v.City("東京", 2, (v.Citation("D2", 10, 12), v.Citation("D3", 8, 10)))
INDEX = v.Index(3, 2, (ONE, TWO))
OTHER = JOB._replace(sources=(C, D, B))
CHANGED = dict(FACTS, D3=target("Łódź", 9))
SECOND = v.Index(3, 3, (ONE, v.City("Łódź", 1, (v.Citation("D3", 9, 13),)),
                        v.City("東京", 1, (v.Citation("D2", 10, 12),))))


def run(job=JOB, facts=FACTS, **kwargs):
    return v.run(job, facts, binding_key=KEY, **kwargs)


def observed(job=JOB, facts=FACTS, **kwargs):
    # Keep the public entry point and real evaluator. Never retain source IDs or producer errors.
    failure = []
    ordinal = 0
    produce = host.run

    def counted(*args, **params):
        nonlocal ordinal
        ordinal += 1
        return produce(*args, **params)

    with (patch.object(v, "_evaluate", partial(v._evaluate, _failure=failure)),
          patch.object(host, "run", counted)):
        result = run(job, facts, **kwargs)
    if failure and failure[0] in ("host", "host timeout", "host cancellation"):
        failure[0] += f" (source {ordinal})"
    return result, failure


def replay(result, job=JOB, facts=FACTS, key=KEY):
    return v.replay(result, job, facts, binding_key=key)


def score(children, index=INDEX):
    return v.verify(JOB, FACTS, children, index, binding_key=KEY)


class Tracked(unittest.TestCase):
    def setUp(self):
        host._platform()
        self.fds = set(os.listdir("/proc/self/fd"))
        self.children = []
        self.scratch = []
        spawn = subprocess.Popen

        def launch(args, **kwargs):
            self.assertTrue(args == host._COMMAND and kwargs["env"] == {"LC_ALL": "C.UTF-8"})
            self.scratch.append(Path(kwargs["cwd"]))
            self.assertTrue(self.scratch[-1].parent == host._PACKET)
            child = spawn(args, **kwargs)
            self.children.append(child)
            return child

        self.enterContext(patch.object(subprocess, "Popen", side_effect=launch))

    def decision(self, job=JOB, facts=FACTS, *, batch="baseline"):
        result, failure = observed(job, facts)
        if result is None:
            self.fail(f"{batch} unavailable at {failure[0] if failure else 'unknown'}")
        self.assertTrue(not failure)
        return result

    def unavailable(self, stage, **kwargs):
        result, failure = observed(**kwargs)
        self.assertTrue(result is None)
        self.assertTrue(failure == [stage])

    def tearDown(self):
        self.check_cleanup()

    def check_cleanup(self):
        for child in self.children:
            self.assertTrue(child.returncode is not None and child.stdin.closed and child.stdout.closed)
            with self.assertRaises(ChildProcessError):
                os.waitpid(child.pid, os.WNOHANG)
        self.assertTrue(all(not d.exists() for d in self.scratch))
        self.assertTrue(self.fds == set(os.listdir("/proc/self/fd")))


class Scoring(Tracked):
    def test_two_real_batches_and_effect_free_replay(self):
        watching = False
        effects = []

        def audit(event, args):
            if not watching:
                return
            if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
                effects.append(event)
            if event in ("subprocess.Popen", "os.link", "os.rename", "os.mkdir", "os.remove"):
                effects.append(event)

        sys.addaudithook(audit)
        for batch, job, facts, index in (("first", JOB, FACTS, INDEX),
                                         ("second", OTHER, CHANGED, SECOND)):
            result = self.decision(job, facts, batch=batch)
            self.assertTrue(result.passed is True and result.index == index)
            self.assertTrue(all(c.passed is True for c in result.children))
            with (patch.object(host, "run") as produce, patch.object(v, "_project") as compose,
                  patch.object(host, "replay", wraps=host.replay) as rescore,
                  patch.object(host._verifier, "verify", wraps=host._verifier.verify) as verify,
                  patch.object(os, "write") as send):
                watching = True
                try:
                    self.assertTrue(replay(result, job, facts))
                finally:
                    watching = False
                self.assertFalse(effects)
                self.assertEqual((rescore.call_count, verify.call_count), (3, 3))
                self.assertFalse(any(m.called for m in (produce, compose, send)))
        self.assertEqual(len(self.children), 6)

    def test_real_earlier_quote_loses_to_later_correction(self):
        source = v.Source("D3", "city: Nice\nlater\ncity: Wien\n")
        job = JOB._replace(sources=(source, B, C))
        facts = dict(FACTS, D3=target("Wien", 23))
        result = self.decision(job, facts, batch="correction")
        self.assertTrue(result.passed is False and result.index is None and bool(result.binding))
        self.assertTrue([c.passed for c in result.children] == [False, True, True])
        wrong = result.children[0]
        self.assertTrue(json.loads(wrong.completion) == target("Nice", 6))
        _, check = host._verifier._load()
        self.assertTrue(check(source.document, facts["D3"], wrong.completion)
                        == (False, "fact/span mismatch"))
        self.assertFalse(replay(result, job, facts))
        self.assertTrue(v.verify(job, facts, result.children, None, binding_key=KEY) == result)
        self.assertTrue(v.verify(job, facts, result.children, INDEX, binding_key=KEY) is None)
        self.assertEqual(len(self.children), 3)

    def test_fault_in_projection_and_genuine_children(self):
        swapped = v.Index(3, 2, (v.City(ONE.quote, 1, (TWO.citations[0],)),
                                 v.City(TWO.quote, 2, (ONE.citations[0], TWO.citations[1]))))
        with patch.object(v, "_project", return_value=swapped):
            bad = self.decision(batch="swapped")
            good = score(bad.children)
            self.assertIsNotNone(good)
        self.assertTrue(all(c.passed for c in bad.children) and bad.index == swapped)
        self.assertTrue(good.passed is True and bad.passed is False and good.binding != bad.binding)
        self.assertTrue(replay(good))
        for index in (swapped, v.Index(2, 1, (TWO,)), INDEX._replace(distinct=1),
                      INDEX._replace(documents=2), v.Index(3, 2, (TWO, ONE)),
                      v.Index(3, 2, (ONE._replace(count=2), TWO)),
                      v.Index(3, 2, (ONE._replace(quote="Abo"), TWO)),
                      v.Index(3, 2, (ONE, TWO._replace(citations=TWO.citations[::-1]))),
                      v.Index(3, 2, (ONE, TWO._replace(citations=TWO.citations[:1] * 2))),
                      v.Index(3, 2, (ONE._replace(citations=(v.Citation("D1", 5, 8),)), TWO))):
            result = score(good.children, index)
            self.assertIsNotNone(result)
            self.assertTrue(result.passed is False and len(result.binding) == 64)
            self.assertFalse(replay(result._replace(passed=True)))
        self.assertEqual(len(self.children), 3)

    def test_direct_host_fallback(self):
        direct = dict(work_id="single", route="HIVE-429", version="1", document=A.document)
        result = host.run(direct, FACTS["D3"], binding_key=KEY)
        self.assertIsNotNone(result)
        self.assertTrue(host.replay(result, direct, FACTS["D3"], binding_key=KEY))
        self.assertEqual(len(self.children), 1)


class Contract(Tracked):
    def test_eight_records_at_aggregate_limit(self):
        sources = tuple(v.Source(f"S{i}", f"city: Town\n{i}".ljust(4096)) for i in range(8))
        facts = {s.source_id: target("Town", 6) for s in sources}
        result = self.decision(JOB._replace(sources=sources), facts, batch="limit")
        refs = tuple(v.Citation(f"S{i}", 6, 10) for i in range(8))
        self.assertTrue(result.passed and result.index == v.Index(8, 1, (v.City("Town", 8, refs),)))
        self.assertEqual(len(self.children), 8)

    def test_reject_before_launch(self):
        huge = tuple(s._replace(document=s.document + "🌿"*3000) for s in JOB.sources)
        for job in (None, tuple(JOB), tuple.__new__(v.Job, (*JOB, 1)),
                    JOB._replace(work_id="x/y"), JOB._replace(route="HIVE-428"),
                    JOB._replace(version=True), JOB._replace(policy="other"),
                    JOB._replace(sources=list(JOB.sources)), JOB._replace(sources=huge)):
            self.assertTrue(run(job) is None)
        for sources in ((), (A,), (A,)*9, (A, B, B), (tuple(A), B, C),
                        (A._replace(source_id="D2"), B, C), (A._replace(document=B.document), B, C),
                        (A._replace(source_id="d3"), B, C), (A._replace(document="\ud800"), B, C),
                        (A._replace(document="x"*4097), B, C)):
            self.assertTrue(run(JOB._replace(sources=sources)) is None)
        for facts in ({}, dict(FACTS, unexpected=True), dict(FACTS, D3=target("大阪", 8)),
                      dict(FACTS, D3=dict.fromkeys(FACTS["D3"])), dict(FACTS, D3=target("東京", True)),
                      dict(FACTS, D3=target("東", 8)), dict(FACTS, D3=target("open", 11))):
            self.assertTrue(run(facts=facts) is None)
        conflict = dict(status="conflict", spans=[target("東京", 8)["city"]["spans"][0],
                                                  target("open", 11)["city"]["spans"][0]])
        self.assertTrue(run(facts=dict(FACTS, D3=dict(FACTS["D3"], city=conflict))) is None)
        for key in (None, KEY[:31], bytearray(KEY)):
            self.assertTrue(v.run(JOB, FACTS, binding_key=key) is None)
        self.assertFalse(self.children)

    def test_strict_output_types_and_bounds(self):
        good = self.decision()
        for index in (None, tuple(INDEX), INDEX._replace(documents=True), INDEX._replace(distinct=2.0),
                      INDEX._replace(cities=[]), INDEX._replace(cities=()), INDEX._replace(cities=(ONE,)*9),
                      INDEX._replace(cities=(tuple(ONE), TWO)),
                      tuple.__new__(v.Index, (*INDEX, 123))):
            self.assertTrue(score(good.children, index) is None)
        for row in (ONE._replace(count=True), ONE._replace(quote="x"*129),
                    ONE._replace(citations=list(ONE.citations)), ONE._replace(citations=(("D1", 6, 9),)),
                    ONE._replace(citations=(v.Citation("D1", 6.0, 9),)),
                    ONE._replace(citations=(v.Citation("D1", False, 9),))):
            self.assertTrue(score(good.children, v.Index(3, 2, (row, TWO))) is None)
        large = v.Index(3, 4, tuple(ONE._replace(quote="💡"*127 + str(i)) for i in range(4)))
        self.assertTrue(score(good.children, large) is None)

    def test_exact_answer_without_bound_children_is_invalid(self):
        a, b, c = self.decision().children
        other = self.decision(OTHER, CHANGED, batch="changed")
        for children in (None, [], (), (a, b), (a, b, c, c), (a, b, a), (b, a, c),
                         (tuple(a), b, c), (a, other.children[2], c),
                         (a._replace(passed=1), b, c), (a._replace(passed=False), b, c),
                         (a._replace(binding=None), b, c), (a._replace(binding="0"*64), b, c),
                         (a._replace(completion=a.completion+" "), b, c),
                         (a._replace(completion="x"*50_001), b, c)):
            self.assertTrue(score(children) is None)
        self.assertEqual(len(self.children), 6)

    def test_changed_task_order_document_target_or_proof(self):
        good = self.decision()
        reordered = JOB._replace(sources=(B, A, C))
        fresh = self.decision(reordered, batch="reordered")
        self.assertTrue(fresh.index == good.index and fresh.passed)
        self.assertFalse(replay(good._replace(children=fresh.children), reordered))
        same_city = JOB._replace(sources=(A._replace(document=A.document + "."), B, C))
        equivalent = target("Åbo", 6)
        equivalent["city"]["spans"][0]["value"] = "Åbo "
        _, check = host._verifier._load()
        self.assertTrue(check(B.document, equivalent, good.children[1].completion)[0] is True)
        for job, facts in ((reordered, FACTS), (same_city, FACTS), (OTHER, CHANGED),
                           (JOB._replace(work_id="other"), FACTS), (JOB, dict(FACTS, D1=equivalent))):
            self.assertFalse(replay(good, job, facts))
        for result in (tuple(good), good._replace(binding=None), good._replace(binding="a"*64),
                       good._replace(index=SECOND), good._replace(passed=1), good._replace(passed=False)):
            self.assertFalse(replay(result))
        self.assertFalse(replay(good, key=secrets.token_bytes(32)))
        self.assertEqual(len(self.children), 6)


class Security(Tracked):
    def test_only_documents_sent_after_readiness(self):
        sent = []
        read, write = os.read, os.write

        def receive(fd, count):
            data = read(fd, count)
            if data == host._READY:
                sent.append(bytearray())
            return data

        def send(fd, data):
            self.assertEqual(len(sent), len(self.children))
            n = write(fd, data)
            sent[-1].extend(data[:n])
            return n

        with patch.object(os, "read", receive), patch.object(os, "write", send):
            self.assertTrue(self.decision().passed)
        self.assertTrue(sent == [s.document.encode() for s in JOB.sources])

    def test_cancel_during_second_handshake(self):
        cancel = threading.Event()
        read = os.read

        def receive(fd, count):
            data = read(fd, count)
            if data == host._READY and len(self.children) == 2:
                cancel.set()
            return data

        with patch.object(os, "read", receive):
            self.unavailable("host cancellation (source 2)", cancel=cancel)
        self.assertTrue(cancel.is_set())
        self.assertEqual([c.returncode for c in self.children], [0, -signal.SIGKILL])

    def check_producer_loss(self, ordinal):
        self.assertEqual(host._TIMEOUT, 4.0)
        read, produce = os.read, host._produce
        attempts = []
        stopped = False

        def track(document, cancel):
            attempts.append((document, time.monotonic()))
            return produce(document, cancel)

        def receive(fd, count):
            nonlocal stopped
            data = read(fd, count)
            if data == host._READY and len(self.children) == ordinal:
                child = self.children[ordinal-1]
                if fd == child.stdout.fileno() and not stopped:
                    child.send_signal(signal.SIGSTOP)
                    stopped = True
            return data

        with (patch.object(os, "read", receive),
              patch.object(host, "_produce", track),
              patch.object(v, "_project", wraps=v._project) as project):
            self.unavailable(f"host timeout (source {ordinal})")
        self.assertTrue(stopped)
        self.assertTrue([doc for doc, _ in attempts] == [s.document for s in JOB.sources[:ordinal]])
        self.assertGreaterEqual(time.monotonic() - attempts[-1][1], 4.0)
        self.assertTrue([c.returncode for c in self.children] == [0]*(ordinal-1) + [-signal.SIGKILL])
        self.assertFalse(project.called)
        self.check_cleanup()

        fresh = self.decision(OTHER, CHANGED, batch="independent")
        self.assertTrue(fresh.passed is True and fresh.index == SECOND)
        self.assertEqual(len(self.children), ordinal + len(OTHER.sources))

    def test_first_producer_timeout_and_independent_work(self):
        self.check_producer_loss(1)

    def test_second_producer_timeout_and_independent_work(self):
        self.check_producer_loss(2)

    def test_stop_before_launch_and_after_last_projection(self):
        exists = Path.exists
        stop = threading.Event()

        def requested(path, **kwargs):
            return (path == host._OVERSEER / "STOP" and stop.is_set()) or exists(path, **kwargs)

        project = v._project

        def finish(parts):
            stop.set()
            return project(parts)

        with patch.object(Path, "exists", requested):
            stop.set()
            self.assertTrue(run() is None)
            self.assertFalse(self.children)
            stop.clear()
            with patch.object(v, "_project", finish):
                self.assertTrue(run() is None)
        self.assertEqual(len(self.children), 3)

    def test_pins_unavailable_and_redaction(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            for name in ("_SELF", "_CATALOG", "_HOST", "_ADAPTER", "_SCORER"):
                with patch.object(v, name, "0"*64):
                    self.assertTrue(run() is None)
            with patch.object(host._verifier, "_load", side_effect=OSError("sensitive")):
                self.unavailable("plan")
            with patch.object(host, "run", side_effect=host.BoundaryError("sensitive")):
                self.unavailable("host (source 1)")
            with patch.object(host, "run", side_effect=OSError("timeout")):
                with self.assertRaises(self.failureException) as caught:
                    self.decision(batch="first")
                self.assertTrue(str(caught.exception) == "first unavailable at host (source 1)")
            self.assertFalse(self.children)
            with patch.object(host, "replay", return_value=False):
                self.unavailable("child evidence")
            with patch.object(host, "_exchange", side_effect=OSError("sensitive")):
                self.unavailable("host (source 1)")
        self.assertFalse(output.getvalue())
        self.assertEqual(len(self.children), 2)


if __name__ == "__main__":
    mode, = sys.argv[1:]
    case = {"test": Scoring, "contract": Contract, "security": Security}[mode]
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    unittest.main(argv=[sys.argv[0], case.__name__], testRunner=runner)
