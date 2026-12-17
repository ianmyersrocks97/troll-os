"""Build inert, deterministic CPU-only tar for W14-GUEST. No library execution."""
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify import TEMPLATE, OUT, require, sha


def package(out=OUT):
    pin = json.loads((HERE / 'pins.yaml').read_bytes())
    asset = pin['llama.cpp']
    manifest = Path('D:/Plans/hexGenieOS/evidence/s0-02/upstream/llama-cpp-b12977.json').read_bytes()
    require(sha(manifest) == asset['manifest_sha256'], 'upstream manifest')
    row, = [r for r in json.loads(manifest)['assets'] if r['browser_download_url'] == asset['url']]
    source = out / row['name']
    require(row['digest'] == 'sha256:' + asset['sha256'] and row['size'] == source.stat().st_size
            and sha(source.read_bytes()) == asset['sha256'], 'wrong runtime')
    audit = json.loads((out / 'token-audit.json').read_bytes())['nanbeige']
    require(audit['official_template'] == audit['gguf_template'] == TEMPLATE and
            audit['disposition'] == 'GUEST_DIAGNOSTIC_ONLY', 'template not bound')
    media = json.loads((out / 'cpu-media.json').read_bytes())
    require(media['media_sha256'] == pin['media_sha256'] and media['admit']['sha256'] == pin['model_sha256'], 'media')
    blobs = {'trials.py': (HERE / 'trials.py').read_bytes().replace(b'\r\n', b'\n'),
             'probe.py': (HERE / 'probe.py').read_bytes().replace(b'\r\n', b'\n'),
             'run.sh': b'exec /usr/bin/python3 -IB /opt/hx/probe.py\n',
             'template.jinja': (out / 'nanbeige.jinja').read_bytes(),
             'official.json': (out / 'official-prompt.json').read_bytes(),
             'vectors.json': (out / 'probe-vectors.json').read_bytes()}
    require(sha(blobs['template.jinja']) == TEMPLATE and sha(blobs['vectors.json']) == pin['probes_sha256'], 'probe')
    require(sha(blobs['official.json']) == pin['reference_sha256'], 'official prompt vector')
    files = {'LICENSE', 'llama-server', 'libllama-server-impl.so', 'libggml-base.so.1.2.0',
             'libggml.so.1.2.0', 'libllama-common.so.1.1.1', 'libllama.so.1.1.1', 'libmtmd.so.1.1.1'}
    with tarfile.open(source) as t:
        for m in t:
            name = m.name.removeprefix('llama-b12977/')
            if name in files or re.fullmatch(r'libggml-cpu-[a-z0-9]+\.so', name):
                require(m.isfile() and m.size < 16_000_000, 'bad ELF member')
                dest = re.sub(r'\.so\.1\.\d+\.\d+$', '.so.1', name)
                require(dest not in blobs, 'duplicate file')
                blobs[dest] = t.extractfile(m).read()
                files.discard(name)
    require(not files and 'libggml-cpu-x64.so' in blobs, 'incomplete binary set')
    dst = out / 'cpu-trials.tar'
    with tarfile.open(dst, 'x') as output:
        for name, data in sorted(blobs.items()):
            entry = tarfile.TarInfo(name)
            entry.mode = 0o755 if name in ('llama-server', 'run.sh') else 0o644
            entry.size = len(data)
            output.addfile(entry, io.BytesIO(data))
    return dict(payload_sha256=sha(dst.read_bytes()), size=dst.stat().st_size,
                files={k: sha(v) for k,v in blobs.items()})


if __name__ == '__main__':
    record = package()
    (OUT / 'cpu-trials.json').write_text(json.dumps(record, indent=2))
    print(record['payload_sha256'], record['size'])
