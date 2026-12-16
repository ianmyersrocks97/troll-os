"""Reconcile explicit vocabulary, unused padding and fixed CPU tokenizer probes."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from g1_upstream import (BASELINE, BASE_SHA, PINS, explicit_tokens, get_bytes,
                         read_metadata, require, sha, verify_header)

OUT = ROOT / 'artifacts'
TEMPLATE = 'f2b1e2a1be25d277e8c903a2aa4d69ca5fd8a0fcb37d4792088e72426df5b91c'
QUESTION = 'What is 2 + 2? Reply with only the digit.'
SAMPLES = [QUESTION, 'alpha beta', 'Hello, world!', '  a  b', 'a\nb', '123', 'x=y', '\u4f60\u597d']
SUSPECT = ('__', 'import ', 'include ', 'extends ', 'eval(', 'exec(', 'open(', 'http://', 'https://', '\0')


def coverage(vocab, tokens, kinds):
    require(len(tokens) == len(kinds) and len(vocab) <= len(tokens), 'token count')
    unused = set(range(len(vocab), len(tokens)))
    require(unused == set(range(len(tokens))) - vocab.keys(), 'non-tail padding')
    require(unused == {i for i, v in enumerate(kinds) if v == 5}, 'unused token class')
    require(all(tokens[i] == f'[PAD{i}]'.encode() for i in unused), 'unexpected padding spelling')
    require(all(tokens[i] == t.encode() for i, t in vocab.items()), 'different token text')
    require(not set(tokens[:len(vocab)]).intersection(tokens[len(vocab):]), 'padding collision')
    return dict(explicit=len(vocab), unused=len(unused), first_unused=len(vocab), end=len(tokens))


def inspect(model, name):
    target = Path(model['path'])
    require(target.stat().st_size == model['size_bytes'], 'file size')
    with target.open('rb') as f:
        kv, digest = read_metadata(f)
    verify_header(kv, model)
    local = kv['tokenizer.chat_template']
    require(digest == model['tokenizer_metadata_sha256'] and sha(local) == model['template_sha256'], 'changed GGUF')
    repo = model['base_model']
    raw = get_bytes(repo, 'tokenizer.json')
    source = json.loads(raw)
    config = json.loads(get_bytes(repo, 'config.json'))
    settings = json.loads(get_bytes(repo, 'tokenizer_config.json'))
    tokens = kv['tokenizer.ggml.tokens']
    require(config['vocab_size'] == model['token_count'] == len(tokens), 'vocabulary size')
    vocab = explicit_tokens(source, len(tokens))
    result = coverage(vocab, tokens, kv['tokenizer.ggml.token_type'])
    require(all(vocab[i] == settings[k + '_token'] for k, i in model['ids'].items()), 'special tokens')
    template = get_bytes(repo, 'chat_template.jinja') if name == 'incumbent' else settings['chat_template'].encode()
    result.update(repository=repo, revision=PINS[repo][0], tokenizer_sha256=sha(raw),
                  metadata_sha256=digest, gguf_template=sha(local), official_template=sha(template),
                  template_equal=local == template, activation=False)
    merges = source['model']['merges']
    if name == 'incumbent':
        require([(' '.join(p) if isinstance(p, list) else p).encode() for p in merges] ==
                kv['tokenizer.ggml.merges'], 'different merge list')
        result.update(merges_equal=len(merges), disposition='HOLD_TEMPLATE_DIFF')
    else:
        require(sha(local) == TEMPLATE and local == template and
                not any(s.encode() in template for s in SUSPECT), 'template review')
        ids = [source['model']['vocab'][''.join(pair)] for pair in merges]
        scores = kv['tokenizer.ggml.scores']
        require(all(scores[i] >= scores[j] for i, j in zip(ids, ids[1:])), 'score inversion')
        ties = sum(i != j and scores[i] == scores[j] for i, j in zip(ids, ids[1:]))
        import tokenizers
        require(tokenizers.__version__ == '0.23.3', 'unpinned tokenizer runtime')
        tokenizer = tokenizers.Tokenizer.from_str(raw.decode())
        vectors = {s: tokenizer.encode(s, add_special_tokens=False).ids for s in SAMPLES}
        require(all(0 < len(ids) <= 2048 and all(i in vocab for i in ids) for ids in vectors.values()), 'token probes')
        bundle = json.dumps(vectors, sort_keys=True).encode()
        result.update(score_ties=ties, merges_checked=len(ids), probes_sha256=sha(bundle),
                      probes=len(vectors), disposition='GUEST_DIAGNOSTIC_ONLY')
        (OUT / 'probe-vectors.json').write_bytes(bundle)
        (OUT / 'nanbeige.jinja').write_bytes(template)
    return result


if __name__ == '__main__':
    raw = BASELINE.read_bytes()
    require(sha(raw) == BASE_SHA, 'baseline')
    record = {key: inspect(model, key) for key, model in json.loads(raw)['models'].items()}
    (OUT / 'token-audit.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record))

