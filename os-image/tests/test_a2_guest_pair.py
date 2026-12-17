"""Offline evidence policy tests. No VM required."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

module = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/a2_guest_pair.py"))
profile = module["profile"]


def drive(name):
    return "file=" + module["MEDIA"] + name + module["RAW"]


class Media(unittest.TestCase):
    def setUp(self):
        self.report = dict(payload=module["AUDIT"], carrier=module["CARRIER"],
                           model=None, sandbox=False, service=False)
        self.drives = ["scratch", drive("14/guests/oci1/tmp/cidata.raw"),
                       drive("14/artifacts/check_bootc_medium.tar"), drive("14/artifacts/bootc-media.sqfs")]

    def test_audit(self):
        self.assertEqual(profile(self.report, "oci1", self.drives)["mode"], "audit-carrier")
        for field, value in (("carrier", "0" * 64), ("carrier", None), ("payload", "f" * 64),
                             ("model", "0" * 64), ("service", True), ("sandbox", True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                profile({**self.report, field: value}, "oci1", self.drives)

    def test_builder(self):
        report = dict(self.report, builder=True, carrier=None,
                      payload="f9e926035db9054484c2e8f32c9617705447bbfde427b6df87786e710fcacafd")
        drives = ["scratch", drive("14/guests/overlay1/tmp/cidata.raw"), drive("integration/artifacts/overlay1.tar")]
        self.assertEqual(profile(report, "overlay1", drives)["mode"], "stage-overlay")
        for field, value in (("builder", False), ("payload", "0" * 64), ("carrier", "f" * 64)):
            with self.assertRaises(ValueError):
                profile({**report, field: value}, "overlay1", drives)

    def test_builder_versions_do_not_mix(self):
        report = dict(self.report, builder=True, carrier=None, payload=module["OVERLAYS"]["overlay2"])
        drives = ["scratch", drive("14/guests/overlay2/tmp/cidata.raw"), drive("integration/artifacts/overlay2.tar")]
        self.assertEqual(profile(report, "overlay2", drives)["mode"], "stage-overlay")
        with self.assertRaises(ValueError):
            profile(dict(report, payload=module["OVERLAYS"]["overlay1"]), "overlay2", drives)
        with self.assertRaises(ValueError):
            profile(report, "overlay2", drives[:2] + [drive("integration/artifacts/overlay1.tar")])

    def test_wrong_drive(self):
        for i in (1, 2, 3):
            for changed in [self.drives[i].replace("14/", "15/"), self.drives[i].replace("readonly=on", "readonly=off")]:
                drives = self.drives.copy()
                drives[i] = changed
                with self.subTest(i=i), self.assertRaises(ValueError):
                    profile(self.report, "oci1", drives)
        with self.assertRaises(ValueError):
            profile(self.report, "oci1", self.drives[:3])

    def test_distinct_stop_payloads(self):
        tag = "stop2"
        payload = module["SERVICES"][tag][0]
        report = dict(self.report, service=True, carrier=None, payload=payload)
        drives = ["scratch", drive("14/guests/stop2/tmp/cidata.raw"), drive("17/artifacts/t3stop2.tar")]
        with patch.dict(profile.__globals__, service_receipt=lambda trial: {"verified": trial}):
            self.assertEqual(profile(report, tag, drives)["verified_service"]["verified"], tag)
            with self.assertRaises(ValueError):
                profile(dict(report, payload=module["SERVICES"]["stop1"][0]), tag, drives)

    def test_diagnostic_service(self):
        tag = "stop1"
        payload = module["SERVICES"][tag][0]
        report = dict(self.report, service=True, carrier=None, payload=payload)
        drives = ["scratch", drive("14/guests/stop1/tmp/cidata.raw"), drive("17/artifacts/t3stop1.tar")]
        with patch.dict(profile.__globals__, service_receipt=lambda trial: {"verified": trial}):
            self.assertEqual(profile(report, tag, drives)["verified_service"]["verified"], tag)
            with self.assertRaises(ValueError):
                profile(dict(report, payload=module["SERVICES"]["user3"][0]), tag, drives)
            with self.assertRaises(ValueError):
                profile(dict(report, service=False), tag, drives)
            with self.assertRaises(ValueError):
                profile(report, tag, drives[:2] + [drive("17/artifacts/t3user3.tar")])


if __name__ == "__main__":
    unittest.main()
