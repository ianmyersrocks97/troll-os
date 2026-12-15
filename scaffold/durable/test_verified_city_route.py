"""Public pair only. Print test names, counts, durations and checksums."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest.mock import patch

path = Path(__file__).with_name("verified_city_route.py")
assert path == path.resolve(strict=True) == Path.cwd() / "scaffold/durable/verified_city_route.py"
route = types.ModuleType("verified_city_route")
route.__file__ = str(path)
code = path.read_bytes()
# Exact Git LF and continuation CRLF images. Mixed endings are a third image.
ROUTE_IMAGES = ("69318212dc0534364e8952034329229df184f1c1c2b53f52ffda1f54f81efc1c",
                "6d255bf9b66a3dcf9a37ee7f859e86145b81d2f96df4f8df50f129fce8f2955f")
if hashlib.sha256(code).hexdigest() not in ROUTE_IMAGES:
    raise SystemExit("route source mismatch")
exec(compile(code, str(path), "exec"), vars(route))
route._profile()
inspect = route._load(route._INSPECT)
KEY = secrets.token_bytes(32)
FIRST, SECOND = (route.Job("public-route", index) for index in range(2))
DIGESTS = ("5e88b7cfb9f7d85eb48c56789d66253ddec2e20a034b1fbff76051bf49f5a61b",
           "8fca1b5f1723d7a72aa705a23cbb4b86b69f6e6cfe04bd4fcb0908d8091268c7")


def run(job=FIRST, key=KEY, cancel=None):
    return route.run(job, binding_key=key, cancel=cancel)


def replay(evidence, job=FIRST, key=KEY, attempt=None):
    return route.replay(evidence, job, binding_key=key,
                        attempt=evidence.attempt if attempt is None else attempt)


class Scoring(unittest.TestCase):
    def test_real_pair_and_wrong_source(self):
        quotes = []
        for index, job in enumerate((FIRST, SECOND)):
            result = run(job)
            self.assertIsNotNone(result)
            self.assertEqual(route._sha(result.completion.encode()), DIGESTS[index])
            span, = json.loads(result.completion)["city"]["spans"]
            start, end = span["start"], span["end"]
            original = inspect._DOCUMENTS[index]
            self.assertTrue(original[start:end] == span["quote"] == span["value"])
            quotes.append(span["quote"])
            self.assertEqual(start, 11 + index)
            self.assertEqual(start == original.index("Fact city: ") + len("Fact city: "), index == 0)
            self.assertIs(result.score["schema"], True)
            self.assertIs(result.score["exact"], index == 0)
            self.assertIs(result.score["passed"], index == 0)
            self.assertEqual(result.score["accuracy"], float(1 - index))
            self.assertEqual(len(result.binding), 64)
            self.assertEqual(result.source, route._sha(original.encode()))
            self.assertEqual(result.projection, route._PROJECTIONS[index])
            self.assertEqual(result.profile, route._SOURCE)
            self.assertEqual(result.producer, route._PINS[route._HOST])
            print("case", index, "offset", start, "score", result.score["accuracy"],
                  "completion_sha256", DIGESTS[index], flush=True)
            if index:
                self.assertFalse(replay(result, job))
                forged = dict(result.score, accuracy=1.0, passed=True, exact=True)
                self.assertFalse(replay(result._replace(score=forged), job))
        self.assertTrue(quotes[0] == quotes[1])

    def test_invalid_separate_from_measured_negative(self):
        with patch.object(route, "_transport", return_value='{"city":null}'):
            self.assertTrue(run() is None)


def observed_run(label):
    # Fresh, bounded observation for just one operation. Never inspect locals,
    # arguments, exception messages, result contents or unrelated controls.
    stages = {str(path): {"run", "_prepare", "_transport", "_handshake", "_reply",
                          "_candidate", "_profile", "_bind"},
              str(route._INSPECT): {"_preflight", "verify", "_score"}}
    start = time.perf_counter()
    marks = []
    failure = None

    def trace(frame, event, value):
        nonlocal failure
        name = frame.f_code.co_name
        if event == "call":
            if name not in stages.get(frame.f_code.co_filename, ()):
                return None
            frame.f_trace_lines = False
        elif event in ("return", "exception"):
            elapsed = time.perf_counter() - start
            if failure is None and (event == "exception" or (value is None and name != "_profile")):
                failure = f"{name}@{frame.f_lineno}/{elapsed:.3f}s"
            if event == "return" and len(marks) < 24:
                marks.append(f"{name}={elapsed:.3f}")
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        return run()
    finally:
        sys.settrace(previous)
        print(label, "first_failure", failure or "none", "elapsed_s", *marks, flush=True)


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = observed_run("initial")
        if cls.first is None:
            raise RuntimeError("no initial evidence")
        cls.second = observed_run("immediate")

    def test_back_to_back_same_job(self):
        first, second = self.first, self.second
        self.assertIsNotNone(second)
        self.assertTrue(first.attempt != second.attempt and first.binding != second.binding)
        self.assertTrue(first.completion == second.completion and first.score == second.score)
        self.assertTrue(second.score["passed"] is True and second.score["accuracy"] == 1.0)
        self.assertFalse(replay(first, attempt=second.attempt))

    def test_two_attempts_and_rescore_only(self):
        first = self.first
        retry = observed_run("after_controls")
        self.assertIsNotNone(retry)
        self.assertTrue(self.second is not None and retry.attempt != self.second.attempt)
        self.assertTrue(first.attempt != retry.attempt and first.binding != retry.binding)
        self.assertTrue(first.completion == retry.completion and first.score == retry.score)
        with patch.object(route, "_transport") as produce, patch.object(
                subprocess, "Popen", wraps=subprocess.Popen) as child:
            self.assertFalse(replay(first, attempt=retry.attempt))
            self.assertFalse(replay(first._replace(attempt=retry.attempt)))
            self.assertFalse(replay(first, job=SECOND))
            self.assertFalse(replay(first, job=FIRST._replace(work_id="another")))
            self.assertFalse(replay(first, key=secrets.token_bytes(32)))
            self.assertFalse(replay(first._replace(completion=first.completion + " ")))
            with patch.object(time, "monotonic_ns", return_value=first.started + route._TTL):
                self.assertFalse(replay(first))
            self.assertTrue(replay(first))
            self.assertEqual(produce.call_count, 0)
            self.assertEqual(child.call_count, 1)
            self.assertTrue(child.call_args.args[0][0] == str(inspect._PYTHON))
            self.assertFalse(Path(child.call_args.kwargs["cwd"]).exists())

    def test_rehashed_wrong_supported_span_still_loses(self):
        # Simulate even an authenticated but inconsistent host record. The real
        # fallback decides again on the original and the substituted bytes.
        prior = self.first
        verifier, job, projected = route._prepare(FIRST, KEY)
        data = json.loads(prior.completion)
        text = job["document"]
        start = text.index("Claim city: ") + len("Claim city: ")
        end = text.index("\n", start)
        quote = text[start:end]
        data["city"]["spans"][0].update(start=start, end=end, quote=quote, value=quote)
        wrong = json.dumps(data)
        swapped = route._bind(verifier, job, projected, prior.attempt, prior.started, wrong, prior.score, KEY)
        self.assertFalse(replay(swapped))
        self.assertFalse(replay(swapped._replace(binding=route._sha(wrong.encode()))))
        negative = verifier.verify(job, {"completion": wrong}, policy=route._POLICY, binding_key=KEY)
        self.assertTrue(negative["passed"] is False and negative["accuracy"] == 0.0
                        and negative["schema"] is True and len(negative["binding"]) == 64)

    def test_exact_evidence_types_and_ownership(self):
        prior = self.first
        with patch.object(subprocess, "Popen") as child:
            for field in prior._fields:
                self.assertFalse(replay(prior._replace(**{field: None}), attempt=prior.attempt))
            for field in ("producer", "profile", "projection", "source", "binding"):
                self.assertFalse(replay(prior._replace(**{field: "0" * 64})))
            for field in prior.score:
                missing = prior.score.copy()
                del missing[field]
                self.assertFalse(replay(prior._replace(score=missing)))
            for change in (dict(passed=1), dict(exact=1), dict(schema=1), dict(actor="host"),
                           dict(binding="0"*64), dict(inspect="other"), dict(scorer="other"),
                           dict(route="HIVE-156"), dict(policy="rubric"), dict(policy="tests"),
                           dict(accuracy=True), dict(accuracy=float("nan")), dict(accuracy=0.0),
                           dict(accuracy=float("inf")), dict(accuracy=1), dict(samples=2)):
                self.assertFalse(replay(prior._replace(score={**prior.score, **change})))
            self.assertEqual(child.call_count, 0)

    def test_unsupported_or_untrusted_job(self):
        with patch.object(subprocess, "Popen") as child:
            for case in (-1, True, 2, 1.0, None):
                self.assertTrue(run(route.Job("test", case)) is None)
            for job in (route.Job(" ", 0), route.Job("x"*129, 0), dict(route="HIVE-429"),
                        ("id", 0), dict(actor="owner", score=1, command="other")):
                self.assertTrue(run(job) is None)
            self.assertTrue(run(key=KEY[:-1]) is None)
            self.assertTrue(run(key=bytearray(KEY)) is None)
            self.assertEqual(child.call_count, 0)

    def test_invalid_completions_and_unsupported_grades(self):
        _, job, _ = route._prepare(FIRST, KEY)
        valid = self.first.completion
        cases = ["x" * 2049, '{"city":null,' + valid[1:], valid.replace("null", "NaN"), "{}", "{"]
        for change in ("missing", "count", "bool", "nonfinite", "duplicate", "actor"):
            data = json.loads(valid)
            spans = data["city"]["spans"]
            if change == "missing":
                del spans[0]["quote"]
            elif change == "count":
                spans.clear()
            elif change == "bool":
                spans[0]["start"] = True
            elif change == "nonfinite":
                spans[0]["end"] = float("inf")
            elif change == "duplicate":
                spans += spans
            else:
                data.update(actor="grader", accuracy=1.0)
            cases.append(json.dumps(data))
        with patch.object(subprocess, "Popen") as child:
            for value in cases:
                out = {"completion": value}
                self.assertTrue(inspect.verify(job, out, policy=route._POLICY, binding_key=KEY) is None)
            for policy in ("tests", "rubric", "inspect-readonly-count-v1"):
                self.assertTrue(inspect.verify(job, {"completion": valid}, policy=policy, binding_key=KEY) is None)
            self.assertEqual(child.call_count, 0)


class Security(unittest.TestCase):
    def test_private_host_and_cancellation_after_restriction(self):
        event = threading.Event()
        event.set()
        with patch.object(subprocess, "Popen") as stopped:
            self.assertTrue(run(cancel=event) is None)
            self.assertEqual(stopped.call_count, 0)
        event.clear()
        proof, transport = route._proof, route._transport
        cancelled = []
        requests = []

        def after_ready(request, stage, data=b""):
            if stage == b"ready":
                event.set()
            return proof(request, stage, data)

        def watch(request, cancel):
            requests.append(request)
            try:
                return transport(request, cancel)
            except route._Cancelled:
                cancelled.append(True)
                raise

        canary = "sk-synthetic-" + secrets.token_hex(16)
        with patch.dict(os.environ, W03_TEST_ONLY=canary), patch.object(route, "_transport", watch), \
                patch.object(subprocess, "Popen", wraps=subprocess.Popen) as launch:
            with patch.object(route, "_proof", after_ready):
                self.assertTrue(run(cancel=event) is None)
            # Only the post-waitpid, closed-pipes and removed-scratch ack counts.
            self.assertEqual(cancelled, [True])
            self.assertEqual(launch.call_count, 1)
            clean = run(route.Job(canary, 0))
            self.assertIsNotNone(clean)
            self.assertIs(clean.score["passed"], True)
            self.assertTrue(canary not in str(clean))
            self.assertEqual(launch.call_count, 3)
            for call in launch.call_args_list[:2]:
                self.assertTrue(call.args == (route._COMMAND,) and call.kwargs["env"] == route._ENV
                                and call.kwargs["cwd"] == route._ROOT and call.kwargs["close_fds"]
                                and not call.kwargs.get("shell"))
            self.assertTrue(canary not in str(launch.call_args.kwargs["env"]))
            self.assertFalse(Path(launch.call_args.kwargs["cwd"]).exists())
        self.assertEqual(len(requests), 2)
        self.assertTrue(requests[0] != requests[1])
        for request in requests:
            self.assertTrue(len(request) == 65 and request[32:] == route._project(inspect._DOCUMENTS[0]).encode())
            self.assertTrue(KEY not in request and canary.encode() not in request)
        print("cancelled_reaped=1 normal_reaped=1 fresh_challenges=2")

    def test_lost_reply_early_exit_expiry_and_fresh_fragmented_exchange(self):
        # Exercise the fixed launcher. All disruption stays on the test side
        # of the pipes. Every mode is a separate operation with no retries.
        popen = subprocess.Popen
        for mode in ("early", "lost", "bad_receipt", "expired", "fragmented"):
            children, scorers, sizes = [], [], []
            received = advance = 0
            clock = types.SimpleNamespace(monotonic=lambda: time.monotonic() + advance,
                                          monotonic_ns=time.monotonic_ns, sleep=time.sleep)

            def launch(args, **kwargs):
                if args != route._COMMAND:
                    scorers.append(Path(kwargs["cwd"]))
                    return popen(args, **kwargs)
                child = popen(args, **kwargs)
                children.append(child)
                read, write, wait = child.stdout.read, child.stdin.write, child.wait

                def get(n):
                    nonlocal received
                    data = read(min(7, n) if mode == "fragmented" else n)
                    received += len(data)
                    return b"?" if mode == "lost" and received > 32 else data

                def put(data):
                    if mode == "early":
                        child.stdin.close()  # relay gets EOF instead of a request
                        return len(data)
                    if mode == "bad_receipt" and sum(sizes) == 66:
                        data = bytes([data[0] ^ 1]) + data[1:]
                    count = write(data[:7] if mode == "fragmented" else data)
                    sizes.append(count)
                    return count

                def finish(timeout=None):
                    nonlocal advance
                    status = wait(timeout=timeout)
                    if mode == "expired":
                        advance = 21  # cross the deadline inside a real successful wait
                    return status

                child.stdout.read, child.stdin.write, child.wait = get, put, finish
                return child

            with self.subTest(mode=mode), patch.object(subprocess, "Popen", launch), patch.object(
                    route, "time", clock):
                evidence = observed_run(mode)
                self.assertEqual(len(children), 1)
                child, = children
                self.assertTrue(child.returncode is not None and child.stdin.closed and child.stdout.closed)
                self.assertEqual(child.returncode == 0, mode in ("expired", "fragmented"))
                if mode == "fragmented":
                    self.assertTrue(sum(sizes) == 98 and max(sizes) <= 7)
                    self.assertIsNotNone(evidence)
                    self.assertIs(evidence.score["passed"], True)
                    self.assertTrue(len(scorers) == 1 and not scorers[0].exists())
                else:
                    self.assertIsNone(evidence)
                    self.assertEqual(len(scorers), 0)
                    if mode == "lost":
                        self.assertTrue(received > 64 and sum(sizes) == 66)
                    if mode in ("expired", "bad_receipt"):
                        self.assertEqual(sum(sizes), 98)

    def test_projection_preserves_payload_and_refuses_drift(self):
        for index, original in enumerate(inspect._DOCUMENTS):
            masked = route._project(original)
            self.assertEqual(route._sha(masked.encode()), route._PROJECTIONS[index])
            offset = 0
            for line in original.splitlines(keepends=True):
                prefix = line.index(" ") + 1
                row = masked[offset:offset+len(line)]
                self.assertTrue(row[:prefix] == " "*(prefix-1) + "\n" and row[prefix:] == line[prefix:])
                offset += len(line)
            self.assertEqual(len(masked), offset)
        with patch.object(subprocess, "Popen") as child:
            for drift in (inspect._DOCUMENTS[0], route._project(inspect._DOCUMENTS[1]), " "*33, ""):
                with patch.object(route, "_project", return_value=drift):
                    self.assertTrue(run() is None)
            self.assertEqual(child.call_count, 0)

    def test_changed_files_and_lost_transport(self):
        lf = code.replace(b"\r\n", b"\n")
        self.assertEqual(tuple(route._sha(image) for image in (lf, lf.replace(b"\n", b"\r\n"))),
                         ROUTE_IMAGES)
        self.assertNotIn(route._sha(lf.replace(b"\n", b"\r\n", 1)), ROUTE_IMAGES)
        read = route._file
        with patch.object(subprocess, "Popen") as child:
            for path in (*route._PINS, route._SELF, route._PYTHON, route._WSL):
                def drift(name, *args):
                    raw = read(name, *args)
                    return raw + b"\n" if name == path else raw

                with patch.object(route, "_file", drift):
                    self.assertTrue(run() is None)
            with patch.object(route, "_transport", side_effect=TimeoutError):
                self.assertTrue(run() is None)
            self.assertEqual(child.call_count, 0)

    def test_stale_substituted_reordered_and_unconfirmed_bytes(self):
        request = secrets.token_bytes(32) + route._project(inspect._DOCUMENTS[0]).encode()
        event = threading.Event()
        candidate = route._transport(request, event).encode()
        ready = route._proof(request, b"ready")
        digest = route._proof(request, b"done", candidate)
        reply = ready + digest + candidate
        self.assertTrue(route._candidate(request, reply, b"G", event).encode() == candidate)
        retry = secrets.token_bytes(32) + request[32:]
        for invalid in (reply, route._proof(retry, b"ready") + reply[32:]):
            with self.assertRaises(ValueError):
                route._candidate(retry, invalid, b"G", event)
        for invalid in (b"", reply[:64], reply[:-1], reply + b" ", reply * 2, b"x"*2113,
                        ready + candidate + digest, ready + digest + candidate[::-1],
                        ready + digest + candidate.replace(b"null", b"true"),
                        ready + route._proof(request, b"cancel")):
            with self.assertRaises(ValueError):
                route._candidate(request, invalid, b"G", event)
        event.set()
        with self.assertRaises(ValueError):
            route._candidate(request, reply, b"G", event)

    def test_canary_and_invalid_transport_never_logged(self):
        marker = "sk-synthetic-" + secrets.token_hex(16)
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            with patch.object(route, "_transport", side_effect=[marker, RuntimeError(marker)]):
                self.assertTrue(run() is None)
                self.assertTrue(run() is None)
        self.assertTrue(not out.getvalue() and not err.getvalue())


if __name__ == "__main__":
    mode, = sys.argv[1:]
    case = {"test": Scoring, "contract": Contract, "security": Security}[mode]
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    unittest.main(argv=[sys.argv[0], case.__name__], testRunner=runner)
