"""Offline source boundary tests and explicit disposable real-Notes integration runs."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ops.g1_publication_source import Fixture, _wire as w

HARBOR, ORCHARD = w.RECIPES
JOB = "wo-0123456789abcdef"
OTHER = "wo-1234567890abcdef"
KEY = bytes(range(32))


def synthetic(home):
    root = home / JOB / "saved"
    proof = dict(job=JOB, artifact="a"*64, workflow="b"*64, receipt_sha256="c"*64, acceptances=1,
                 model_calls=0, recoveries=0, dbos_steps=["rank", "rank", "seal", "deliver"],
                 members={name: "d"*64 for name in w.FILES})
    return dict(job=JOB, verified=True, state="ACCEPTED", pair="harbor", recipe="compare", attempts=1,
                selected=[], parent=None, proof=proof, request_id="e"*64, request_sha256="f"*64,
                report=str(root / "report.md"), pdf=str(root / "report.pdf"))


class Source(unittest.TestCase):
    def test_only_two_recipes(self):
        with patch("subprocess.Popen") as spawn:
            for name in ("harbor", "orchard-compare", "harbor-checklist-c1-c3", "atlas-compare",
                         "orchard-checklist-c1-c2", "notes", "../trial-bd9e1217", None, {}, []):
                with self.assertRaises(ValueError):
                    Fixture(name)
            for name in w.RECIPES:
                source = Fixture(name)
                self.assertEqual(source.recipe, name)
                self.assertTrue(source.stopped())
                source.close()
                source.close()
                with self.assertRaises(ValueError):
                    source.__enter__()
            spawn.assert_not_called()

    def test_identity_selects_only_private_profile(self):
        for invalid in ("notes", "trial-abcdabcd", "test/../../other", 1, b"x"*64, "0"*63):
            with self.assertRaises(ValueError):
                w.location(invalid)
        home = w.location("a"*64)
        self.assertEqual(home.parent, w.BASE)
        self.assertRegex(home.name, r"^trial-[a-f0-9]{8}$")
        self.assertNotEqual(home.name, "trial-bd9e1217")

    def test_unverified_setup_never_spawns_or_deletes(self):
        with patch("subprocess.Popen") as spawn, patch("shutil.rmtree") as delete, \
                patch.object(w, "stopped", return_value=True):
            with self.assertRaisesRegex(ValueError, "STOP"):
                with Fixture(HARBOR):
                    self.fail()
        spawn.assert_not_called()
        delete.assert_not_called()

    def test_no_adoption_even_for_valid_recipe(self):
        fixture = Fixture(HARBOR)
        original = os.path.lexists
        with patch("subprocess.Popen") as spawn, patch("shutil.rmtree") as delete, \
                patch("os.path.lexists", side_effect=lambda p: p == fixture._home or original(p)):
            with self.assertRaisesRegex(ValueError, "collision"):
                fixture.__enter__()
        spawn.assert_not_called()
        delete.assert_not_called()

    def test_authenticated_frame_boundaries(self):
        raw = w.frame(KEY, b"response", {"value": "fixture"}, 128)
        self.assertEqual(w.unpack(BytesIO(raw), KEY, b"response", 128), {"value": "fixture"})
        for value in (raw[:3], raw[:-1], raw[:-1]+b"!", bytes(4)+raw[4:], (129).to_bytes(4, "big") + raw[4:]):
            with self.assertRaises(ValueError):
                w.unpack(BytesIO(value), KEY, b"response", 128)
        for key, direction in ((b"B"*32, b"response"), (KEY, b"request")):
            with self.assertRaises(ValueError):
                w.unpack(BytesIO(raw), key, direction, 128)
        with self.assertRaises(ValueError):
            w.frame(KEY, b"request", {"input": "x"*1024}, 1024)

    def test_reject_duplicate_keys_even_with_matching_mac(self):
        import hmac
        body = b'{"seq":0,"seq":0}'
        raw = len(body).to_bytes(4, "big") + hmac.digest(KEY, b"response" + body, "sha256") + body
        with self.assertRaises(ValueError):
            w.unpack(BytesIO(raw), KEY, b"response", 128)

    def test_proof_identity_and_numeric_types(self):
        home = w.location("a"*64)
        row = synthetic(home)
        self.assertEqual(w.validate(row, home, HARBOR), [JOB])
        for change in ({"parent": OTHER}, {"pair": "orchard"}, {"report": "file:///private"},
                       {"verified": 1}, {"attempts": True}, {"state": "STAGED"}, {"request_id": 42}):
            with self.assertRaises(ValueError):
                w.validate(row | change, home, HARBOR)
        for change in ({"model_calls": False}, {"acceptances": 2}, {"recoveries": 1}, {"members": {}},
                       {"dbos_steps": ["rank", "seal", "deliver"]}):
            with self.assertRaises(ValueError):
                w.validate(row | {"proof": row["proof"] | change}, home, HARBOR)

    def test_foreign_callback_cannot_contact_child(self):
        fixture = Fixture(HARBOR)
        fixture._job = JOB
        with patch.object(fixture, "_exchange") as exchange:
            for job in (OTHER, JOB + "\n", None, os.devnull):
                with self.assertRaises(ValueError):
                    fixture.audit(job)
            with self.assertRaises(ValueError):
                fixture.audit(JOB)
        exchange.assert_not_called()

    def test_stale_replay_and_foreign_process(self):
        fixture = Fixture(HARBOR)
        fixture._key, fixture._job, fixture._pid = KEY, JOB, 20
        fixture._seals = dict(tree="a"*64, seals="b"*64, count=5)
        fixture._runtime = w.guard(fixture._home)
        row = synthetic(fixture._home)
        fixture._sha = w.digest(row)
        reply = dict(seq=2, action="audit", row=row, seals=fixture._seals, pid=20, launcher=10)
        for change in ({"seq": 1}, {"pid": 21}, {"launcher": 11}, {"action": "close"},
                       {"seals": fixture._seals | {"tree": "0"*64}}, {"row": row | {"request_id": "0"*64}}):
            fixture._seq = 2
            data = w.frame(KEY, b"response", reply | change, 18432)
            fixture._proc = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(data), pid=10, poll=lambda: None)
            with self.assertRaises(ValueError):
                fixture._exchange("audit")

    def test_cleanup_does_not_delete_on_failed_recheck(self):
        fixture = Fixture(HARBOR)
        fixture._phase = "active"
        with patch.object(fixture, "_shutdown", side_effect=ValueError("stale")), patch("shutil.rmtree") as delete:
            with self.assertRaisesRegex(ValueError, "stale"):
                fixture.close()
            self.assertFalse(fixture.evidence["cleaned"])
            delete.assert_not_called()


def integration(recipe):
    from ops.g1_publication_trial.adapter import TypedSource, typed_open
    origin = Path.cwd(), tuple(sys.path)
    start = time.monotonic()

    def passed(step):
        print("PASS", recipe, step, round(time.monotonic() - start, 2), "seconds", flush=True)

    fixture = Fixture(recipe)
    with fixture as f:
        assert type(f) is Fixture and f.recipe == recipe and not f.stopped()
        job = f.job
        first_pid = f._pid
        first_profile = f._home
        source = TypedSource(job, recipe, f.audit)
        assert source.sha256 == f.audit_sha256
        passed("created and bound")
        with ThreadPoolExecutor(max_workers=1) as pool:
            opened = pool.submit(source, job).result(timeout=130)
        assert opened["job"] == job and opened["fixture"] is True and opened["model_summary"] is None
        passed("observer thread")
        try:
            f.audit(OTHER if job != OTHER else JOB)
        except ValueError:
            pass
        else:
            raise AssertionError("foreign job allowed")
        initial = f.audit(job)
        expected = deepcopy(initial)
        initial["proof"]["members"].clear()
        assert typed_open(job, recipe, expected) == opened
        assert bool(expected["parent"]) == (recipe == ORCHARD)
        assert expected["selected"] == (["C1", "C3"] if recipe == ORCHARD else [])
        assert f.restart() == expected and f._pid != first_pid and f._home == first_profile
        passed("fresh child and sealed originals")
        rebound = TypedSource(job, recipe, f.audit, expected_sha256=source.sha256)
        assert rebound(job) == opened and rebound.sha256 == source.sha256
        assert (Path.cwd(), tuple(sys.path)) == origin
        passed("rebound after restart")
    assert f.stopped() and not os.path.lexists(first_profile)
    f.close()
    facts = f.evidence
    count = 1 if recipe == HARBOR else 2
    assert facts["accepted_jobs"] == facts["receipts"] == count and facts["sealed_files"] == count * 5
    assert facts["originals_unchanged"] and facts["cleaned"] and facts["children"] == 2
    assert facts["restarts"] == 1 and facts["audits"] == 5 and facts["model_calls"] == 0
    assert facts["production_admission"] == "BLOCKED" and facts["activation"] is False
    assert all(s not in json.dumps(facts) for s in (job, first_profile.name, source.sha256, "report.md", ":\\"))
    passed("redacted evidence and cleanup")
    print(json.dumps(facts, sort_keys=True))


if __name__ == "__main__":
    w.need(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
           and Path(sys.executable) == w.PYTHON and Path.cwd() == w.ROOT)
    if len(sys.argv) == 3 and sys.argv[1] == "--integration":
        integration(sys.argv[2])
    else:
        unittest.main()
