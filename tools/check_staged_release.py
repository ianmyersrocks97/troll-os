"""Offline W24 rehearsal. Evidence is inert. There is no publishing path."""
import hashlib
import json
import math
import os
import re
import stat
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path.cwd()
ROOT_HASH = '7b8ae505a1a751ab2947ba3727e6a4f838009a414fe4e32efdcd07cdbb2e67d3'
PACKETS = 'ledger/overseer/packets/'
CAPSULE = PACKETS + 'W24/a1/s9-staging.json'
CAP_SHA = '26818db9b32b73929c32e0c018f6a8cdec6310f50c557cf48c6d941de8c1ddf6'
RESULT = 'receipts/staged-release.json'
RESULT_SHA = '0eae65690fc4e38ce53afe0514050807cd6d54e4afefb3cf460182f594bd92ca'
MATRIX = 'receipts/release-readiness.json'
WEB = 'scaffold/website/hex-genesis/'
DESK = 'scaffold/workspace/'
NAMES = ('W16', 'W17', 'W21-STAGE', 'W23-EVIDENCE')
PRIOR = [PACKETS + p for p in ('W21/a1/s9-static-routes.json', 'W21/a1/s9-public-links.json',
                               'W23/a1/s9-acceptance.json', 'W23/a1/s9-development.json')]
# The host must already be trusted and the checkout quiescent.
reading = None


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return json.dumps(obj, separators=(',', ':'), allow_nan=False).encode()


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), 'duplicate key')
    return obj


def number(text):
    n = float(text)
    need(math.isfinite(n), 'invalid number')
    return n


def parse(raw):
    return json.loads(raw.decode('utf8'), object_pairs_hook=unique,
                      parse_float=number, parse_constant=number)


def audit(event, args):
    if event == 'open':
        need(reading is not None and args[:2] == (reading, 'r') and
             not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND),
             'unexpected open')
    elif event.startswith(('os.', 'subprocess.', 'socket.', 'ctypes.', 'winreg.', 'shutil.',
                           'webbrowser.', 'http.', 'urllib.')) or event in ('import', 'exec', 'compile'):
        raise ValueError('unexpected operation')


def parts(name):
    items = name.split('/')
    for item in items:
        need(re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*', item) and not item.endswith('.')
             and not re.fullmatch(r'(con|nul|prn|aux|com\d|lpt\d)(\..*)?', item, re.I),
             'unsafe path')
    return items


def plain(st, directory):
    need(not st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and
         (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1),
         'unsafe node')


def witness(path):
    result = []
    for node in [*reversed(path.parents), path]:
        st = node.lstat()
        plain(st, node != path)
        need(str(node.resolve(strict=True)) == str(node), 'alias')
        result.append((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
    return result


def pinned(data, pin, size=None):
    need((size is None or size == len(data)) and sha(data) == pin, 'bytes differ')
    return data


def load(name, pin, size=None):
    global reading
    path = ROOT.joinpath(*parts(name))
    before = witness(path)
    length = before[-1][2]
    need(0 < length <= 524288 and (size is None or size == length), 'length')
    reading = str(path)
    try:
        with path.open('rb') as f:
            opened = os.fstat(f.fileno())
            plain(opened, False)
            need(before[-1][:2] == (opened.st_dev, opened.st_ino), 'substitution')
            data = f.read(length + 1)
    finally:
        reading = None
    need(before == witness(path), 'unstable input')
    return pinned(data, pin, length)


# A capture is immutable. Its single changed source also needs an exact live binding.
VALIDATOR = 'tools/check_release_readiness.py'
HISTORICAL = PACKETS + 'W24-REPLAY/a1/w23-original.txt'
SUCCESSOR = '060708457c83762dd7d2d40821e0071305fad61cd02284a9a82e0d0bc6ba6c35'
W23 = PACKETS + 'W23-REPLAY/a1/'
BUILD = '44adf7d9ebe7fd549f1c1f532e693aadd7831e4b'
MERGE = 'b2e5155aeded136625dcd384fa417fbfc6a5f9b2'
PINS = {
    'integration.json': '2b9739373890c6bfa778350900013ae05d91edf940e9442b3bce04538e8abb28',
    'review.md': '59a7cd09b9f4aa776a164745edf586941b73d420627c45f041b05af0b4f67318',
    'protected.json': '16695072458aaba11c41fbee6f20ab1062ab7f47f5b952e29cf2ebd9024a36d1',
    'change.diff': '0b9bb77a58be0bef6873a7a55a38d8c16bb6c02653ac25a68e125c6856c1e708',
}


def replay_records():
    # Fixed names only. No command, diff or text in the evidence is executable.
    return {name: load(W23 + name, pin) for name, pin in PINS.items()}


def validate_replay(records):
    need(records.keys() == PINS.keys(), 'W23 records')
    for name, pin in PINS.items():
        pinned(records[name], pin)
    receipt = parse(records['integration.json'])
    protection = parse(records['protected.json'])
    need(receipt['id'] == 'W23-REPLAY' and receipt['built_commit'] == BUILD
         and receipt['commit'] == MERGE and protection['continuation_head'] == MERGE
         and protection['matched'] is True and encode(protection['validator_exit']) == b'0'
         and records['review.md'].decode().splitlines()[:2] == [
             'ACCEPT', f'family=claude model=claude-sonnet-5-5 reviewed_sha={BUILD}'], 'W23 review')
    for phase, revision in [('before', BUILD), ('after', MERGE)]:
        for group in ('test', 'contract', 'security'):
            row = receipt[phase][group]
            name = f'{phase}-a-W23-EVIDENCE-{group}.log'
            need(row['revision'] == revision and row['log'] == name and encode(row['exit']) == b'0'
                 and row['command'][1:] == ['-IB', VALIDATOR, group], 'W23 command binding')
            load(W23 + name, row['sha256'])


def validator_pair(meta, current, original):
    pinned(current, SUCCESSOR, 25312)
    return pinned(original, meta['sha256'], meta['bytes'])


def captured_validator(meta):
    validate_replay(replay_records())
    return validator_pair(meta, load(VALIDATOR, SUCCESSOR, 25312),
                          load(HISTORICAL, meta['sha256'], meta['bytes']))


def inputs():
    # Only the pinned capsule and the literal validator bindings select read targets.
    cap = parse(load(CAPSULE, CAP_SHA))
    need(tuple(cap['integrations']) == NAMES and list(cap['prior']) == PRIOR and
         len(cap['paths']) == 14, 'capsule roster')
    need(VALIDATOR in cap['paths'], 'W23 source')
    raw = {p: captured_validator(m) if p == VALIDATOR else load(p, m['sha256'], m['bytes'])
           for p, m in cap['paths'].items()}
    prior = [parse(load(p, cap['prior'][p])) for p in PRIOR]
    packets = {}
    for key in NAMES:
        directory = PACKETS + key + '/a1'
        spec = cap['integrations'][key]
        need(spec['relative_dir'] == directory, 'packet')
        packets[key] = [load(directory + '/' + f, spec['hashes'][f])
                        for f in ('integration.json', 'review.md', 'protected.json')]
    return cap, raw, prior, packets


def sources(cap, raw):
    need(raw.keys() == cap['paths'].keys(), 'source roster')
    files = {}
    for path, meta in cap['paths'].items():
        lf = pinned(raw[path], meta['sha256'], meta['bytes']).replace(b'\r\n', b'\n')
        need(hashlib.sha1(b'blob %d\0' % len(lf) + lf).hexdigest() == meta['blob'], 'source blob')
        files[path] = lf
    return files


def packet(key, spec, data, previous):
    record, review, protection = data
    rec, protected = parse(record), parse(protection)
    build, merge = spec['accepted_build'], spec['merge']
    need(rec['id'] == key and rec['built_commit'] == build and rec['commit'] == merge
         and spec['builder'] == 'codex' and spec['reviewer'] == 'claude'
         and review.decode().splitlines()[:2] ==
         ['ACCEPT', f'family=claude model=claude-sonnet-5-5 built_sha={build}'], 'review')
    need(protected['continuation_head'] == merge and protected['matched'] is True
         and encode(protected['validator_exit']) == b'0' and len(protected['unresolved']) == 1
         and all(protected[k] == [] for k in ('manifest_drift', 'paths_changed',
                                              'repository_or_fixture_changes')), 'protection')
    keys = list(rec['before'])
    need(keys == list(rec['after']) and len(keys) == spec['after'] and
         keys[:3] == ['test', 'contract', 'security'], 'command list')
    for when, revision, branch in [('before', build, f'hive/{key}-a1'),
                                  ('after', merge, 'hx/next03-20261213')]:
        commands = {}
        for name, cmd in rec[when].items():
            need(cmd['revision'] == revision and cmd['branch'] == branch and
                 cmd['command'] == rec['before'][name]['command'] and encode(cmd['exit']) == b'0'
                 and cmd['log'] == f'{when}-{name}.log' and re.fullmatch('[0-9a-f]{64}', cmd['sha256']),
                 'command identity or failure')
            commands[name] = dict(argv_sha256=sha(encode(cmd['command'])), exit=0, log=cmd['log'],
                                  sha256=cmd['sha256'], seconds=cmd['seconds'])
        if previous:
            need(encode(dict(revision=revision, branch=branch, commands=commands)) ==
                 encode(previous[when]), 'W23 command binding')
    logs = {row['log']: row['sha256'] for row in rec['after'].values()}
    need(set(rec['evidence'].values()) == {f'after-{k}.log' for k in keys[:3]} and
         len(rec['evidence']) == 3 and rec['hashes'].keys() == rec['evidence'].keys(), 'criteria')
    criteria = []
    for criterion, log in rec['evidence'].items():
        need(logs[log] == rec['hashes'][criterion], 'log digest')
        criteria.append(dict(criterion_sha256=sha(criterion.encode()), log=log, sha256=logs[log]))
    if previous:
        need(previous['criteria'] == criteria and previous['hashes'] == spec['hashes'] and
             previous['review'] == 'ACCEPT' and previous['protected_matched'] is True, 'W23 review')
    return dict(build=build, merge=merge, packet=spec['relative_dir'],
                integration_sha256=sha(record), checks_each_side=len(keys))


def matrix(m, cap, acceptance, development):
    proof = m['evidence']
    need(m['schema'] == 'hexgenie.w23.readiness/v1' and m['work_id'] == 'W23-EVIDENCE'
         and m['mode'] == 'LOCAL_DEVELOPMENT_EVIDENCE_ONLY' and m['status'] == 'BLOCKED'
         and proof['captures'] == {p: cap['prior'][p] for p in PRIOR[2:]}
         and development['acceptance_sha256'] == cap['prior'][PRIOR[2]]
         and proof['requirements'] == {k: v for k, v in acceptance.items() if k != 'gates'}
         and proof['development'] == {k: development[k] for k in ('utc', 'base', 'scope')}
         and proof['artifacts'] == development['paths']
         and proof['supplements']['pins'] == development['supplements'], 'matrix lineage')
    for key in NAMES[:-1]:
        step = cap['integrations'][key]
        roster = development['integrations'][key]
        reviewed = {i['name']: i['reviewed_blob'] for i in roster['inputs'] if i['unchanged_since'] is True}
        selected = {p: v for p, v in cap['paths'].items() if v['id'] == key}
        need(roster == dict(step, inputs=roster['inputs']) and reviewed.keys() == selected.keys()
             and roster['inputs'] == proof['integrations'][key]['inputs'], 'source revision')
        for path, meta in selected.items():
            need(proof['artifacts'][path] == dict(current_blob=meta['blob'], bytes=meta['bytes'],
                 sha256=meta['sha256']) and reviewed[path] == meta['blob'], 'source drift')
    blocked = {1, 4, 5, 10, 12, 13, 16, 17, 18, 20}
    failures, gates = {}, {}
    for i, (row, req) in enumerate(zip(m['gates'], acceptance['gates'], strict=True), 1):
        key = f'L{i:02}'
        need(row['id'] == key and req == {k: row[k] for k in ('id', 'journey', 'requirement')}
             and row['reviewed'] == development['gates'][key] and row['release']['unmet']
             and row['release']['next_test'] and row['release']['status'] ==
             ('BLOCKED' if i in blocked else 'NOT_RUN'), 'gate')
        gates[key] = row
        failed = sum(v['status'] == 'FAIL' for v in row['observations'])
        if failed:
            failures[key] = failed
    need(len(gates) == 20 and failures ==
         dict(L01=1, L08=1, L12=2, L14=1, L16=1, L17=1, L19=1, L20=1), 'failure history')
    checks = m['cross_journey']['checks']
    # W23 marks the four-journey trial NOT_RUN even though L10 is blocked.
    for i, (name, state, ids) in enumerate(checks, 1):
        need(name and ids and all(g in gates for g in ids) and
             state == ('BLOCKED' if i in (3, 6, 7, 8, 10, 11) else 'NOT_RUN'), 'journey')
    # Freeze all eleven names, scopes, ordered references, limitations and support.
    need(len(checks) == 11 and m['cross_journey']['status'] == 'BLOCKED' and
         sha(encode(m['cross_journey'])) == 'd08d05d9f347ed5e4391d526691da44fc75ff474867eabf8d443f7d2f0660c38'
         and sha(encode(m['support'])) == '8bad181d0b19e0e6f4ef8cfae6eefe7842011f1812d61f7aa27211c4e57c52e8',
         'combined test or support')
    release = m['release']
    need(all(release[k] == 'WITHHELD' for k in ('admission', 'owner_approval', 'public_launch'))
         and release['rollback'] == 'NOT_RUN' and not release['supported_platforms']
         and all(release[k] is None for k in ('version', 'release_commit', 'artifact_hashes',
                                              'signature', 'environment'))
         and release['published'] is release['activation'] is False and release['counsel'] == 'BLOCKED',
         'authority or candidate')
    return gates, failures


def preview_contracts(files):
    # Match the pinned implementation, refusal controls and historical reports.
    # No process, workspace or ZIP is created by this inspection.
    markers = {
        DESK + 'preview_trial.py': ['pid != self.pid', 'session.unchanged()', 'session.grant.revoke()',
            'ready["ticket"] == saved["ticket"] and ready["tree"] == saved["tree"]',
            'V  Allow one text read of this saved site', 'self.visit(True)'],
        DESK + 'test_preview_trial.py': ['self.proof == cp.site.digest(self.session.saved)',
            'job["attempts"] == [1, 1]', 'prints["replay_steps"] == prints["replay_receipts"] == 0',
            'stale ticket, same-size ZIP and missing ledger'],
        'reports/W16.md': ['All 53 files', '65 entries, one job, two attempts', 'stale reply refused'],
        DESK + 'host_export.py': ['{"w": SAVE, "v": VERIFY}', 'self.pending = stage.Grant(',
            'grant.operation == VERIFY and self.saved and self.creates == 1',
            r'sha(n.encode()) + manifest[n] + "\r\n" for n in sorted(manifest)',
            'len(manifest) == 5', 'len(output) == 650 and sha(output) == proof_digest(manifest)',
            'self.verified == (proof_digest(self.manifest), self.saved, self.bound)'],
        DESK + 'test_host_export.py': ['port.launches == port.reaped == 1 and port.verified',
            'port.verified == proof and port.launches == 1', 'substitute proof', 'foreign exact ZIP preserved'],
        'reports/W17_EXPORT.md': ['650-byte proof', 'one creation and one reaped checker',
                                  'one unverified file'],
    }
    for name, terms in markers.items():
        need(all(t.encode() in files[name] for t in terms), 'preview contract')


def site(files, pins):
    page = files[WEB + 'index.html'].decode()
    doc = parse(files[WEB + 'capabilities.json'])
    content = {f: sha(files[WEB + f]) for f in ('index.html', 'preview.css')}
    need(doc['content_sha256_lf'] == content and pins == dict(content, **{
         'capabilities.json': sha(files[WEB + 'capabilities.json'])}), 'page digest')
    need(doc['creator'] == 'MOM Inc.' and doc['product'] == 'Hex Genesis OS'
         and doc['schema_version'] == 1 and doc['path'] == '/hex-genesis/'
         and doc['status'] == 'development-preview' and doc['supported_here'] ==
         ['offline reading', 'in-page navigation'] and encode(doc['release']) == encode(dict(
             published=False, download=None, signed_update=None, public_support=False, runtime_activations=0))
         and 'No download available.' in page and re.findall(r'href="([^"]+)"', page) ==
         ['preview.css', '#main', '#report', '#top'], 'site identity or release')
    tests = doc['reviewed_local_tests']
    need(sha(encode(tests)) == 'f520ecb815c825baf1520cf87ede5249862eac9a6c579a689cd4c7f1cef92f5e'
         and [t['evidence'] for t in tests] == ['W08', 'W13-FILE']
         and tests[1]['fixed_cues'] * tests[1]['synthetic_characters'] == tests[1]['checked_cases'] == 9
         and 'All 9 cases used one stock voice' in page, 'site evidence')
    for s in tests[0]['samples']:
        need('{shop}</th><td>{customers}</td><td>{orders}</td>'.format(**s) in page, 'shop totals')
    return pins


def routes(old, wider, pin):
    direct, games = wider['public_targets'], wider['active_game_routes']
    overlap = direct.keys() & games.keys()
    union = direct | games
    need(wider['source'] == pin and old['live'] == wider['live'] == 'NOT_RUN'
         and old['published'] is old['release_downloads_validated'] is wider['browser_state_access'] is False
         and wider['app_download_handoff']['status'] == 'NOT_RUN' and wider['download_paths'] == 0
         and (len(direct), len(games), len(overlap), len(union)) == (55, 5, 4, 56)
         and wider['union_target_count'] == len(union) and all(direct[k] == games[k] for k in overlap),
         'route union')
    hashed = 0
    for path, item in union.items():
        need(item['found'] is True and item['bytes'] > 0, 'missing destination')
        if item['sha256'] is None:
            need(path.startswith('/hive/notes/'), 'missing hash')
        else:
            need(re.fullmatch('[0-9a-f]{64}', item['sha256']), 'destination hash')
            hashed += 1
    need(hashed == wider['hashed_targets'] == 27 and len(old['routes']) == 15
         and len(old['assets']) == 26 and len(wider['assets']) == 32
         and wider['assets'].keys() == wider['script_references'].keys()
         and all(direct[k] == dict(found=True, bytes=v['length'], sha256=v['sha256'])
                 for k, v in old['routes'].items()) and
         all(wider['assets'][k]['sha256'] == v for k, v in old['assets'].items()), 'route history')
    return dict(index_capture=old['revision'], link_capture=wider['revision'], direct=len(direct),
                games=len(games), shared=len(overlap), distinct=len(union), hashed=hashed,
                size_only=len(union) - hashed, live='NOT_RUN')


def project(cap, raw, prior, packets):
    files = sources(cap, raw)
    old, wider, acceptance, development = prior
    m = parse(files[MATRIX])
    proof = m['evidence']
    gates, failures = matrix(m, cap, acceptance, development)
    verified = {k: packet(k, cap['integrations'][k], packets[k], proof['integrations'].get(k))
                for k in NAMES}
    preview_contracts(files)
    page = site(files, proof['supplements']['L18']['page_lf_sha256'])
    legacy = routes(old, wider, cap['prior'][PRIOR[0]])
    totals = [sum(g['release']['status'] == state for g in gates.values())
              for state in ('BLOCKED', 'NOT_RUN')]
    need(totals == [10, 10], 'gate counts')
    pieces = []
    for name, gate, key in [('bootable OS', 'L01', 'W23-EVIDENCE'),
                            ('contained preview', 'L02', 'W16'),
                            ('host-integrated preview', 'L03', 'W17'),
                            ('MOM site', 'L18', 'W21-STAGE')]:
        row = gates[gate]
        need(row['development']['status'] == 'PASS' and (key in row['reviewed'] or
             gate == 'L01' and row['reviewed'] == ['W14-FIXTURE', 'W20-SOURCE']), 'scope')
        inputs = {p: sha(raw[p]) for p, v in cap['paths'].items() if v['id'] == key}
        pieces.append(dict(surface=name, gate=gate, release_test=row['release']['status'],
                           development_evidence=key, source_sha256=inputs,
                           distribution=None, version=None, signed_digest=None))
    # The OS slot binds only to evidence about an absent candidate.
    pieces[0]['historical_builds'] = {k: proof['integrations'][k]['before']['revision']
                                      for k in gates['L01']['reviewed']}
    return dict(schema='hexgenie.w24.staging/v1', work_id='W24-STAGE', disposition='EXTEND',
                rehearsal='PASS', scope='offline evidence agreement only', capsule=CAPSULE,
                capsule_sha256=CAP_SHA, evidence_base=cap['base'], development=verified,
                surfaces=pieces, site_lf_sha256=page, historical_routes=legacy,
                readiness=dict(path=MATRIX, sha256=sha(raw[MATRIX]), blocked=totals[0], not_run=totals[1],
                               historical_failures=failures, cross_journey=m['cross_journey']['status']),
                release=dict(status='WITHHELD', all_four_required=True, common_candidate=None,
                             support=[], rollback='NOT_RUN', approval='WITHHELD', published=False))


def reconcile(saved, current):
    need(encode(saved) == encode(current), 'staging projection drift')


def mode(args):
    need(args in (['test'], ['contract'], ['security']), 'expected test, contract or security')
    return args[0]


def inspect(group):
    sys.addaudithook(audit)
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 11)
         and os.name == 'nt' and sha(str(ROOT).encode()) == ROOT_HASH
         and str(Path(__file__)) == str(ROOT / 'tools/check_staged_release.py'), 'checkout or runtime')
    data = inputs()
    current = project(*data)
    saved = parse(load(RESULT, RESULT_SHA))
    reconcile(saved, current)
    if group != 'test':
        controls(group, data, current)
    print('W23 checked against capture and reviewed successor')
    print('PASS offline rehearsal only | W24 WITHHELD | publication disabled')
    for piece in current['surfaces']:
        evidence = piece['development_evidence']
        print(piece['surface'], piece['gate'], piece['release_test'], '| evidence', evidence,
              current['development'][evidence]['build'], '| distribution absent')
    print('10 BLOCKED, 10 NOT_RUN, 9 historical FAIL observations. Cross-journey BLOCKED.')
    print('Historical paths 55 + 5 - 4 = 56 (27 hashed, 29 size only). Live NOT_RUN.')
    print('No common version, verified image, packaged previews, approved site, support,',
          'signatures, recovery trial or public approval. See reports/W24_STAGE.md.')


def controls(group, data, current):
    def refuse(label, fn, *args):
        try:
            fn(*args)
        except ValueError:
            print('Refused', label)
            return
        raise ValueError('negative accepted')

    cap, raw, prior, packets = data
    files = sources(cap, raw)
    m = parse(files[MATRIX])
    sample = m['evidence']['historical_zip_reports'][0]
    items = current['surfaces']
    for label, replacements in [
        ('reorder', [items[0], items[2], items[1], items[3]]),
        ('missing', items[1:]), ('extra', items + [items[1]]),
        ('rename', [dict(items[0], surface='host OS')] + items[1:]),
        ('workflow ZIP', [items[0], dict(items[1], distribution=sample['sha256'],
                                         signed_digest=sample['sha256']), *items[2:]]),
        ('partial', items[:3] + [dict(items[3], release_test='PASS')]),
        ('fake URL', items[:3] + [dict(items[3], url='file:preview.zip')]),
    ]:
        refuse(label, reconcile, dict(current, surfaces=replacements), current)
    for key, value in [('approval', True), ('status', 'PASS'), ('publised', False),
                       ('published', 0), ('all_four_required', False)]:
        altered = current['release'] | {key: value}
        refuse(key, reconcile, dict(current, release=altered), current)
    claim = deepcopy(current)
    claim['development']['W16']['merge'] = claim['development']['W17']['merge']
    refuse('mixed revisions', reconcile, claim, current)
    for label, path, value in [
        ('promoted gate', ('gates', 1, 'release', 'status'), 'PASS'),
        ('hidden failure', ('gates', 0, 'observations', 0, 'status'), 'PASS'),
        ('journey', ('cross_journey', 'checks', 0, 1), 'PASS'),
        ('approved', ('release', 'owner_approval'), 'PASS'),
        ('wrong version', ('release', 'version'), sample['job']),
    ]:
        altered = node = deepcopy(m)
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
        refuse(label, matrix, altered, cap, *prior[2:])
    altered = deepcopy(prior[1])
    altered['active_game_routes'].pop('/games/goon/')
    refuse('lost game', routes, prior[0], altered, cap['prior'][PRIOR[0]])
    for label, field in [('download', 'release'), ('evidence', 'reviewed_local_tests'), ('identity', 'creator')]:
        doc = parse(files[WEB + 'capabilities.json'])
        if field == 'release':
            doc[field]['download'] = 'preview.zip'
        elif field == 'creator':
            doc[field] = doc['product']
        else:
            doc[field][0]['samples'][0]['zip_sha256'] = sample['sha256']
        changed = encode(doc)
        pins = dict(current['site_lf_sha256'], **{'capabilities.json': sha(changed)})
        refuse(label, site, files | {WEB + 'capabilities.json': changed}, pins)
    if group != 'security':
        return
    original = raw[VALIDATOR]
    current_bytes = load(VALIDATOR, SUCCESSOR, 25312)
    meta = cap['paths'][VALIDATOR]
    refuse('changed successor', validator_pair, meta, current_bytes[:-1] + b'x', original)
    refuse('predecessor in place of successor', validator_pair, meta, original, original)
    refuse('changed capture', validator_pair, meta, current_bytes, original[:-1] + b'x')
    refuse('successor as capture', validator_pair, meta, current_bytes, current_bytes)
    records = replay_records()
    for name, data in records.items():
        refuse('altered W23 ' + name, validate_replay, records | {name: data + b'x'})
        refuse('absent W23 ' + name, validate_replay, {k: v for k, v in records.items() if k != name})
    for path in ('../receipt', 'a/./b', 'c:/e', 'a\\b', 'name:stream', 'nul.txt', '//share/x',
                 'file.', 'https:/test', 'foo%2Fbar'):
        refuse('path', parts, path)
    for kind, links, attrs, directory in [(stat.S_IFLNK, 1, 0, False), (stat.S_IFREG, 2, 0, False),
                                          (stat.S_IFDIR, 1, 1024, True), (stat.S_IFIFO, 1, 0, False)]:
        st = type('Node', (), dict(st_file_attributes=attrs, st_mode=kind, st_nlink=links))
        refuse('unsafe node', plain, st, directory)
    for blob in (b'{', b'{"a":2,"a":1}', b'{"foo":{"x":1,"x":1}}', b'\xff', b'NaN', b'1e999'):
        refuse('invalid JSON', parse, blob)
    for args in ([], ['approve'], ['test', RESULT], ['security', '--publish']):
        refuse('CLI', mode, args)
    for event in ('open', 'os.rename', 'subprocess.Popen', 'socket.connect', 'exec', 'import'):
        refuse(event, audit, event, ('outside', 'w', os.O_WRONLY))
    path = WEB + 'index.html'
    swapped = raw[path].replace(b'>120<', b'>121<')
    need(len(swapped) == len(raw[path]) and swapped != raw[path], 'substitution control')
    refuse('same-length page', sources, cap, raw | {path: swapped})
    refuse('digest from wrong bytes', pinned, raw[path], sha(swapped))
    edited = deepcopy(cap)
    edited['paths'][path]['sha256'] = sha(swapped)
    refuse('changed capsule', pinned, encode(edited), CAP_SHA)
    refuse('recomputed SHA, original blob', sources, edited, raw | {path: swapped})
    refuse('missing bytes', sources, cap, {p: b for p, b in raw.items() if p != path})
    record, review, protection = packets['W17']
    for key, value in [('exit', 1), ('revision', cap['integrations']['W16']['merge']), ('sha256', '0' * 64)]:
        rec = parse(record)
        rec['after']['test'][key] = value
        refuse('packet ' + key, packet, 'W17', cap['integrations']['W17'],
               [encode(rec), review, protection], m['evidence']['integrations']['W17'])
    changed = files[DESK + 'host_export.py'].replace(b'== 650', b'== 651')
    refuse('wrong proof', preview_contracts, files | {DESK + 'host_export.py': changed})
    changed = files[DESK + 'preview_trial.py'].replace(b'pid != self.pid', b'pid == self.pid')
    refuse('old process', preview_contracts, files | {DESK + 'preview_trial.py': changed})


if __name__ == '__main__':
    try:
        inspect(mode(sys.argv[1:]))
    except Exception:
        print('FAIL local evidence inspection | release WITHHELD', file=sys.stderr)
        sys.exit(1)
