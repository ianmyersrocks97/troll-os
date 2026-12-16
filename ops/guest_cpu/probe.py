"""Run only on the guest's read-only test media in a fresh, offline Fedora VM."""
from pathlib import Path
import errno
import hashlib
import http.client
import json
import os
import socket
import subprocess
import sys
import time

GUEST = Path('/opt/hx')
PORT = 18887
MODEL = '13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8'
TEMPLATE = 'f2b1e2a1be25d277e8c903a2aa4d69ca5fd8a0fcb37d4792088e72426df5b91c'
VECTORS = '4ce710b4694fbefbad478ecc8c307d42fb044e672b644eee0eb48b12fdc7de30'
QUESTION = 'What is 2 + 2? Reply with only the digit.'
state = {'stage': 0}


def need(value):
    if not value:
        raise ValueError('CPU proof failed closed')


def guard():
    need(sys.platform == 'linux' and Path.cwd() == GUEST and os.getuid() == os.geteuid() == 1000)
    need('VERSION_ID=44' in Path('/etc/os-release').read_text())
    need(all(Path('/sys/block', disk, 'ro').read_text().strip() == '1' for disk in ['vdc', 'vdd']))
    need([p.name for p in Path('/sys/class/net').iterdir()] == ['lo'])
    need(len(Path('/proc/net/route').read_text().splitlines()) == 1)
    need(not any(p in Path('/proc/mounts').read_text() for p in (' 9p ', ' virtiofs ', ' drvfs ', ' cifs ', ' nfs ')))
    need(not Path('/dev/dri').exists() and not list(Path('/dev').glob('nvidia*')))
    state.update(offline=True, no_gpu=True, stage=1)
    canary = GUEST / 'private-canary'
    need(canary.is_file() and canary.stat().st_uid == 0 and canary.stat().st_size == 32)
    try:
        canary.read_bytes()
    except PermissionError:
        state['file_denied'] = True
    else:
        raise ValueError('file canary')
    # Documentation-only TEST-NET address. No DNS, redirects, proxy or route.
    url = http.client.HTTPConnection('192.0.2.1', 80, timeout=1)
    try:
        url.request('GET', '/synthetic-canary')
    except OSError as exc:
        need(exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EACCES, errno.EPERM))
        state['url_denied'] = True
    else:
        raise ValueError('URL canary')
    finally:
        url.close()
    state['stage'] = 2
    for name, digest in [('model.gguf', MODEL), ('template.jinja', TEMPLATE), ('vectors.json', VECTORS)]:
        p = GUEST / name
        need(p.resolve() == p and p.is_file() and p.stat().st_nlink == 1)
        if name == 'model.gguf':
            need(p.stat().st_uid == 0 and p.stat().st_mode & 0o777 == 0o444)
        with p.open('rb') as f:
            need(hashlib.file_digest(f, 'sha256').hexdigest() == digest)
    state.update(hashes=True, stage=3)


def query(route, data=None, timeout=5):
    conn = http.client.HTTPConnection('127.0.0.1', PORT, timeout=timeout)
    try:
        if data is None:
            conn.request('GET', route)
        else:
            conn.request('POST', route, json.dumps(data), {'Content-Type': 'application/json'})
        response = conn.getresponse()
        raw = response.read(262145)
        need(len(raw) <= 262144)
        state['http'] = response.status
        if response.status == 503 and route == '/health':
            return {}
        need(response.status == 200)
        return json.loads(raw)
    finally:
        conn.close()


def probe():
    guard()
    env = dict(HOME='/opt/hx', PATH='/usr/bin:/bin', LANG='C.UTF-8', LD_LIBRARY_PATH='/opt/hx',
               OMP_NUM_THREADS='2', GGML_CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1')
    args = ['./llama-server', '-m', 'model.gguf', '--alias', 'a2-nanbeige', '--offline',
            '--host', '127.0.0.1', '--port', str(PORT), '--no-webui', '--no-warmup',
            '--device', 'none', '--n-gpu-layers', '0', '--no-kv-offload', '--no-op-offload',
            '--fit', 'off', '-c', '4096', '-np', '1', '-t', '2', '-n', '128', '--jinja',
            '--chat-template-file', 'template.jinja', '--chat-template-kwargs', '{"enable_thinking":false}']
    with socket.socket() as s:
        s.bind(('127.0.0.1', PORT))
    pid = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            need(pid.poll() is None)
            try:
                if query('/health').get('status') == 'ok':
                    break
            except (ConnectionRefusedError, ConnectionResetError):
                pass
            time.sleep(.1)
        else:
            raise TimeoutError()
        state['stage'] = 4
        need(pid.poll() is None)
        proc = Path('/proc', str(pid.pid))
        inherited = (proc / 'environ').read_bytes().strip(b'\0').split(b'\0')
        need(set(inherited) == {f'{k}={v}'.encode() for k,v in env.items()})
        state['clean_env'] = True
        props = query('/props')
        state['parallel'] = props.get('total_slots', -1)
        state['ctx'] = props['default_generation_settings']['n_ctx']
        need(state['parallel'] == 1 and state['ctx'] == 4096)
        state['stage'] = 5
        vectors = json.loads(Path('vectors.json').read_bytes())
        state['tokenizer_matches'] = 0
        for prompt, expected in vectors.items():
            tokens = query('/tokenize', dict(content=prompt, add_special=False, parse_special=False))['tokens']
            state['tokenizer_matches'] += int(tokens == expected)
        need(state['tokenizer_matches'] == 8)
        state['stage'] = 6
        messages = [dict(role='system', content='Answer briefly.'), dict(role='user', content=QUESTION)]
        # One independent, hand-rendered fixture from the pinned template's text-only
        # branch. IDs produced by tokenizers 0.23.3 with no extra special tokens.
        expected = '<|im_start|>system\nAnswer briefly.<|im_end|>\n<|im_start|>user\n' + QUESTION + '<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n'
        exact = [166100, 8481, 13, 29214, 20089, 152361, 166101, 13, 166100, 2714, 13, 3512,
                 322, 152343, 152375, 670, 152343, 152375, 152470, 18550, 358, 849, 269,
                 12193, 152361, 166101, 13, 166100, 66354, 13, 166103, 13, 13, 166104, 13, 13]
        need(hashlib.sha256(expected.encode()).hexdigest() ==
             '68a3809652fe0e62217b9b02b1681fefeeec30dd43d790ba124e4f6849da18ca')
        request = dict(messages=messages, add_generation_prompt=True,
                       chat_template_kwargs=dict(enable_thinking=False))
        prompt = query('/apply-template', request)['prompt']
        need(type(prompt) is str and 0 < len(prompt) < 1024)
        state['render_len'] = len(prompt)
        state['render_exact'] = prompt == expected
        state['bos_elided'] = prompt == expected.removeprefix('<|im_start|>')
        state['has_think_end'] = '</think>' in prompt
        digest = hashlib.sha256(prompt.encode()).hexdigest()
        for i in range(8):
            state[f'render_hash_{i}'] = int(digest[8*i:8*i+8], 16)
        def tokenize(text, special):
            return query('/tokenize', dict(content=text, add_special=special, parse_special=True))['tokens']
        official = tokenize(expected, False)
        auto = tokenize(prompt, True)
        state['official_tokens_equal'] = official == exact
        state['auto_tokens_equal'] = auto == exact
        state['auto_token_count'] = len(auto)
        state['bos_first'] = auto[:1] == [166100]
        state['second_token'] = auto[1] if len(auto) > 1 else -1
        # Pinned common/chat.cpp strips an initial BOS if GGUF add_bos is true.
        # A stripped render is valid ONLY when the complete input IDs still agree.
        state['template_match'] = (state['render_exact'] or state['bos_elided']) and auto == exact
        state['input'] = len(exact)
        need(0 < len(exact) <= 2048)
        state['stage'] = 7
        start = time.monotonic()
        if state['template_match']:
            state['fixed_ids'] = False
            response = query('/v1/chat/completions', dict(**request, model='a2-nanbeige', max_tokens=16,
                             temperature=0, stream=False, seed=1), timeout=30)
            state['output'] = response['usage']['completion_tokens']
            need(response['usage']['prompt_tokens'] == len(exact))
            text = response['choices'][0]['message']['content']
        else:
            # Never use mismatched rendered text. Probe the CPU separately with
            # only the exact fixed official input IDs. No HIVE or chat activation.
            state['fixed_ids'] = True
            response = query('/completion', dict(prompt=exact, n_predict=16, temperature=0,
                             stream=False, seed=1, cache_prompt=False), timeout=30)
            state['output'] = response['tokens_predicted']
            need(response['tokens_evaluated'] == len(exact))
            text = response['content']
        state['elapsed_ms'] = int((time.monotonic() - start) * 1000)
        need(0 < state['output'] <= 16)
        need(text.strip() == '4')
        state.update(answer_equal=True, stage=8)
    finally:
        if pid.poll() is None:
            pid.terminate()
        try:
            _, logs = pid.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            pid.kill()
            _, logs = pid.communicate()
        state.update(worker_exit=pid.returncode, missing_lib=b'cannot open shared object' in logs,
                     unsupported=b'unknown model architecture' in logs, bad_arg=b'invalid argument' in logs,
                     libgomp=b'libgomp.so.1' in logs, model_error=b'failed to load model' in logs)
    try:
        query('/health')
    except ConnectionRefusedError:
        state['disabled_refused'] = True
    else:
        raise ValueError('backend still running')


if __name__ == '__main__':
    try:
        probe()
    except Exception as exc:
        state.update(error_code=getattr(exc, 'errno', None) or -1, success=False)
    else:
        state['success'] = True
    print(json.dumps(state))
    sys.exit(0 if state['success'] else 2)

