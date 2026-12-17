"""Two canned, same-request-id backends behind the disposable LiteLLM.

This test never opens a model, makes a dispatch decision or grants a launch.
The JSON objects are fabricated. Different counts make cross-route reuse visible.
"""
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ops import g1_dispatch as broker


class Canned(broker.Endpoint):
    def run_once(self, raw):
        self.hits += 1
        data = json.loads(raw)
        if data.get("messages") != MESSAGES or data["model"] != self.backend.model:
            raise ValueError("unexpected body")
        if self.offline:
            raise ValueError("disabled developer backend")
        prompt, count, answer = self.payload
        return {"id":"g1-" + "7"*20, "object":"chat.completion", "created":int(time.time()),
                "model":self.backend.model, "choices":[{"index":0,"finish_reason":"stop",
                "message":{"role":"assistant","content":answer}}],
                "usage":{"prompt_tokens":prompt,"completion_tokens":count,"total_tokens":prompt+count}}


MESSAGES = [dict(role="user",content="Offline synthetic local-route test.")]


class Exchange(unittest.TestCase):
    def test_disabled_primary_separate_alternate_restore(self):
        with patch.object(broker, "Endpoint", Canned), broker.service() as (nodes, gateway):
            primary, alternate = nodes["nanbeige"], nodes["incumbent"]
            primary.offline, alternate.offline = True, False
            with self.assertRaises(broker.sc.SidecarError):
                gateway.complete(primary.backend.alias, MESSAGES)
            self.assertEqual((primary.hits, alternate.hits), (1, 0))
            self.assertEqual(primary.error, "disabled developer backend")
            primary.offline = False
            for node, count, prompt, text in [
                (alternate,20,159,'{"C1":"added","C2":"removed","C3":"changed"}'),
                (primary,21,151,'{"C1":"changed","C2":"added","C3":"removed"}'),
                (primary,21,152,'{"C1":"removed","C2":"changed","C3":"added"}'),
            ]:
                node.error = None
                node.payload = prompt, count, text
                out = gateway.complete(node.backend.alias, MESSAGES)
                self.assertIsNone(node.error)
                self.assertEqual(out["text"], text)
                self.assertEqual(out["finish_reason"], "stop")
                self.assertEqual(out["usage"], {"prompt_tokens":prompt, "completion_tokens":count})
            self.assertEqual((primary.hits, alternate.hits), (3, 1))
            self.assertTrue(gateway.audit_network()["ok"])
        self.assertTrue(broker.cleanup(gateway)["tree_gone"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
