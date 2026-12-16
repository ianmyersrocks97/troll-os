"""Synthetic lifecycle checks. Uses no existing file index or network connection."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c


class Quantization(unittest.TestCase):
    def test_nearest_signed_values_packed(self):
        x = c.np.tile(c.np.array([[-7,7,0,-1]], dtype=c.np.float32), (1,c.D//4))
        codes, scales = c.pack(x)
        self.assertEqual(codes[0,:2].tolist(), [224,103])
        self.assertTrue(c.np.array_equal(x,c.unpack(codes,scales)))
        v = c.source(0)
        packed, scale = c.pack(v)
        self.assertTrue((abs(v - c.unpack(packed,scale)) <= scale[:,None]*.50001).all())

    def test_deny_nonfinite_and_zero(self):
        for value in (0, c.np.nan, c.np.inf):
            with self.assertRaises(ValueError):
                c.pack(c.np.full((1,c.D), value, dtype=c.np.float32))

    def test_tie_by_stable_id(self):
        x = c.np.ones((12,c.D), dtype=c.np.float32)
        ids = c.stable_ids()[:12][::-1]
        got = c.search((ids,x,[]), x[:1])[0]
        self.assertEqual(got.tolist(), sorted(ids.tolist())[:c.K])

    def test_new_process_restore(self):
        deleted = int(c.stable_ids()[4])
        source = c.build(True)
        current = c.archive(c.build(True, [deleted]))
        witness = c.digest(current)
        with tempfile.TemporaryDirectory(dir=c.HERE) as tmp:
            path = Path(tmp)/"synthetic-q4.bin"
            path.write_bytes(current)
            script = """import sys, pathlib
sys.path.insert(0,sys.argv[1])
import compare as c
deleted=int(sys.argv[4])
idx=c.reopen(pathlib.Path(sys.argv[2]).read_bytes(),sys.argv[3],[deleted])
c.require(deleted not in idx[0] and len(idx[0])==c.N-1,'restore')
print(c.digest(c.archive(idx)))
"""
            output = subprocess.check_output([sys.executable,"-IB","-c",script,str(c.HERE),
                                              str(path),witness,str(deleted)],timeout=20)
            self.assertEqual(output.decode().strip(),witness)
        stale = c.archive(source)
        for data, trusted in [(stale,witness),(stale,c.digest(stale)),(current[:-1],witness)]:
            with self.assertRaises(ValueError):
                c.reopen(data,trusted,[deleted])

    def test_reproduce_precommitted_result(self):
        saved = json.loads((c.HERE/"measurement.json").read_bytes())
        actual = c.trial()
        for key in ("protocol_sha256","code_sha256","direct_recall_at_10","source_rescore_at_10",
                    "buffer_reduction","passed"):
            self.assertEqual(saved[key],actual[key])
        self.assertEqual(saved["compressed"]["lifecycle"],actual["compressed"]["lifecycle"])
        self.assertFalse(saved["passed"])


if __name__ == "__main__":
    unittest.main()
