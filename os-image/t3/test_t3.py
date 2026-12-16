import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
seed = runpy.run_path(str(HERE / 'supervised.py'))['seed']
stage = runpy.run_path(str(HERE / 'stage.py'))['stage']


class Packaging(unittest.TestCase):
    def test_settings(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            base = Path(tmp)
            seed(base)
            seed(base)
            config = base / 'userdata/settings.json'
            self.assertEqual(json.loads(config.read_bytes())['defaultRuntimeMode'], 'approval-required')
            config.write_text('{"defaultRuntimeMode":"full-access"}')
            with self.assertRaises(ValueError):
                seed(base)
            self.assertIn('full-access', config.read_text())

    def test_corrupt(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            for name in json.loads((HERE / 'lock.json').read_bytes())['artifacts']:
                (Path(tmp) / name).write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'wrong digest'):
                stage(Path(tmp))

    def test_rejects_hive_collision(self):
        bad = [(Path("usr/lib/hexgenie/unexpected"), b"x", False)]
        with patch.dict(stage.__globals__, entries=lambda cache: bad):
            with self.assertRaisesRegex(ValueError, 'reserved HIVE'):
                stage(None)

    def test_service(self):
        service = (HERE / 'hexgenie-t3.service').read_text()
        self.assertNotIn('/usr/lib/hexgenie/', service)
        for target in ('node/bin', 'supervised.py', 't3/t3'):
            self.assertIn('/usr/lib/hexgenie-t3/' + target, service)
        for item in ('--host 127.0.0.1', 'DO_NOT_TRACK=1', 'T3CODE_TELEMETRY_ENABLED=false',
                     'IPAddressDeny=any', 'ExecStartPre=', 'T3CODE_LAN=false'):
            self.assertIn(item, service)


if __name__ == '__main__':
    unittest.main()
