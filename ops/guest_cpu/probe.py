"""Run only on the guest's read-only test media in a fresh, offline Fedora VM."""
from pathlib import Path
import errno
import hashlib
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import struct
import tempfile
import time

GUEST = Path('/opt/hx')
PORT = 18887
MODEL = '13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8'
TEMPLATE = 'f2b1e2a1be25d277e8c903a2aa4d69ca5fd8a0fcb37d4792088e72426df5b91c'
VECTORS = '4ce710b4694fbefbad478ecc8c307d42fb044e672b644eee0eb48b12fdc7de30'
REFERENCE = '1102aeae47e5dbfce07badfaa56c55da6c9fa8f2cc461c6b42e3012c2cfd9aed'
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
    for name, digest in [('model.gguf', MODEL), ('template.jinja', TEMPLATE), ('vectors.json', VECTORS), ('official.json', REFERENCE)]:
        p = GUEST / name
        need(p.resolve() == p and p.is_file() and p.stat().st_nlink == 1)
        if name == 'model.gguf':
            need(p.stat().st_uid == 0 and p.stat().st_mode & 0o777 == 0o444)
        with p.open('rb') as f:
            need(hashlib.file_digest(f, 'sha256').hexdigest() == digest)
    state.update(hashes=True, stage=3)


def query(route, data=None, timeout=5, *, key, denied=False):
    conn = http.client.HTTPConnection('127.0.0.1', PORT, timeout=timeout)
    try:
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Authorization'] = 'Bearer ' + key
        if data is None:
            conn.request('GET', route, headers=headers)
        else:
            conn.request('POST', route, json.dumps(data), headers)
        response = conn.getresponse()
        raw = response.read(262145)
        need(len(raw) <= 262144)
        state['http'] = response.status
        if denied:
            need(response.status in (401, 403))
            return None
        if response.status == 503 and route == '/health':
            return {}
        need(response.status == 200)
        return json.loads(raw)
    finally:
        conn.close()


def official_fixture(raw):
    need(hashlib.sha256(raw).hexdigest() == REFERENCE)
    ref = json.loads(raw)
    need(ref['template'] == TEMPLATE and len(ref['ids']) == 36 and ref['ids'][:2] == [166100, 8481])
    need(all(type(i) is int and 0 <= i < 166107 for i in ref['ids']))
    return ref['text'], ref['ids']


def read_slot(stream):
    # Pinned b12977 src/llama-context.cpp state_seq_save_file (GGSQ v4),
    # tools/server/server-common.cpp server_tokens::serialize (v1, no media).
    magic, version, packed, marker, format_id, count = struct.unpack('<6I', stream.read(24))
    need((magic, version, marker, format_id) == (0x67677371, 4, 0xffffffff, 1))
    need(36 <= count <= 52 and packed == count + 4)
    ids = list(struct.unpack('<' + str(count) + 'I', stream.read(count * 4)))
    need(stream.read(4) == bytes(4))
    return ids


def validate_render(prompt, expected, ids, effective):
    need(prompt in (expected, expected.removeprefix('<|im_start|>')))
    need(type(effective) is list and all(type(i) is int for i in effective) and effective == ids)


def probe():
    guard()
    need(any(m.split()[1:3] == ['/opt/hx', 'tmpfs'] for m in Path('/proc/mounts').read_text().splitlines()))
    with tempfile.TemporaryDirectory(dir=GUEST) as folder:
        import functools
        key = secrets.token_hex(32)
        auth = Path(folder) / 'auth'
        with auth.open('x') as file:
            auth.chmod(0o600)
            file.write(key + '\n')
        slots = Path(folder) / 'slots'
        slots.mkdir(mode=0o700)
        with tempfile.TemporaryFile(dir=folder) as log:
            run_worker(slots, auth, key, functools.partial(query, key=key), log)
    need(not Path(folder).exists())
    state['slot_erased'] = True


def run_worker(slots, auth, key, call, log):
    env = dict(HOME='/opt/hx', PATH='/usr/bin:/bin', LANG='C.UTF-8', LD_LIBRARY_PATH='/opt/hx',
               OMP_NUM_THREADS='2', GGML_CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1')
    args = ['./llama-server', '-m', 'model.gguf', '--alias', 'a2-nanbeige', '--offline',
            '--api-key-file', str(auth), '--host', '127.0.0.1', '--port', str(PORT), '--no-webui', '--no-warmup',
            '--device', 'none', '--n-gpu-layers', '0', '--no-kv-offload', '--no-op-offload',
            '--override-kv', 'tokenizer.ggml.add_bos_token=bool:false',
            '--slots', '--slot-save-path', str(slots) + '/', '--fit', 'off', '-c', '4096', '-np', '1', '-t', '2', '-n', '128', '--jinja',
            '--chat-template-file', 'template.jinja', '--chat-template-kwargs', '{"enable_thinking":false}']
    with socket.socket() as s:
        s.bind(('127.0.0.1', PORT))
    pid = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            need(pid.poll() is None)
            try:
                if call('/health').get('status') == 'ok':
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
        for token in ('', 'invalid'):
            query('/v1/chat/completions', dict(model='a2-nanbeige', messages=[]), key=token, denied=True)
        state['auth_denied'] = True
        props = call('/props')
        state['parallel'] = props.get('total_slots', -1)
        state['ctx'] = props['default_generation_settings']['n_ctx']
        need(state['parallel'] == 1 and state['ctx'] == 4096)
        state['stage'] = 5
        vectors = json.loads(Path('vectors.json').read_bytes())
        state['tokenizer_matches'] = 0
        for prompt, expected in vectors.items():
            tokens = call('/tokenize', dict(content=prompt, add_special=False, parse_special=False))['tokens']
            state['tokenizer_matches'] += int(tokens == expected)
        need(state['tokenizer_matches'] == 8)
        state['stage'] = 6
        messages = [dict(role='system', content='Answer briefly.'), dict(role='user', content=QUESTION)]
        expected, exact = official_fixture(Path('official.json').read_bytes())
        request = dict(messages=messages, add_generation_prompt=True,
                       chat_template_kwargs=dict(enable_thinking=False))
        prompt = call('/apply-template', request)['prompt']
        need(type(prompt) is str and 0 < len(prompt) < 1024)
        state['render_len'] = len(prompt)
        state['render_exact'] = prompt == expected
        state['bos_elided'] = prompt == expected.removeprefix('<|im_start|>')
        need(state['render_exact'] or state['bos_elided'])
        state['fixed_ids'] = False
        state['runtime_bos_override'] = True
        state['template_match'] = False
        def tokenize(text, special):
            return call('/tokenize', dict(content=text, add_special=special, parse_special=True))['tokens']
        official = tokenize(expected, False)
        auto = tokenize(prompt, True)
        state['official_tokens_equal'] = official == exact
        state['auto_tokens_equal'] = auto == exact
        state['auto_token_count'] = len(auto)
        state['second_token'] = auto[1] if len(auto) > 1 else -1
        validate_render(expected, expected, exact, official)
        validate_render(prompt, expected, exact, auto)
        state['input'] = len(exact)
        state['stage'] = 7
        start = time.monotonic()
        # The model receives messages, never a prefilled array of token IDs.
        response = call('/v1/chat/completions', dict(**request, model='a2-nanbeige', max_tokens=16,
                         temperature=0, stream=False, seed=1, cache_prompt=True, id_slot=0), timeout=30)
        state['elapsed_ms'] = int((time.monotonic() - start) * 1000)
        state['output'] = response['usage']['completion_tokens']
        state['prompt_count'] = response['usage']['prompt_tokens']
        need(0 < state['output'] <= 16 and state['prompt_count'] == len(exact))
        state['stage'] = 8
        call('/slots/0?action=save', dict(filename='receipt.bin'))
        with (slots / 'receipt.bin').open('rb') as stream:
            actual = read_slot(stream)
        state['slot_size'] = len(actual)
        state['slot_tokens_equal'] = actual[:len(exact)] == exact
        need(state['slot_tokens_equal'])
        state['template_match'] = True
        state['stage'] = 9
        need(response['choices'][0]['message']['content'].strip() == '4')
        state.update(answer_equal=True, stage=10)
        # Load only the immutable, hash-bound module supplied on the guest medium.
        sys.path.insert(0, str(GUEST))
        import trials
        trials.run(PORT, key, state)
        status = (proc / 'status').read_text().splitlines()
        state['peak_rss_kib'] = int(next(v for v in status if v.startswith('VmHWM:')).split()[1])
        state['stage'] = 11
    finally:
        if pid.poll() is None:
            pid.terminate()
        try:
            pid.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            pid.kill()
            pid.communicate()
        log.seek(0)
        logs = log.read(1048577)
        need(len(logs) <= 1048576)
        state['cpu_buffer_log'] = b'CPU' in logs and b'buffer size' in logs
        state['zero_offload_log'] = b'offloaded 0/' in logs
        state.update(worker_exit=pid.returncode, missing_lib=b'cannot open shared object' in logs,
                     unsupported=b'unknown model architecture' in logs, bad_arg=b'invalid argument' in logs,
                     libgomp=b'libgomp.so.1' in logs, model_error=b'failed to load model' in logs)
    try:
        call('/v1/chat/completions', dict(**request, model='a2-nanbeige', max_tokens=16))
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

