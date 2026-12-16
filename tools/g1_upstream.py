"""Static G1 evidence only. Read pinned public metadata and local GGUF headers, never tensors."""
import hashlib
import json
from pathlib import Path
import struct
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'ledger/overseer/packets/HX-MASTER/a2/admission-a.json'
BASE_SHA = '97c0e9751291a5a060d283e93a54716ad94a7cd6c9b234c2c9fc0c86bab82d71'
PINS = {
    'Nanbeige/Nanbeige4.3-3B': ('2840e39d4ab71e0b7fc34c9ee2b3acfcae134a12', {
        'config.json': (1063, '350d5eb349adc6b8c55d9cea729680357742bca0f272436e69d13fa6d7c5393d'),
        'tokenizer_config.json': (11033, '91f4aec9f1fafb9924659bc3d843130bd3b092418327f31a998156aa07aa44b7'),
        'tokenizer.json': (18450979, '1d858a0fc007f22af6ae18bfa1ae52d30e398aa9cd1ea06e7777176869346a3f'),
    }),
    'openai/gpt-oss-20b': ('6cee5e81ee83917806bbde320786a8fb61efebee', {
        'config.json': (1806, '3a2a26ded679375b7928ddeca59764df7cea83220c1961035f6d6e232659e9ce'),
        'tokenizer_config.json': (4200, '9279e942392b742d633c7adbb89ebe002c98399db8926a7af5125c726f404070'),
        'tokenizer.json': (27868174, '0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3'),
        'chat_template.jinja': (16738, 'a4c9919cbbd4acdd51ccffe22da049264b1b73e59055fa58811a99efbd7c8146'),
    }),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check_url(url):
    parsed = urlsplit(url)
    require(parsed.scheme == 'https' and parsed.netloc in (
        'huggingface.co', 'us.aws.cdn.hf.co', 'cas-bridge.xethub.hf.co'
    ), 'unapproved metadata origin')


class PinnedRedirect(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get_bytes(repo, file):
    revision, files = PINS[repo]
    size, digest = files[file]
    url = f'https://huggingface.co/{repo}/resolve/{revision}/{file}'
    check_url(url)
    with build_opener(ProxyHandler({}), PinnedRedirect()).open(url, timeout=20) as response:
        require(response.status == 200, 'missing upstream metadata')
        data = response.read(size + 1)
    require(len(data) == size and sha(data) == digest, 'metadata pin mismatch: ' + file)
    return data


def read_metadata(stream):
    """Read only the KV directory, using the same tokenizer digest as Session 15."""
    def take(n):
        require(0 <= n <= 32 << 20 and stream.tell() + n <= 64 << 20, 'GGUF bound')
        data = stream.read(n)
        require(len(data) == n, 'truncated GGUF')
        return data

    def num(fmt):
        return struct.unpack('<' + fmt, take(struct.calcsize('<' + fmt)))[0]

    def string():
        return take(num('Q'))

    def value(kind):
        if kind == 8:
            return string()
        if kind == 9:
            element, count = num('I'), num('Q')
            require(element != 9 and count <= 1000000, 'GGUF array limit')
            return [value(element) for _ in range(count)]
        return num({0:'B', 1:'b', 2:'H', 3:'h', 4:'I', 5:'i', 6:'f', 7:'?', 10:'Q', 11:'q', 12:'d'}[kind])

    require(take(4) == b'GGUF' and num('I') == 3, 'wrong GGUF version')
    tensors, count = num('Q'), num('Q')
    require(0 < tensors < 100000 and 0 < count < 4096, 'GGUF count')
    digest = hashlib.sha256()
    kv = {}
    for _ in range(count):
        start = stream.tell()
        key = string().decode()
        require(key not in kv, 'duplicate GGUF key')
        kv[key] = value(num('I'))
        if key.startswith('tokenizer.') and not key.startswith('tokenizer.chat_template'):
            end = stream.tell()
            stream.seek(start)
            digest.update(take(end - start))
    return kv, digest.hexdigest()


def verify_header(kv, model):
    arch = model['architecture']
    require(kv['general.architecture'] == arch.encode(), 'GGUF architecture changed')
    for key, expected in (
        ('tokenizer.ggml.bos_token_id', model['ids']['bos']),
        ('tokenizer.ggml.eos_token_id', model['ids']['eos']),
        (arch + '.context_length', model['context']),
    ):
        value = kv.get(key)
        require(type(value) is int and value == expected, 'GGUF mismatch: ' + key)


def explicit_tokens(tokenizer, capacity):
    vocabulary = {}

    def insert(idx, content):
        require(type(idx) is int and 0 <= idx < capacity, 'invalid token index')
        require(isinstance(content, str), 'invalid token text')
        require(vocabulary.setdefault(idx, content) == content, 'conflicting token')

    for content, idx in tokenizer['model']['vocab'].items():
        insert(idx, content)
    for entry in tokenizer['added_tokens']:
        insert(entry['id'], entry['content'])
    return vocabulary


def inspect(model):
    repo = model['base_model']
    revision, pins = PINS[repo]
    config = json.loads(get_bytes(repo, 'config.json'))
    settings = json.loads(get_bytes(repo, 'tokenizer_config.json'))
    tokenizer = json.loads(get_bytes(repo, 'tokenizer.json'))
    template = (get_bytes(repo, 'chat_template.jinja') if 'chat_template.jinja' in pins
                else settings['chat_template'].encode())
    path = Path(model['path'])
    require(path.stat().st_size == model['size_bytes'], 'GGUF size changed')
    with path.open('rb') as stream:
        kv, digest = read_metadata(stream)
    local = kv['tokenizer.chat_template']
    tokens = kv['tokenizer.ggml.tokens']
    require(digest == model['tokenizer_metadata_sha256'] and sha(local) == model['template_sha256'],
            'GGUF metadata changed since Session 15')
    verify_header(kv, model)
    vocabulary = explicit_tokens(tokenizer, len(tokens))
    mismatch = sorted(i for i, text in vocabulary.items() if tokens[i] != text.encode())
    ids = {}
    for role in ('bos','eos'):
        name = role + '_token'
        idx, = [i for i, text in vocabulary.items() if text == settings[name]]
        require(config.get(name + '_id', idx) == idx, 'inconsistent special token')
        ids[role] = idx
    return dict(repository=repo, revision=revision,
                upstream_files={k:dict(bytes=v[0], sha256=v[1]) for k,v in pins.items()},
                gguf_revision=model['revision'], gguf_tokenizer_metadata_sha256=digest,
                template_sha256=sha(template), gguf_template_sha256=sha(local),
                template_equal=template == local,
                future_final_message_guard=dict(upstream=b'not future_final_message.found' in template,
                                                gguf=b'not future_final_message.found' in local),
                ids=ids, ids_equal=ids == model['ids'], vocab_size=config['vocab_size'],
                capacity_equal=len(tokens) == config['vocab_size'],
                context=config['max_position_embeddings'], context_equal=config['max_position_embeddings'] == model['context'],
                explicit_token_count=len(vocabulary), unspecified_slots=len(tokens)-len(vocabulary),
                token_mismatch_count=len(mismatch), first_mismatch_ids=mismatch[:8],
                activation='BLOCKED')


def main():
    baseline = BASELINE.read_bytes()
    require(sha(baseline) == BASE_SHA, 'unexpected baseline')
    print(json.dumps(dict(
        work_id='G1-UPSTREAM', source_sha256=BASE_SHA, status='STATIC_COMPARISON_ONLY',
        upstream_pin_basis='Anonymous HTTPS from named upstream repositories. No signature verification.',
        models={k:inspect(m) for k,m in json.loads(baseline)['models'].items()},
        limits=['Header comparison only. No tensor rehash, model load, template evaluation or inference.',
                'Tokenizer behavior, template review, CPU isolation, HIVE completion and failover remain unproved.'],
    ), indent=2))


if __name__ == '__main__':
    main()
