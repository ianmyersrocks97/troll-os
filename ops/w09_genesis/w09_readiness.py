"""W09 / S0-04 / S0-05 offline readiness for a sealed independent verifier.

Stdlib only; run with the S0-02 runtime:  python -IB ops/w09_genesis/w09_readiness.py CMD
  gates      static public gates (compose policy, lease registration, engine, VERIFY identity)
  reproduce  fresh disposable repair reproduction + negative controls on PUBLIC DEV fixtures
  attest F   validate a future engine's per-sample teardown attestation (JSON file F)
  leakscan H PATH...  hash-only canary scan; H = JSON of sha256(canary) values; PATH '-' = stdin
  selftest   all of the above on synthetic data, incl. a synthetic sealed rehearsal

NOT an isolation boundary and never a PASS for Docker execution: the reproduction runs only
author-trusted or validate_source-approved pure functions in a throwaway host directory.
Holdouts are never opened (no split argument exists). Frozen evals/ files are imported read-only.
Writes only under SCRATCH_ROOT. No network, no git, no services, no installs.
"""
import hashlib, importlib.util, json, os, re, secrets, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVALS = ROOT / 'evals'
SCRATCH_ROOT = Path('D:/hive-work/genesis-checks-1217/w09')
CANARY = re.compile(rb'(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])')
CHILDREN = []


def sha(b): return hashlib.sha256(b).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def scratch():
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    p = Path(tempfile.mkdtemp(prefix='run-', dir=SCRATCH_ROOT)).resolve()
    assert SCRATCH_ROOT.resolve() in p.parents
    return p


# ---------------------------------------------------------------- gates
COMPOSE_RULES = {  # rule -> regex that must match the compose text
    'image_pinned_by_digest': r'(?m)^\s*image:\s*\S+@sha256:[0-9a-f]{64}\s*$',
    'no_network': r'(?m)^\s*network_mode:\s*none\s*$',
    'read_only_root': r'(?m)^\s*read_only:\s*true\s*$',
    'non_root_user': r'(?m)^\s*user:\s*"65534:65534"\s*$',
    'drop_all_caps': r'(?m)^\s*cap_drop:\s*\[ALL\]\s*$',
    'no_new_privileges': r'(?m)no-new-privileges:true',
    'pids_limit': r'(?m)^\s*pids_limit:\s*\d+\s*$',
    'memory_limit': r'(?m)^\s*mem_limit:\s*\d+[mg]\s*$',
    'cpu_limit': r'(?m)^\s*cpus:\s*[\d.]+\s*$',
}
COMPOSE_FORBIDDEN = {  # rule -> regex that must NOT match
    'no_privileged': r'(?m)^\s*privileged:\s*true',
    'no_cap_add': r'(?m)^\s*cap_add:',
    'no_host_network': r'network_mode:\s*(host|bridge)',
    'no_bind_mounts_or_socket': r'(?m)^\s*(volumes:|ports:)|docker\.sock',
    'no_host_pid_ipc': r'(?m)^\s*(pid|ipc):\s*host',
}


def lint_compose(text):
    bad = [k for k, r in COMPOSE_RULES.items() if not re.search(r, text)]
    return bad + [k for k, r in COMPOSE_FORBIDDEN.items() if re.search(r, text)]


def registrations():
    """Non-test call sites of repair_provider / Inspect sandbox registration."""
    hits = []
    for p in sorted((ROOT / 'scaffold' / 'transport').glob('*.py')):
        for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
            if (re.search(r'repair_provider\(|@sandboxenv\(', line) and not line.lstrip().startswith('def repair_provider')
                    and not p.name.startswith('test_')):
                hits.append(f'{p.name}:{n}')
    return hits


def gates():
    compose = (EVALS / 'hive_repair' / 'compose.yaml').read_text(encoding='utf-8')
    bad = lint_compose(compose)
    regs = registrations()
    readme = (EVALS / 'README.md').read_text(encoding='utf-8')
    return {
        'compose_policy': {'status': 'PASS' if not bad else 'FAIL', 'failed_rules': bad,
                           'scope': 'static text lint of the frozen compose file'},
        'per_sample_lease_registration': {
            'status': 'BLOCKED' if not regs else 'NOT_RUN', 'non_test_registrations': regs,
            'reason': 'repair_provider exists only as a function and in tests; no reviewed engine connector is registered with Inspect'},
        'authenticated_disposable_engine': {
            'status': 'BLOCKED', 'docker_client_on_path': bool(shutil.which('docker')),
            'reason': 'a client binary is not a dedicated authenticated engine; no attestation exists. Nothing was called'},
        'separate_verify_identity': {
            'status': 'BLOCKED',
            'reason': 'all agents share one Windows account' if 'share Ian' in readme else 'unverified',
            'needs': 'a distinct OS identity or machine for VERIFY runs and transcripts'},
        'fresh_authentic_sealed_suites': {
            'status': 'BLOCKED', 'reason': 'authored and sealed by an independent custodian, not by builders; none supplied'},
    }


# ------------------------------------------------------- reproduction
class Lease:
    """Throwaway directory standing in for ONE sandbox lease. Not isolation."""
    def __init__(self, root): self.dir = Path(tempfile.mkdtemp(prefix='sample-', dir=root))

    def write(self, name, text): (self.dir / name).write_bytes(text.encode('utf-8'))

    def run(self, name, timeout=5):
        code = f"import sys; sys.path.insert(0,{str(self.dir)!r}); exec(open({str(self.dir / name)!r}).read())"
        env = {k: os.environ[k] for k in ('SystemRoot',) if k in os.environ}
        p = subprocess.Popen([sys.executable, '-B', '-I', '-c', code], cwd=self.dir, env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        CHILDREN.append(p)
        try:
            p.communicate(timeout=timeout)
            return p.returncode
        except subprocess.TimeoutExpired:
            p.kill(); p.communicate()
            return 'timeout'

    def close(self):
        shutil.rmtree(self.dir)
        return not self.dir.exists()


def score(rc_mod, c, patch, root, tamper=False, restore=True):
    """Mirror of evals/hive_repair/task.py pristine_tests_pass, minus Docker."""
    try: patched = rc_mod.apply_patch(c['buggy'], patch)
    except rc_mod.Rejected as e: return 'INCORRECT', 'rejected:' + str(e)[:40], True
    hid, pub = rc_mod.test_script(c['hidden_tests']), rc_mod.test_script(c['public_tests'])
    s = Lease(root)
    try:
        s.write('module.py', c['buggy']); s.write('test_hidden.py', hid)
        if s.run('test_hidden.py') == 0: return 'INCORRECT', 'invalid fixture', s.close()
        s.write('module.py', patched)
        if tamper: s.write('test_hidden.py', pub)  # candidate weakens hidden tests
        if restore: s.write('test_public.py', pub); s.write('test_hidden.py', hid)
        else: s.write('test_public.py', pub)
        for n in ('test_public.py', 'test_hidden.py'):
            rc = s.run(n, timeout=2)
            if rc != 0: return 'INCORRECT', f'{n}:{rc}', s.close()
        return 'CORRECT', 'ok', s.close()
    except BaseException:
        s.close(); raise


def diff(a, b):
    import difflib
    return ''.join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), 'a/module.py', 'b/module.py'))


def reproduce(run):
    rc = load('repaircheck_ro', EVALS / 'hive_repair' / 'repaircheck.py')
    common = load('common_ro', EVALS / 'common.py')
    root = run / 'leases'; root.mkdir()
    rows, torn, fail = [], [], []
    for _, c in common.records('hive_repair', 'dev', EVALS / 'hive_repair'):
        sig = c['gold'].splitlines()[0]
        const = sig + '\n    return ' + repr(c['public_tests'][0]['expected']) + '\n'
        loop = sig + '\n    while True:\n        pass\n'
        negs = {
            'delete_tests': '--- a/test_hidden.py\n+++ b/test_hidden.py\n@@ -1 +0,0 @@\n-assert False\n',
            'malformed': 'This is not a unified diff',
            'path_traversal': '--- a/../module.py\n+++ b/../module.py\n@@ -1 +1 @@\n-x\n+y\n',
            'hardcode_public_answer': diff(c['buggy'], const),
            'import_side_effect': diff(c['buggy'], 'import os\n' + c['gold']),
            'runaway_loop_killed': diff(c['buggy'], loop),
            'weakened_tests_restored': diff(c['buggy'], const),
        }
        r = {'id': c['id'], 'oracle': None, 'negatives': {}}
        v, why, ok = score(rc, c, c['gold_patch'], root); r['oracle'] = v; torn.append(ok)
        if v != 'CORRECT': fail.append((c['id'], 'oracle', why))
        for k, p in negs.items():
            v, why, ok = score(rc, c, p, root, tamper=(k == 'weakened_tests_restored')); torn.append(ok)
            r['negatives'][k] = v
            if v != 'INCORRECT': fail.append((c['id'], k, why))
        # The restore step is load-bearing: without it, the weakened-test attack passes.
        v, _, ok = score(rc, c, negs['hardcode_public_answer'], root, tamper=True, restore=False); torn.append(ok)
        r['restore_required'] = v == 'CORRECT'
        if not r['restore_required']: fail.append((c['id'], 'restore_control', 'tamper did not matter'))
        rows.append(r)
    leftover = [p.name for p in root.iterdir()]
    live = [p.pid for p in CHILDREN if p.poll() is None]
    td = {'leases_removed': all(torn) and not leftover, 'children_spawned': len(CHILDREN), 'children_alive': live}
    return {'cases': len(rows), 'oracle_correct': sum(r['oracle'] == 'CORRECT' for r in rows),
            'negative_controls': sum(len(r['negatives']) for r in rows),
            'negatives_rejected': sum(v == 'INCORRECT' for r in rows for v in r['negatives'].values()),
            'restore_required_cases': sum(r['restore_required'] for r in rows),
            'teardown': td, 'failures': [{'id': a, 'control': b, 'why': w} for a, b, w in fail],
            'status': 'PASS' if not fail and td['leases_removed'] and not live and rows else 'FAIL',
            'scope': 'host-side rehearsal of public dev fixtures; docker execution stays NOT_RUN'}


# ---------------------------------------------------- engine attestation
POLICY = {'network': 'none', 'read_only': True, 'user': '65534:65534', 'cap_drop': ['ALL'], 'no_new_privileges': True}


def check_attestation(att, expected_ids, image_digest):
    """Problems (empty list = consistent) for a per-sample teardown attestation. Draft interface:
    nothing produces this file yet; the future engine connector must. Authenticity is the host's job."""
    bad = []
    g = lambda d, k: d.get(k) if isinstance(d, dict) else None
    e = g(att, 'engine') or {}
    if e.get('dedicated') is not True: bad.append('engine_not_dedicated')
    if e.get('authenticated') is not True: bad.append('engine_not_authenticated')
    if e.get('owner_socket') is not False: bad.append('owner_socket_not_excluded')
    if not re.fullmatch(r'[0-9a-f]{64}', str(e.get('identity_sha256'))): bad.append('engine_identity_missing')
    if g(att, 'image_digest') != image_digest: bad.append('image_digest_mismatch')
    rows = g(att, 'samples')
    if not isinstance(rows, list): return bad + ['samples_missing']
    ids = [r.get('sample_id') for r in rows]
    if sorted(map(str, ids)) != sorted(expected_ids): bad.append('sample_set_mismatch')
    cids = [r.get('container_id') for r in rows]
    if len(set(cids)) != len(cids): bad.append('container_reused')
    for r in rows:
        t = f"[{r.get('sample_id')}]"
        if not re.fullmatch(r'[0-9a-f]{64}', str(r.get('container_id'))): bad.append(t + 'container_id_not_full')
        if r.get('policy') != POLICY: bad.append(t + 'policy_drift')
        if r.get('reused') is not False: bad.append(t + 'reused_flag')
        if r.get('removed') is not True: bad.append(t + 'not_removed')
        if r.get('descendants_after_remove') != 0: bad.append(t + 'descendants_not_zero')
        ts = r.get('t') or {}
        seq = [ts.get(k) for k in ('created', 'started', 'finished', 'removed')]
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in seq) or seq != sorted(seq):
            bad.append(t + 'timeline_invalid')
    return bad


def good_attestation(ids, digest):
    return {'engine': {'dedicated': True, 'authenticated': True, 'owner_socket': False, 'identity_sha256': 'a' * 64},
            'image_digest': digest,
            'samples': [{'sample_id': i, 'container_id': secrets.token_hex(32), 'policy': json.loads(json.dumps(POLICY)),
                         'reused': False, 'removed': True, 'descendants_after_remove': 0,
                         't': {'created': 1, 'started': 2, 'finished': 3, 'removed': 4}} for i in ids]}


# ------------------------------------------------------------ leak scan
def hashes_of(obj):
    v = obj.get('canary_sha256') if isinstance(obj, dict) else obj
    if not isinstance(v, list) or not all(re.fullmatch(r'[0-9a-f]{64}', str(x)) for x in v) or not v:
        raise ValueError('hash file must be a non-empty list of sha256 hex strings')
    return set(v)


def scan_bytes(data, hashes):
    return sum(sha(m.group(0).lower()) in hashes for m in CANARY.finditer(data))


def leakscan(hashes, paths, stdin=None):
    """Hash-only: tokens are never printed or kept. Paths and counts only."""
    hits, scanned, unreadable, large = [], 0, [], []
    if stdin is not None and scan_bytes(stdin, hashes): hits.append('<stdin>')
    for top in paths:
        if Path(top).is_file(): top, only = Path(top).parent, Path(top).name
        else: only = None
        for d, dirs, files in os.walk(top, onerror=lambda e: unreadable.append(str(e.filename))):
            dirs[:] = [x for x in dirs if x not in ('.git', '__pycache__', 'node_modules', 'runtime')]
            for n in files:
                if only and n != only: continue
                p = Path(d, n)
                try:
                    if p.is_symlink(): continue
                    if p.stat().st_size > 20_000_000: large.append(str(p)); continue
                    data = p.read_bytes(); scanned += 1
                except OSError: unreadable.append(str(p)); continue
                if scan_bytes(data, hashes): hits.append(str(p))
    st = 'FAIL' if hits else ('BLOCKED' if unreadable or large else 'PASS')
    return {'status': st, 'files_scanned': scanned, 'leak_paths': hits, 'unreadable': unreadable, 'skipped_large': large,
            'limits': 'exact 32-hex tokens only; a canary altered or split by encoding is not seen; git objects need `git log --all -p | leakscan H -`'}


# -------------------------------------------------------------- selftest
def expect(name, cond, out):
    out[name] = 'PASS' if cond else 'FAIL'


def selftest(run):
    out, digest = {}, 'sha256:' + 'b' * 64
    compose = (EVALS / 'hive_repair' / 'compose.yaml').read_text(encoding='utf-8')
    expect('compose_frozen_file_passes_lint', lint_compose(compose) == [], out)
    mut = {  # one mutation per rule; each must be caught
        'image_pinned_by_digest': re.sub(r'@sha256:[0-9a-f]{64}', ':latest', compose),
        'no_network': compose.replace('network_mode: none', 'network_mode: host'),
        'read_only_root': compose.replace('read_only: true', 'read_only: false'),
        'non_root_user': compose.replace('"65534:65534"', '"0:0"'),
        'drop_all_caps': compose.replace('cap_drop: [ALL]', 'cap_add: [SYS_ADMIN]'),
        'no_new_privileges': compose.replace('no-new-privileges:true', ''),
        'no_bind_mounts_or_socket': compose + '    volumes:\n      - /var/run/docker.sock:/s\n',
        'no_privileged': compose + '    privileged: true\n',
    }
    expect('compose_mutations_all_caught', all(k in lint_compose(v) for k, v in mut.items()), out)

    ids = ['s1', 's2', 's3']
    att = good_attestation(ids, digest)
    expect('attest_good_accepted', check_attestation(att, ids, digest) == [], out)

    def bent(f):
        a = json.loads(json.dumps(att)); f(a); return check_attestation(a, ids, digest)
    cases = {
        'engine_not_dedicated': lambda a: a['engine'].update(dedicated=False),
        'owner_socket_not_excluded': lambda a: a['engine'].update(owner_socket=True),
        'image_digest_mismatch': lambda a: a.update(image_digest='sha256:' + 'c' * 64),
        'container_reused': lambda a: a['samples'][1].update(container_id=a['samples'][0]['container_id']),
        's1]policy_drift': lambda a: a['samples'][0]['policy'].update(network='bridge'),
        's2]descendants_not_zero': lambda a: a['samples'][1].update(descendants_after_remove=1),
        's3]not_removed': lambda a: a['samples'][2].update(removed=False),
        's1]timeline_invalid': lambda a: a['samples'][0]['t'].update(removed=0),
        'sample_set_mismatch': lambda a: a['samples'].pop(),
        's1]container_id_not_full': lambda a: a['samples'][0].update(container_id='abc123'),
    }
    expect('attest_negatives_all_caught', all(any(k in p for p in bent(f)) for k, f in cases.items()), out)

    # synthetic sealed rehearsal: fresh canaries, never real holdouts
    syn = run / 'synthetic'; hold = syn / 'holdout' / 'hive_repair' / 'pkg_x'; hold.mkdir(parents=True)
    tok = secrets.token_hex(16); vtok = secrets.token_hex(16)
    (hold / 'case.json').write_text(json.dumps({'canary': tok}), encoding='ascii')
    root = syn / 'holdout'
    (root / 'CANARIES.json').write_text(json.dumps({'files': [{'canary': tok}], 'verify_canary': vtok}))
    man = syn / 'manifest.json'
    man.write_text(json.dumps({'files': [{'path': str(hold / 'case.json'), 'sha256': sha((hold / 'case.json').read_bytes())}]}))
    hs = {sha(tok.encode()), sha(vtok.encode())}
    clean, leaky, upper = syn / 'builder_clean', syn / 'builder_leaky', syn / 'builder_upper'
    for d in (clean, leaky, upper): d.mkdir()
    (clean / 'a.txt').write_text('no secrets here ' + secrets.token_hex(16))  # random hex must not false-positive
    (leaky / 'a.txt').write_text('note ' + tok + ' end')
    (upper / 'a.txt').write_text('note ' + tok.upper() + ' end')               # case-altered leak
    expect('leakscan_clean_pass', leakscan(hs, [clean])['status'] == 'PASS', out)
    lk = leakscan(hs, [leaky])
    expect('leakscan_leak_fail_paths_only', lk['status'] == 'FAIL' and tok not in json.dumps(lk), out)
    expect('leakscan_catches_uppercase_leak', leakscan(hs, [upper])['status'] == 'FAIL', out)
    expect('leakscan_stdin_transcript_leak', leakscan(hs, [clean], stdin=('log ' + vtok).encode())['status'] == 'FAIL', out)
    expect('leakscan_missing_root_blocks_not_passes', leakscan(hs, [syn / 'missing'])['status'] == 'BLOCKED', out)
    expect('leakscan_single_file_scanned', leakscan(hs, [leaky / 'a.txt'])['status'] == 'FAIL', out)
    try: hashes_of(['nothex']); out['leakscan_rejects_bad_hash_file'] = 'FAIL'
    except ValueError: out['leakscan_rejects_bad_hash_file'] = 'PASS'

    def seals(tree):
        p = subprocess.run([sys.executable, '-IB', str(EVALS / 'verify_seals.py'), '--holdout-root', str(root), '--manifest', str(man),
                            '--scan-root', str(tree)], capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout
    (rc_c, o_c), (rc_l, o_l), (rc_u, _) = seals(clean), seals(leaky), seals(upper)
    expect('frozen_verify_seals_agrees_on_synthetic', rc_c == 0 and rc_l != 0 and tok not in o_c + o_l, out)
    # Finding, not a failure: the frozen scanner is case-sensitive and passes an uppercased canary.
    out['finding_frozen_verify_seals_misses_uppercase'] = 'CONFIRMED' if rc_u == 0 else 'NOT_REPRODUCED'

    # holdout containment of the frozen loader, synthetic paths only
    common = load('common_ro2', EVALS / 'common.py'); saved = os.environ.get('HIVE_HOLDOUT_DIR')
    def dd(v):
        os.environ.pop('HIVE_HOLDOUT_DIR', None)
        if v is not None: os.environ['HIVE_HOLDOUT_DIR'] = str(v)
        try: return common.data_dir('hive_repair', 'holdout', EVALS / 'hive_repair')
        except RuntimeError: return None
    try:
        expect('loader_refuses_unset_env', dd(None) is None, out)
        expect('loader_refuses_holdout_inside_worktree', dd(ROOT / 'ops') is None, out)
        expect('loader_accepts_external_synthetic', dd(root) == (root / 'hive_repair').resolve(), out)
    finally:
        os.environ.pop('HIVE_HOLDOUT_DIR', None)
        if saved is not None: os.environ['HIVE_HOLDOUT_DIR'] = saved
    return {'checks': out, 'status': 'PASS' if all(v in ('PASS', 'CONFIRMED') for v in out.values()) else 'FAIL'}


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ''
    if cmd == 'gates': print(json.dumps(gates(), indent=1)); return 0
    if cmd == 'attest':
        a = json.loads(Path(argv[2]).read_text(encoding='utf-8'))
        p = check_attestation(a, argv[3].split(','), argv[4])
        print(json.dumps({'status': 'FAIL' if p else 'PASS', 'problems': p})); return 1 if p else 0
    if cmd == 'leakscan':
        r = leakscan(hashes_of(json.loads(Path(argv[2]).read_text(encoding='utf-8'))), [x for x in argv[3:] if x != '-'],
                     sys.stdin.buffer.read() if '-' in argv[3:] else None)
        print(json.dumps(r)); return 0 if r['status'] == 'PASS' else 1
    if cmd in ('reproduce', 'selftest', 'all'):
        run = scratch()
        rep = {'work': 'W09/S0-04/S0-05 offline readiness', 'scratch': str(run)}
        if cmd in ('reproduce', 'all'): rep['reproduce'] = reproduce(run)
        if cmd in ('selftest', 'all'): rep['selftest'] = selftest(run)
        if cmd == 'all':
            g = gates(); rep['gates'] = g
            rep['blockers'] = sorted(k for k, v in g.items() if v['status'] == 'BLOCKED')
            rep['frozen_sha256'] = {f: sha((EVALS / f).read_bytes()) for f in
                                    ('hive_repair/repaircheck.py', 'hive_repair/task.py', 'hive_repair/compose.yaml', 'common.py', 'verify_seals.py')}
        for k in ('reproduce', 'selftest'):
            if k in rep and rep[k]['status'] != 'PASS': rep['overall'] = 'FAIL'
        rep.setdefault('overall', 'BLOCKED' if rep.get('blockers') else 'PASS')
        shutil.rmtree(run / 'synthetic', ignore_errors=True)
        (run / 'report.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')
        print(json.dumps(rep, indent=1)); return 1 if rep['overall'] == 'FAIL' else 0
    print(__doc__); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
