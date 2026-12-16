from pathlib import Path
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from review import verdict


class GuestVerdict(unittest.TestCase):
    def test_fail_closed(self):
        valid = dict(hashes=True, offline=True, no_gpu=True, file_denied=True, url_denied=True,
                     rootless=True, image_verified=True, direct_answer=True, fallback_answer=True,
                     success=True, fallback_model=True, proxy_exit=0, models_http=200, stage=12, disabled=502, missing=401, invalid=403, direct_http=200,
                     fallback_http=200, direct_tokens=36, fallback_tokens=36)
        self.assertEqual(verdict(valid), "GUEST_PROXY_DIAGNOSTIC")
        for k in valid:
            with self.subTest(k=k), self.assertRaises(ValueError):
                verdict(valid | {k: 1 if k == 'proxy_exit' else 0})
