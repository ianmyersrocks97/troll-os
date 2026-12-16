"""Bind guest CPU media to the existing S0-02 model pin. Never load weights."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from admit_model import admit, check_no_links
from g1_upstream import BASELINE, BASE_SHA, require, sha

PIN = ROOT / 'pins.yaml'
OUT = ROOT / 'artifacts'
EVIDENCE = Path('D:/Plans/hexGenieOS')


def stage():
    raw = BASELINE.read_bytes()
    require(sha(raw) == BASE_SHA, 'admission baseline mismatch')
    source = json.loads(raw)
    require(sha(PIN.read_bytes()) == source['source'], 'S0-02 pin mismatch')
    pins = json.loads(PIN.read_bytes())
    baseline = source['models']['nanbeige']
    path = Path(baseline['path'])
    result = admit(path, PIN, model_id='nanbeige')
    require(all(result[k] == baseline[k] for k in result), 'S0-02 identity changed')
    pin = pins['models']['nanbeige']
    publisher = (EVIDENCE / pin['evidence']).read_bytes()
    require(sha(publisher) == baseline['publisher_metadata'], 'publisher digest')
    evidence = json.loads(publisher)
    sibling, = [row for row in evidence['siblings'] if row['rfilename'] == path.name]
    require(evidence['id'] == pin['repository'] and evidence['sha'] == pin['revision'] and
            evidence['cardData']['license'] == pin['license'] == 'apache-2.0' and
            sibling['lfs']['sha256'] == result['sha256'] and sibling['size'] == result['size_bytes'],
            'publisher pin mismatch')
    check_no_links(OUT)
    require(shutil.disk_usage(OUT).free > 150_000_000_000 + result['size_bytes'] + 512, 'disk floor')
    disk = OUT / 'nanbeige.raw'
    padding = -result['size_bytes'] % 512
    if not disk.exists():
        with path.open('rb') as original, disk.open('xb') as output:
            shutil.copyfileobj(original, output, length=4 << 20)
            output.write(bytes(padding))
    check_no_links(disk)
    require(disk.stat().st_size == result['size_bytes'] + padding, 'wrong disk length')
    h = hashlib.sha256()
    remaining = result['size_bytes']
    with disk.open('rb') as f:
        while remaining:
            chunk = f.read(min(4 << 20, remaining))
            require(chunk, 'truncated model')
            remaining -= len(chunk)
            h.update(chunk)
        require(h.hexdigest() == result['sha256'] and f.read(padding + 1) == bytes(padding), 'readback failed')
    h.update(bytes(padding))
    return dict(admit=result, media_sha256=h.hexdigest(), zero_pad=padding, model_loaded=False)


if __name__ == '__main__':
    record = stage()
    (OUT / 'cpu-media.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record))

