"""The model service's walls, as written in the image's own files. The real walls are proved by troll-models-proof.py in a virtual PC."""
import ast
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OVERLAY, ROOTFS = HERE / "overlay", HERE.parent / "rootfs_overlay"
UNITS = OVERLAY / "etc/systemd/system"


def unit(name):
    """Every line of a unit as (section, key, value). A key may come more than once."""
    out, section = [], ""
    for line in (UNITS / name).read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            section = line.strip("[]")
        elif "=" in line and not line.startswith("#"):
            out.append((section, *line.split("=", 1)))
    return out


class Walls(unittest.TestCase):
    def has(self, name, *wanted):
        lines = unit(name)
        for section, key, value in wanted:
            self.assertIn((section, key, value), lines, name)

    def test_no_network_no_rights_and_stop_ends_them(self):
        for name, user in (("troll-models", "hxmodels"), ("troll-models-keep", "hxkeep")):
            self.has(name + ".service", *(("Service", k, v) for k, v in (
                ("User", user), ("Slice", "troll-ai.slice"), ("PrivateNetwork", "true"), ("RestrictAddressFamilies", "AF_UNIX"),
                ("CapabilityBoundingSet", ""), ("NoNewPrivileges", "true"), ("ProtectSystem", "strict"), ("ProtectHome", "true"))))
            self.has(name + ".socket", ("Socket", "Slice", "troll-ai.slice"), ("Socket", "SocketGroup", "hexgenie"), ("Socket", "SocketMode", "0660"),
                     ("Install", "WantedBy", "sockets.target troll-ai.target"))

    def test_only_the_engine_has_the_card_and_only_the_keeper_can_write_models(self):
        engine, keeper = unit("troll-models.service"), unit("troll-models-keep.service")
        self.assertEqual([v for _, k, v in engine if k == "DeviceAllow"], ["char-nvidia* rw", "char-drm rw"])
        self.assertIn(("Service", "DevicePolicy", "closed"), engine)
        self.assertIn(("Service", "PrivateDevices", "true"), keeper)
        self.assertEqual([v for _, k, v in engine if k == "StateDirectory"], ["troll-models-engine"])
        self.assertFalse([1 for _, k, _ in engine if k == "ReadWritePaths"])
        self.assertIn(("Service", "StateDirectory", "troll-models-keep troll-models"), keeper)

    def test_joined_to_the_rest(self):
        self.assertRegex((HERE / "builder.sh").read_text(encoding="utf-8"), r"troll-models\.socket troll-models-keep\.socket")
        door = (OVERLAY / "usr/libexec/hexgenie/troll-door.py").read_text(encoding="utf-8")
        grants = ast.literal_eval(re.search(r"^GRANTS = (\(\(.*?\)\))$", door, re.S | re.M)[1])
        self.assertIn(("/run/troll-models/keep.sock", "rw-"), grants)
        self.assertNotIn("/run/troll-models/ask.sock", [path for path, _ in grants], "only the AI core asks the model")
        self.assertIn("/run/troll-models/{ask,keep}.sock rw", (ROOTFS / "etc/apparmor.d/hexgenie-coordinator").read_text(encoding="utf-8"))
        users = (OVERLAY / "etc/sysusers.d/troll-models.conf").read_text(encoding="utf-8")
        everyone = [line.split()[2].split(":")[0] for f in (OVERLAY / "etc/sysusers.d").glob("*.conf")
                    for line in f.read_text(encoding="utf-8").splitlines() if line.startswith("u ")]
        self.assertEqual(re.findall(r"^u (\S+) (\S+)", users, re.M), [("hxmodels", "882:882"), ("hxkeep", "883:882")])
        self.assertEqual(len(everyone), len(set(everyone)), "two accounts share a number")
        self.assertIn("/run/troll-models/ask.sock", (UNITS / "hexgenie-coordinator.service.d/troll.conf").read_text(encoding="utf-8"))

    def test_the_proof_can_fail(self):
        proof = (HERE / "proof/usr/libexec/hexgenie/test/troll-models-proof.py").read_text(encoding="utf-8")
        names = set(re.findall(r'checks\["([a-z_]+)"\] =', proof))
        self.assertEqual(len(names), int(re.search(r"len\(checks\) >= (\d+)", proof)[1]), "a check that did not run must fail the proof")


if __name__ == "__main__":
    unittest.main()
