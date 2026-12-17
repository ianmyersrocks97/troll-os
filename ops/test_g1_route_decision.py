"""Exercise real HIVE policy only. Positive admission here is synthetic. No transport."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import g1_route_decision as route

# Real fixture identity in receipts/g1-notes-proof.json, inert policy inputs.
JOB = "wo-5624aa9a4b9cb361"
RID = "c68b390ee21734e8efcc6c6ec7466fb01929416378ee39b4bf061c437fee4c1e"
ARG = dict(name="nanbeige", job=JOB, request_id=RID, token_count=2048, endpoint="http://127.0.0.1:4010/v1")


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")


class RouteDecision(unittest.TestCase):
    def test_policy_and_deterministic_replay(self):
        blocked = route.decide(**ARG)
        self.assertFalse(blocked["permitted"])
        self.assertEqual(blocked["decision"]["outcome"], "BLOCKED")
        self.assertEqual(blocked["decision"]["evidence"], [])
        allowed = route.decide(**ARG, admitted=True)
        self.assertTrue(allowed["permitted"])
        self.assertEqual(allowed["alias"], "g1-nanbeige-cpu")
        self.assertEqual(allowed, route.decide(**ARG, admitted=True))
        self.assertNotEqual(blocked["decision_sha256"], allowed["decision_sha256"])
        for row in (blocked, allowed):
            evidence = row["decision"]
            self.assertEqual(row["decision_sha256"], sha256(canonical(evidence)).hexdigest())
            self.assertEqual(evidence["kind"], "MODEL_ROUTE")
            self.assertEqual(evidence["policy_version"], 1)
            self.assertEqual(evidence["schema_version"], "hive-decision-gateway-v1")
            binding = {k:row[k] for k in ("alias", "job", "endpoint", "policy_sha256", "request_id", "token_count")}
            self.assertEqual(row["binding"], sha256(canonical(binding)).hexdigest())
            request = dict(kind="MODEL_ROUTE", payload=dict(task_id=JOB, candidates=["g1-nanbeige-cpu"],
                           input_digest=row["binding"], requested_tokens=2048, nested_depth=0))
            self.assertEqual(evidence["inputs_sha256"], sha256(canonical(request)).hexdigest())

    def test_second_alias_and_minimum_input(self):
        args = ARG | dict(name="incumbent", endpoint="http://127.0.0.1:4099/v1", token_count=1)
        result = route.decide(**args, admitted=True)
        self.assertTrue(result["permitted"])
        self.assertEqual(result["decision"]["outcome"], "g1-gptoss-cpu")
        self.assertEqual(result["decision"]["evidence"], ["g1-gptoss-cpu"])
        self.assertFalse(route.decide(**args)["permitted"])
        self.assertIn("127.0.0.1:4099", result["endpoint"])

    def test_bad_inputs_never_reach_hive(self):
        bad = dict(name=["local-second", "g1-nanbeige-cpu", [], None, "INCUMBENT"],
                   job=["wo-33", "wo-" + "A"*16, JOB + "\n", 3],
                   request_id=["1"*65, "1"*63, RID.upper(), "", None, RID + "\n"],
                   token_count=[0, -1, True, 2049, 2.0, "20", None],
                   admitted=[1, 0, None, "yes", []],
                   endpoint=["http://localhost:4010/v1", "https://127.0.0.1:4010/v1",
                             "http://127.0.0.1:4009/v1", "http://127.0.0.1:4100/v1", "http://127.0.0.1:4000/v1",
                             "http://127.0.0.1:04010/v1", "http://127.0.0.1:4010/v1?x", ARG["endpoint"] + "/",
                             "http://user@127.0.0.1:4010/v1", "http://127.0.0.1:4010/v1\n", None])
        with patch.object(route.subprocess, "run") as start:
            for field, inputs in bad.items():
                for value in inputs:
                    with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                        route.decide(**(ARG | {field:value}))
            start.assert_not_called()

    def test_decision_is_bound_to_every_input(self):
        def digest(**edits):
            _, _, payload = route._inputs(**(ARG | {"admitted":True} | edits))
            return payload["input_digest"]
        variants = [digest(), digest(name="incumbent"), digest(job="wo-" + "a"*16),
                    digest(request_id="a"*64), digest(endpoint="http://127.0.0.1:4011/v1"),
                    digest(token_count=1024), digest(admitted=False)]
        self.assertEqual(len(set(variants)), len(variants))

    def test_bind_artifacts_and_fail_closed_on_process_errors(self):
        a, b = [route.decide(**ARG, admitted=True, artifacts_sha256=c*64) for c in ("0","1")]
        self.assertNotEqual(a["decision_sha256"], b["decision_sha256"])
        self.assertNotEqual(a["binding"], b["binding"])
        for bad in ("x"*64, "f"*65, 7):
            with self.assertRaisesRegex(ValueError, "invalid artifacts"):
                route.decide(**ARG, admitted=True, artifacts_sha256=bad)
        for result in (subprocess.CompletedProcess([], 1, b"", b""),
                       subprocess.CompletedProcess([], 0, b"{}", b"unexpected")):
            with patch.object(route.subprocess, "run", return_value=result), self.assertRaises(ValueError):
                route.decide(**ARG, admitted=True)
        with patch.object(route.subprocess, "run", side_effect=subprocess.TimeoutExpired([], 35)), \
             self.assertRaises(subprocess.TimeoutExpired):
            route.decide(**ARG, admitted=True)

    def test_credential_exclusion_stop_and_cleanup(self):
        homes = []
        def stop(argv, *, cwd, env, **kwargs):
            homes.append(cwd)
            self.assertEqual(cwd.parent, route.RUNTIME)
            self.assertNotIn("G1_TEST_SECRET", env)
            self.assertEqual(env["USERPROFILE"], str(cwd))
            self.assertNotIn(b"never-export", kwargs["input"])
            (cwd / "STOP").touch(exist_ok=False)
            return subprocess.CompletedProcess(argv, 0, b"{}", b"")
        with patch.dict(os.environ, G1_TEST_SECRET="never-export"), patch.object(route.subprocess, "run", stop):
            with self.assertRaisesRegex(ValueError, "STOP"):
                route.decide(**ARG, admitted=True)
        self.assertEqual(len(homes), 1)
        self.assertFalse(homes[0].exists())

    def test_refuse_pin_policy_and_response_drift(self):
        with patch.dict(route.PINS, {route.RECORD:"0"*64}), self.assertRaisesRegex(ValueError, "dependency"):
            route.decide(**ARG, admitted=True)
        def drift(argv, *, cwd, **kwargs):
            (cwd / "policy.yaml").write_bytes(b"{}")
            return subprocess.CompletedProcess(argv, 0, b"{}", b"")
        with patch.object(route.subprocess, "run", drift), self.assertRaisesRegex(ValueError, "policy changed"):
            route.decide(**ARG, admitted=True)
        other = subprocess.CompletedProcess([], 0, b'{"decision":{},"decision_sha256":"abc"}', b"")
        with patch.object(route.subprocess, "run", return_value=other), self.assertRaisesRegex(ValueError, "digest"):
            route.decide(**ARG, admitted=True)

    def test_stop_before_launch(self):
        with tempfile.TemporaryDirectory() as scratch, patch.object(route, "RUNTIME", Path(scratch)):
            (Path(scratch) / "STOP").touch(exist_ok=False)
            with patch.object(route.subprocess, "run") as start, self.assertRaisesRegex(ValueError, "STOP"):
                route.decide(**ARG)
            start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
