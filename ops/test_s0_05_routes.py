"""Synthetic dev projections and the one pinned public aggregate. Run with python -IB."""
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))
import check_s0_05_routes as audit

INC, ALT = "openai/openai/gpt-oss-20b", "openai/nanbeige4.3-3b"
DEFAULT, DIRECT = "hive-default", "local-second"
START = "2026-12-13T00:00:00+00:00"
T = datetime.fromisoformat(START).timestamp()
PUBLIC = HERE.parent / "ledger/overseer/packets/S0-05/a1/s9-public-route-evidence.json"


def encode(obj):
    return json.dumps(obj).encode()


class Fixture:
    def __init__(self, suite="hive_sql", route=DEFAULT, fault=5, prefix=5):
        n = 16 if suite == "hive_sql" else 14
        ids = tuple((i, f"hook-{i}") for i in range(n))
        self.host = audit.Expected("synthetic", suite, route, fault, ids, "binary",
                                   "primary", "secondary", ("", "", ""))
        self.result = dict(work_id="HX-S0-05", run_id="synthetic", suite=suite, split="dev",
                           requested_route=route, limited_diagnostic=False,
                           comparison_parameters=dict(temperature=0, seed=412, reasoning_effort="low",
                                                      nanbeige_server_thinking="off", concurrency=1),
                           started_at=START, wall_seconds=20.0, failure=None, hook_errors=[],
                           serving_models={}, samples=n, accuracy=11/n, accuracy_null_reason=None,
                           logs=[dict(status="success", samples=n,
                                      metrics=dict(total_samples=n, completed_samples=n))],
                           fault=None, restore=None, post_fault_samples=0,
                           incumbent_state_identical=True, gpu_minutes=0.0, vram_peak_bytes=None,
                           ttft_seconds=None, decode_tokens_per_second=None)
        if fault is not None:
            self.result.update(fault=dict(at=T+fault+0.5, after_samples=fault, attempted=True, exit=0),
                               restore=dict(exit=0), post_fault_samples=n-fault)
        self.events, self.rows, parsed = [], [], []
        for i, hook in ids:
            after = fault is not None and i >= fault
            model, base, deployment = ((INC, "http://127.0.0.1:1234/v1", "primary") if i < prefix
                                       else (ALT, "http://127.0.0.1:8080/v1", "secondary"))
            counts = self.result["serving_models"]
            counts[model] = counts.get(model, 0) + 1
            header = dict(sample_id=hook, status=200, backend_model=model, backend_api_base=base,
                          deployment_id=deployment, after_fault=after, received_at=T+i+1)
            self.events.append(header)
            scores = {"binary": "C" if i < 11 else "I"}
            self.rows.append(dict(id=i, sample_id=hook, served_by=model, response_alias=route,
                                  backend_api_base=base, input_tokens=12, output_tokens=0,
                                  elapsed_seconds=0.25, after_fault=after, scores=scores, error_type=None))
            parsed.append(audit.InspectSample(i, hook, route, header.copy(), scores.copy(), None))
        self.log = audit.Inspect("synthetic", suite, "dev", "openai/"+route, "success", tuple(parsed))

    def streams(self):
        return (b"\n".join(map(encode, self.events)) + b"\n",
                b"\n".join(map(encode, self.rows)) + b"\n", encode(self.result))

    def verify(self, streams=None):
        # Rebind even the negative fixtures so semantic failures get past the digest check.
        streams = self.streams() if streams is None else streams
        bound = replace(self.host, digests=tuple(sha256(b).hexdigest() for b in streams))
        return audit.check(bound, self.log, *streams)


class Tests(unittest.TestCase):
    def test_switch_and_retries(self):
        f = Fixture()
        f.events.insert(5, dict(f.events[5], status=503, backend_api_base=None,
                                deployment_id=None, backend_model=None, received_at=T+5.75))
        f.rows[4]["input_tokens"] = None
        summary = f.verify()
        self.assertEqual(summary["served_by"], {INC: 5, ALT: 11})
        self.assertEqual(summary["post_fault_samples"], 11)
        self.assertEqual(summary["requested_route"], DEFAULT)
        self.assertEqual(summary["retries"], {503: 1})
        self.assertEqual(summary["missing_sample_metrics"], {"input_tokens": 1})
        self.assertIsNone(summary["vram_peak_bytes"])
        self.assertEqual(summary["gpu_minutes"], 0)
        self.assertIsNone(summary["ttft_seconds"])

    def test_baselines(self):
        for suite, route, prefix, counts in (
                ("hive_sql", DEFAULT, 13, {INC: 13, ALT: 3}),
                ("hive_extract", DEFAULT, 14, {INC: 14}),
                ("hive_extract", DIRECT, 0, {ALT: 14}),
                ("hive_sql", DIRECT, 0, {ALT: 16})):
            summary = Fixture(suite, route, None, prefix).verify()
            self.assertEqual((summary["suite"], summary["requested_route"], summary["served_by"],
                              summary["post_fault_samples"]), (suite, route, counts, 0))

    def test_public_aggregates(self):
        with PUBLIC.open("rb") as source:
            raw = source.read(65537)
        history = audit.historical(raw)
        self.assertEqual((history["status"], history["new_execution"]), ("BLOCKED", "NOT_RUN"))
        rows = history["observations"]
        self.assertEqual([(x["suite"], x["kind"], x["requested_route"], x["served_by"],
                           x["accuracy"]) for x in rows], [
            ("hive_sql", "mixed", DEFAULT, {INC: 13, ALT: 3}, 1.0),
            ("hive_sql", "direct", DIRECT, {ALT: 16}, 11/16),
            ("hive_extract", "incumbent", DEFAULT, {INC: 14}, 0.0),
            ("hive_extract", "direct", DIRECT, {ALT: 14}, 0.0),
            ("hive_sql", "reported fault", DEFAULT, {INC: 5, ALT: 11}, 11/16),
            ("hive_sql", "metadata rerun", DIRECT, {ALT: 16}, 11/16)])
        self.assertTrue(all(x["per_sample_verdict"] is None for x in rows))
        self.assertRaises(ValueError, audit.historical, raw.replace(b'"correct": 16', b'"correct": 15'))
        for x in rows:
            print(x["run_id"], x["requested_route"], x["served_by"], x["accuracy"],
                  "per-sample unknown")


class Contract(unittest.TestCase):
    def test_late_incumbent_despite_intact_totals(self):
        f = Fixture()
        # Exchange the first and last serving identities in all three streams.
        for key in ("backend_model", "backend_api_base", "deployment_id"):
            a, b = f.events[0], f.events[-1]
            a[key], b[key] = b[key], a[key]
        for i in (0, -1):
            e = f.events[i]
            f.rows[i].update(served_by=e["backend_model"], backend_api_base=e["backend_api_base"])
            f.log.samples[i].gateway_backend.update(e)
        self.assertEqual(f.result["serving_models"], {INC: 5, ALT: 11})
        self.assertRaisesRegex(ValueError, "wrong serving route", f.verify)
        # Also leave the prefix untouched, with the producer reporting the late return.
        f = Fixture()
        f.events[-1].update({k: f.events[0][k] for k in ("backend_model", "backend_api_base", "deployment_id")})
        f.log.samples[-1].gateway_backend.update(f.events[-1])
        f.rows[-1].update(served_by=INC, backend_api_base=f.events[0]["backend_api_base"])
        f.result["serving_models"] = {INC: 6, ALT: 10}
        self.assertRaisesRegex(ValueError, "wrong serving route", f.verify)

    def test_join_and_attempts(self):
        for mutate in (
            lambda f: f.events.insert(7, f.events[7].copy()),
            lambda f: f.events.append(f.events[-1].copy()),
            lambda f: f.events[3].update(status=429),
            lambda f: f.events.insert(2, dict(f.events[2], status=201)),
            lambda f: f.events.insert(2, dict(f.events[2], status=503, deployment_id=None)),
            lambda f: f.events[4].update(received_at=T+5.6),
            lambda f: f.events[5].update(after_fault=False),
            lambda f: f.events.pop(5),
            lambda f: f.rows.pop(),
            lambda f: f.rows.reverse(),
            lambda f: f.rows[3].update(id=2),
            lambda f: f.rows[3].update(sample_id="hook-2"),
            lambda f: f.events[8].update(sample_id="hook-9"),
            lambda f: f.rows[9].update(response_alias=DIRECT),
            lambda f: f.rows[9].update(served_by=INC),
            lambda f: f.rows[9].update(error_type="Timeout"),
            lambda f: f.rows[8].update(after_fault=False),
            lambda f: f.log.samples[8].gateway_backend.update(deployment_id="primary"),
            lambda f: f.log.samples[8].scores.update(binary="I"),
            lambda f: f.log.samples[8].gateway_backend.clear(),
        ):
            f = Fixture()
            mutate(f)
            with self.subTest(line=mutate.__code__.co_firstlineno):
                self.assertRaises(ValueError, f.verify)

    def test_host_and_inspect(self):
        f = Fixture()
        for changes in (dict(run_id="other"), dict(suite="hive_extract"), dict(status="error"),
                        dict(model="openai/local-second"), dict(split="holdout"),
                        dict(samples=f.log.samples[:-1]), dict(samples=f.log.samples[::-1])):
            altered = Fixture()
            altered.log = replace(f.log, **changes)
            self.assertRaises(ValueError, altered.verify)
        for key, value in (("id", 10), ("sample_id", "hook-6"), ("model", DIRECT),
                           ("error_type", "Timeout")):
            altered = Fixture()
            first = replace(f.log.samples[0], **{key: value})
            altered.log = replace(f.log, samples=(first,) + f.log.samples[1:])
            self.assertRaises(ValueError, altered.verify)
        for changes in (dict(ids=f.host.ids[::-1]), dict(ids=(f.host.ids[1],)+f.host.ids[1:]),
                        dict(ids=((0, "hook-1"),)+f.host.ids[1:]), dict(fault_after=None),
                        dict(fault_after=6), dict(alternate_deployment="primary"),
                        dict(incumbent_deployment="other")):
            altered = Fixture()
            altered.host = replace(f.host, **changes)
            self.assertRaises(ValueError, altered.verify)
        self.assertRaisesRegex(ValueError, "run binding", audit.check, f.host, f.log, *f.streams())

    def test_boundaries_and_completion(self):
        for args in (dict(fault=0, prefix=0), dict(fault=16, prefix=16), dict(prefix=16),
                     dict(route=DIRECT), dict(suite="hive_extract"), dict(fault=None, route=DIRECT)):
            self.assertRaises(ValueError, Fixture(**args).verify)
        for change in (dict(work_id="HX-S0-03"), dict(run_id="other"), dict(requested_route=DIRECT),
                       dict(suite="hive_extract"), dict(split="holdout"), dict(limited_diagnostic=True),
                       dict(failure="Failure"), dict(hook_errors=["FaultCommandFailed"]),
                       dict(samples=15), dict(accuracy=1.0), dict(serving_models={ALT: 16}),
                       dict(fault=None), dict(restore=None), dict(restore={"exit": 1}),
                       dict(incumbent_state_identical=False), dict(post_fault_samples=10), dict(logs=[])):
            f = Fixture()
            f.result.update(change)
            self.assertRaises(ValueError, f.verify)
        for change in (dict(exit=1), dict(attempted=False), dict(after_samples=4), dict(at=T+11)):
            f = Fixture()
            f.result["fault"].update(change)
            self.assertRaises(ValueError, f.verify)
        for change in (dict(status="error"), dict(samples=15), dict(metrics=None),
                       dict(metrics={"total_samples": 16, "completed_samples": 15})):
            f = Fixture()
            f.result["logs"][0].update(change)
            self.assertRaises(ValueError, f.verify)


class Security(unittest.TestCase):
    def test_deployment_conflicts_in_all_streams(self):
        for changes in (dict(deployment_id="primary"), dict(deployment_id=None),
                        dict(backend_model=DEFAULT), dict(backend_model=INC),
                        dict(backend_api_base="http://127.0.0.1:1234/v1"),
                        dict(backend_api_base="https://unapproved.invalid")):
            f = Fixture()
            f.events[6].update(changes)
            f.log.samples[6].gateway_backend.update(changes)
            f.rows[6].update(served_by=f.events[6]["backend_model"],
                             backend_api_base=f.events[6]["backend_api_base"])
            self.assertRaisesRegex(ValueError, "deployment binding", f.verify)

    def test_score_and_time(self):
        for value in (True, "unknown", 2, None):
            f = Fixture()
            f.rows[0]["scores"]["binary"] = value
            f.log.samples[0].scores["binary"] = value
            self.assertRaisesRegex(ValueError, "score", f.verify)
        for stamp in ("2026-12-13+00:00", "bad-time", "2026-12-13T00:00:10+00:00"):
            f = Fixture()
            f.result.update(started_at=stamp)
            self.assertRaises(ValueError, f.verify)
        f = Fixture(route=DIRECT, fault=None, prefix=0)
        f.events.insert(0, dict(Fixture().events[0], status=503))
        self.assertRaisesRegex(ValueError, "unexpected direct backend", f.verify)

    def test_strict_types(self):
        for mutate in (
            lambda f: f.result.update(limited_diagnostic=0),
            lambda f: f.result.update(gpu_minutes=False),
            lambda f: f.result.update(vram_peak_bytes=-1),
            lambda f: f.result.update(wall_seconds=float("inf")),
            lambda f: f.result.update(ttft_seconds=0.0),
            lambda f: f.result["comparison_parameters"].update(concurrency=True),
            lambda f: f.result["fault"].update(exit=False),
            lambda f: f.result["restore"].update(exit=False),
            lambda f: f.result["serving_models"].update({INC: 5.0}),
            lambda f: f.rows[0].update(id=False),
            lambda f: f.rows[0].update(output_tokens=True),
            lambda f: f.rows[0].update(elapsed_seconds=float("nan")),
            lambda f: f.rows[0].update(after_fault=0),
            lambda f: f.events[0].update(status=200.0),
            lambda f: f.log.samples[0].gateway_backend.update(after_fault=0),
            lambda f: f.result["restore"].update(argv=[]),
            lambda f: f.rows[1].update(prompt="private-canary"),
            lambda f: f.result["logs"][0].update(location="../private-canary"),
        ):
            f = Fixture()
            mutate(f)
            with self.subTest(line=mutate.__code__.co_firstlineno), self.assertRaises(ValueError) as err:
                f.verify()
            self.assertNotIn("private-canary", str(err.exception))

    def test_malformed(self):
        f = Fixture()
        h, s, r = f.streams()
        for streams in (
            (h, s, r.replace(b'"restore": {', b'"restore": {"exit": 1,')),
            (h, s.replace(b'"id": 0', b'"id": 0, "id": 0'), r),
            (h.replace(b'200', b'1e9999', 1), s, r),
            (b"\xff"+h, s, r), (h+b"\n", s, r), (h, s, b"["*2000),
            (h, s, r+b" "*65536), (h, b"{}\n"*17, r), (h, s, b"null"),
            (h, s, b"../private-canary"), (h, s, b""),
        ):
            self.assertRaises(ValueError, f.verify, streams)


if __name__ == "__main__":
    groups = {"test": Tests, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in groups:
        raise SystemExit("choose test, contract or security")
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    unittest.main(argv=[sys.argv[0], groups[sys.argv[1]].__name__], testRunner=runner)
