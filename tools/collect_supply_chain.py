"""Read-only official upstream metadata collection; does not install or execute downloads."""
from __future__ import annotations
import concurrent.futures, datetime, hashlib, json, pathlib, urllib.request, urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence' / 's0-02' / 'upstream'
SOURCES = {
    'litellm-pypi': 'https://pypi.org/pypi/litellm/json',
    'litellm-release': 'https://api.github.com/repos/BerriAI/litellm/releases/latest',
    'llama-swap-release': 'https://api.github.com/repos/mostlygeek/llama-swap/releases/latest',
    'llama-cpp-release': 'https://api.github.com/repos/ggml-org/llama.cpp/releases/latest',
    'inspect-ai-pypi': 'https://pypi.org/pypi/inspect-ai/json',
    'dbos-pypi': 'https://pypi.org/pypi/dbos/json',
    'pyyaml-pypi': 'https://pypi.org/pypi/PyYAML/json',
    'uv-release': 'https://api.github.com/repos/astral-sh/uv/releases/latest',
    'cosign-release': 'https://api.github.com/repos/sigstore/cosign/releases/latest',
    'syft-release': 'https://api.github.com/repos/anchore/syft/releases/latest',
    'grype-release': 'https://api.github.com/repos/anchore/grype/releases/latest',
    'otel-release': 'https://api.github.com/repos/open-telemetry/opentelemetry-collector-releases/releases/latest',
    'toolhive-release': 'https://api.github.com/repos/stacklok/toolhive/releases/latest',
    'srt-npm': 'https://registry.npmjs.org/@anthropic-ai/sandbox-runtime/latest',
    'nanbeige-hf': 'https://huggingface.co/api/models/Nanbeige/Nanbeige4.3-3B-GGUF?blobs=true',
    'litellm-incident-march': 'https://api.github.com/repos/BerriAI/litellm/issues/24518',
    'litellm-incident-october': 'https://docs.litellm.ai/blog/security-incident-oct-21-2026',
}

def fetch(name, url):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'hexGenieOS-S0-02-evidence', 'Accept':'application/json'})
        with urllib.request.urlopen(req, timeout=45) as r:
            data = r.read()
            suffix = '.json' if 'json' in r.headers.get('Content-Type', '') else '.txt'
            target = OUT / (name + suffix)
            target.write_bytes(data)
            return {'name': name, 'url': url, 'checked_at': stamp, 'http_status':r.status,
                    'path':str(target), 'sha256':hashlib.sha256(data).hexdigest(), 'bytes':len(data)}
    except Exception as exc:
        return {'name':name, 'url':url, 'checked_at':stamp, 'error':str(exc)}

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda pair: fetch(*pair), SOURCES.items()))
    (OUT / 'index.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    for result in results:
        print(json.dumps(result))

if __name__ == '__main__': main()
