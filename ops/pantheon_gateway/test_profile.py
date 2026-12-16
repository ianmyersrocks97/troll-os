"""Check the exact reviewed time expressions without launching the guest scripts."""
import ast
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review import GATEWAY_PAYLOAD, HOME_PAYLOAD, HOME_REVISION, ROOT


def source(name, expected):
    raw = subprocess.check_output(["git", "--no-optional-locks", "show",
                                   HOME_REVISION + ":os-image/scripts/" + name], cwd=ROOT)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("wrong W14 source")
    return raw.decode()


class Profile(unittest.TestCase):
    def test_isolated_window(self):
        boot = source("a2_boot.py", "16f6401fe10421ed882ea34de4e794deedb3b57bac572b1adb1e83165d0d50e7")
        probe = source("a2_guest_probe.py", "0ea43c6554703cdefc8f0d3d689b451f292a326f5206dc6b39c67beb8b94788a")
        gate, = [n.value for n in ast.parse(boot).body if isinstance(n, ast.Assign)
                 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "gateway"]
        window, = [n.value for n in ast.walk(ast.parse(probe)) if isinstance(n, ast.keyword)
                   and n.arg == "timeout" and isinstance(n.value, ast.IfExp) and n.value.body.value == 420]
        # Evaluate just these two pinned expressions, with no access to builtins.
        scope = {"__builtins__": {}, "bool": bool}
        owner = ROOT.parent / "14"
        valid = dict(p=owner, payload=ROOT.parent / "integration/artifacts/pantheon-gateway/gw3.tar",
                     model=True, payload_hash=GATEWAY_PAYLOAD, dirty=False, audit=False, builder=False)
        home = valid["payload"].with_name("gw4.tar")
        for change, expected in [({}, 420), ({"payload": home, "payload_hash": HOME_PAYLOAD}, 420),
                                 ({"payload": home}, 120), ({"payload_hash": HOME_PAYLOAD}, 120),
                                 ({"payload": home, "payload_hash": HOME_PAYLOAD, "dirty":True}, 120), ({"dirty": True}, 120), ({"model": False}, 120),
                                 ({"payload_hash": "0"*64}, 120), ({"payload": ROOT / "other"}, 120),
                                 ({"model": False, "builder": True}, 230), ({"model": False, "audit": True}, 250)]:
            context = valid | change
            context["model_mode"] = context["model"]
            context["gateway"] = eval(compile(ast.Expression(gate), "gate", "eval"), scope, context)
            self.assertEqual(eval(compile(ast.Expression(window), "window", "eval"), scope, context), expected)
        self.assertIn("elapsed>(550 if model or audit or builder else 300)", boot)
        self.assertIn("payload_size<=1073741824", boot)
        self.assertIn("pin(payload,payload_hash)", boot)
        self.assertIn("gateway={gateway}", boot)
