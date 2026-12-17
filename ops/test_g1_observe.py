"""Observation and restoration tests with no model, CLI or network access."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ops import g1_idle_trial as host, g1_observe as obs


class Observe(unittest.TestCase):
    def test_each_original_check_still_visible(self):
        sample = "fictional-sentinel-91"
        case = dict(name="nanbeige", count=152, node=SimpleNamespace(error=None,hits=2),
                    result=dict(answer_sha256=sha256(sample.encode()).hexdigest(),output_tokens=21),
                    reply=dict(text=sample,finish_reason="stop",usage=dict(prompt_tokens=152,completion_tokens=21)))
        expected = dict(error_absent=True,result_present=True,finish_stop=True,text_equal=True,usage_equal=True)
        row = obs.comparison(case)
        self.assertEqual(expected,{key:row[key] for key in expected})
        for field, changed in (
            ("error_absent", dict(node=SimpleNamespace(error=sample,hits=2))),
            ("result_present", dict(result=None)),
            ("finish_stop", dict(reply=dict(case["reply"],finish_reason=sample))),
            ("text_equal", dict(reply=dict(case["reply"],text="wrong"))),
            ("usage_equal", dict(reply=dict(case["reply"],usage={"prompt_tokens":sample})))):
            changed_row = obs.comparison(case|changed)
            self.assertFalse(changed_row[field])
            self.assertNotIn(sample,str(changed_row))
            self.assertNotIn(case["result"]["answer_sha256"],str(changed_row))
        self.assertNotIn(sample,str(obs.diagnosis(ValueError(sample))))

    def test_restore_uses_measured_settings_not_vllm_options(self):
        with patch.object(host, "models", return_value=[]), patch.object(host, "invoke") as invoke, \
             patch.object(host, "snapshot", return_value="before"):
            host.restore("before")
            invoke.assert_called_once_with("load",host.MODEL,"--identifier",host.MODEL,"--context-length",
                "8192","--parallel","4","--yes",timeout=240)
        with patch.object(host, "models", return_value=[{"busy":True}]), patch.object(host, "invoke") as invoke, \
             patch.object(host, "snapshot", return_value="changed"):
            with self.assertRaisesRegex(RuntimeError,"settings changed"):
                host.restore("before")
            invoke.assert_not_called()

    def test_checked_frame_and_malformed_usage(self):
        def run():
            # Observe a disposable frame bearing the same filename and locals.
            def invoke():
                node=SimpleNamespace(error=None,hits=1,denied_catalogues=2,closed_catalogues=1,unstarted_resets=1)
                mode="complete"
                reply={"usage":"content sentinel"}
                raise ValueError("fault sentinel")
            invoke.__code__=invoke.__code__.replace(co_filename=str(obs.SCRIPT))
            invoke()
        try:
            run()
        except ValueError as exc:
            row=obs.diagnosis(exc)
        self.assertNotIn("sentinel",str(row))
        self.assertEqual(row["check"]["mode"],"complete")
        self.assertEqual(row["check"]["catalogue_disconnects"],1)
        self.assertEqual(row["check"]["pre_http_resets"],1)
        self.assertFalse(row["check"]["usage_equal"])

    def test_diagnostic_is_distinct_and_anchored(self):
        self.assertNotEqual(host.OUTPUT,host.WORK/"orchard-diagnostic.log")
        self.assertNotEqual(host.LEASE,host.WORK/"idle-diagnostic.json")
        self.assertNotEqual(obs.DIAGNOSTIC,host.WORK/"orchard-comparison.json")
        self.assertNotEqual(host.OUTPUT,host.WORK/"orchard-failover.log")
        self.assertNotEqual(host.LEASE,host.WORK/"idle-window.json")
        self.assertEqual(obs.LEASE, host.LEASE)
        self.assertEqual(obs.EXPECTED, host.BASE)
        for name,pin in (("harbor_primary",host.PRIMARY),("orchard_attempt1",host.FAILED),
                         ("orchard_recovery1",host.RECOVERY),("orchard_attempt2",host.PREVIOUS),
                         ("orchard_failure2",host.TRANSPORT)):
            self.assertEqual(host.sha(host.ROOT/f"receipts/g1_{name}.json"),pin)
        self.assertEqual(host.sha(host.OBSERVER),host.OBSERVER_SHA)

if __name__ == "__main__":
    unittest.main(verbosity=2)
