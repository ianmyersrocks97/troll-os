"""Pure negative checks. No sockets, weights, or model process."""
from pathlib import Path
import io
import struct
import sys
import unittest
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from probe import guard, official_fixture, validate_render, read_slot
from verify import coverage


class CPU(unittest.TestCase):
    def test_host_refusal(self):
        with self.assertRaises(ValueError):
            guard()

    def test_pad(self):
        self.assertEqual(coverage({0:'q'}, [b'q',b'[PAD1]'], [1,5])['unused'], 1)
        for vocab, tokens, kinds in [({0:'q'},[b'q',b'x'],[1,5]), ({0:'q'},[b'q',b'[PAD1]'],[1,1]),
                                    ({0:'[PAD1]'},[b'[PAD1]',b'[PAD1]'],[1,5]), ({1:'q'},[b'[PAD0]',b'q'],[5,1])]:
            with self.assertRaises(ValueError):
                coverage(vocab,tokens,kinds)

    def test_guard(self):
        with self.assertRaises(ValueError):
            official_fixture(b'{}')

    def test_bos(self):
        text = '<|im_start|>system'
        ids = [166100,8481]
        validate_render(text,text,ids,ids)
        validate_render('system',text,ids,ids)
        for prompt, tokens in [('system', [166100,808]), ('system ', ids), (text, [166100,8481.0])]:
            with self.assertRaises(ValueError):
                validate_render(prompt,text,ids,tokens)

    def test_slot(self):
        header = [0x67677371,4,40,0xffffffff,1,36]
        def packed(values):
            return struct.pack('<43I', *values, *range(36), 0)
        self.assertEqual(read_slot(io.BytesIO(packed(header))), list(range(36)))
        for index in range(len(header)):
            bad = header.copy()
            bad[index] = 0
            with self.assertRaises(ValueError):
                read_slot(io.BytesIO(packed(bad)))


if __name__ == '__main__':
    unittest.main()

