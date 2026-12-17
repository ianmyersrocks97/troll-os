"""No weights or sockets. Test framing, scoring bounds and capacity guards."""
import io
import json
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trials import read_stream, percentile
from capacity import recommend


def packet(content="4", tokens=2, done=True):
    frames = [dict(choices=[dict(index=0, delta=dict(role="assistant"))]),
              dict(choices=[dict(index=0, delta=dict(content=content), finish_reason="stop")]),
              dict(choices=[], usage=dict(completion_tokens=tokens, prompt_tokens=36))]
    return io.BytesIO(("".join("data: " + json.dumps(f) + "\n\n" for f in frames) +
                       ("data: [DONE]\n" if done else "")).encode())


class Trials(unittest.TestCase):
    def test_stream(self):
        answer, first, total, count, inputs = read_stream(packet(), time.monotonic_ns())
        self.assertEqual((answer, count, inputs), ("4", 2, 36))
        self.assertLessEqual(first, total)
        self.assertEqual(percentile(list(range(10)), .95), 9)

    def test_stream_refuses_incomplete_or_unbounded(self):
        for chunk in [packet(""), packet(tokens=True), packet(tokens=9), packet(done=False),
                      io.BytesIO(b"x" * 4097), packet("x" * 129)]:
            with self.assertRaises(ValueError):
                read_stream(chunk, time.monotonic_ns())

    def test_capacity(self):
        base = dict(free_mib=4096, total_mib=16303, free_ram_mib=8192, temp_c=52,
                    peak_mib=1024, unallocated_mib=1024, lease_held=True, obs_open=False)
        self.assertEqual(recommend(**base), "GPU_PROFILING_ELIGIBLE")
        for change in [dict(free_mib=4095), dict(peak_mib=None), dict(lease_held=1),
                       dict(temp_c=80), dict(obs_open=True), dict(free_ram_mib=8191),
                       dict(unallocated_mib=-1), dict(reserve_mib=2047), dict(total_mib=1)]:
            self.assertNotEqual(recommend(**(base | change)), "GPU_PROFILING_ELIGIBLE")


if __name__ == "__main__":
    unittest.main()
