"""Offline negative checks for the static G1 comparison."""
import io
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_upstream as g1


class MetadataTests(unittest.TestCase):
    def test_origins(self):
        for origin in ['http://huggingface.co', 'https://huggingface.co.evil.invalid',
                       'https://user@huggingface.co', 'https://127.0.0.1']:
            with self.assertRaises(ValueError):
                g1.check_url(origin)

    def test_redirect_rejected_before_following(self):
        handler = g1.PinnedRedirect()
        for url in ['http://huggingface.co/file', 'https://other.invalid/file']:
            with self.assertRaisesRegex(ValueError, 'unapproved metadata origin'):
                handler.redirect_request(None, None, 302, 'Found', {}, url)

    def test_non_200_rejected_before_body(self):
        with patch.object(g1, 'build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            for status in (204, 206, 302, 404, 500):
                response.status = status
                with self.assertRaisesRegex(ValueError, 'missing upstream metadata'):
                    g1.get_bytes('openai/gpt-oss-20b', 'config.json')
                response.read.assert_not_called()

    def test_pinned_header(self):
        model = {'architecture':'test', 'ids':{'bos':3, 'eos':5}, 'context':2048}
        kv = {'general.architecture':b'test', 'tokenizer.ggml.bos_token_id':3,
              'tokenizer.ggml.eos_token_id':5, 'test.context_length':2048}
        g1.verify_header(kv, model)
        for key in kv:
            with self.subTest(key=key), self.assertRaises(ValueError):
                g1.verify_header({**kv, key:0}, model)

    def test_explicit_token_conflicts(self):
        a = {'id':1, 'content':'A'}
        b = {'id':1, 'content':'B'}
        for vocab, added in [({'A':1, 'B':1}, []), ({'A':1}, [b]), ({}, [a,b])]:
            with self.assertRaisesRegex(ValueError, 'conflicting token'):
                g1.explicit_tokens({'model':{'vocab':vocab}, 'added_tokens':added}, 2)
        same = {'model':{'vocab':{'A':1}}, 'added_tokens':[a]}
        self.assertEqual(g1.explicit_tokens(same, 2), {1:'A'})
        for idx in [-1, True, 1.0, 2]:
            with self.assertRaisesRegex(ValueError, 'invalid token index'):
                g1.explicit_tokens({'model':{'vocab':{'A':idx}}, 'added_tokens':[]}, 2)

    def test_unknown_file_never_requested(self):
        with patch.object(g1, 'build_opener') as opener:
            with self.assertRaises(KeyError):
                g1.get_bytes('openai/gpt-oss-20b', 'weights.safetensors')
            opener.assert_not_called()

    def test_pin_and_length(self):
        repo = 'openai/gpt-oss-20b'
        size = g1.PINS[repo][1]['config.json'][0]
        with patch.object(g1, 'build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            for length in (size - 1, size, size + 1):
                response.read.return_value = b'X' * length
                with self.assertRaises(ValueError):
                    g1.get_bytes(repo, 'config.json')
                response.read.assert_called_with(size + 1)

    def test_metadata_read_is_bounded(self):
        header = struct.pack('<4sIQQ', b'GGUF', 3, 1, 1)
        for payload in [b'', struct.pack('<Q', 2**40), struct.pack('<Q', 10) + b'short']:
            with self.assertRaises(ValueError):
                g1.read_metadata(io.BytesIO(header + payload))
        stream = io.BytesIO(header + struct.pack('<Q1sII', 1, b'a', 4, 7) + b'untouched')
        self.assertEqual(g1.read_metadata(stream)[0], {'a':7})
        self.assertEqual(stream.read(), b'untouched')

    def test_evidence(self):
        data = json.loads((g1.ROOT / 'receipts/G1-upstream.json').read_bytes())
        self.assertEqual(data['source_sha256'], g1.sha(g1.BASELINE.read_bytes()))
        for key, m in data['models'].items():
            self.assertEqual(m['activation'], 'BLOCKED')
            self.assertEqual(m['template_equal'], key == 'nanbeige')
            self.assertEqual(m['token_mismatch_count'], 0)
            self.assertTrue(m['ids_equal'] and m['capacity_equal'] and m['context_equal'])
            revision, files = g1.PINS[m['repository']]
            self.assertEqual(m['revision'], revision)
            self.assertEqual(m['upstream_files'], {k:dict(bytes=v[0], sha256=v[1]) for k,v in files.items()})


if __name__ == '__main__':
    unittest.main()
