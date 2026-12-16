"""Read-only W23 reconciliation. Every upstream command and document is data."""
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
PACKETS = 'ledger/overseer/packets/'
ROSTER = PACKETS + 'W23/a1/s9-development.json'
REQUIREMENTS = PACKETS + 'W23/a1/s9-acceptance.json'
RESULT = 'receipts/release-readiness.json'
SUMMARY = 'reports/W23_EVIDENCE.md'
CAPTURES = {
    REQUIREMENTS: '6d9b0168eb760909ce5d6184f46473b2482c79e4d1648786e758f98a21bb8f52',
    ROSTER: '8ec2d692b19042d39bae60475346f0016f18fd138b8bfd7620b5126fb6051fa3',
}
ASSESSMENT_SHA = 'b19554bd811da23daf67c8db07432a27ee17e128747bb9dbed83a8cb0a490f44'
SUMMARY_LF_SHA = 'abfd7cc40d379ff42dd9cf657991869e45d31f94f987dd5763580d978748806a'
REVIEWERS = {'claude': 'claude-sonnet-5-5', 'codex': 'gpt-6.3-astra'}
# These supplemental argv changes only are recorded. Both commands remain pinned.
CHECKOUT = {
    ('W03-RUBRIC', 'pairs'): (
        '9633c0718dd182fa4fb88f09b9fc81cba6df352f237a0bb6836188fc4f7ffa99',
        'bf67defd95849e1ececc85f8791344ff80f3e09c28ead796867d8a9f25b017da'),
    ('W09-DEV', 'challenge'): (
        '51096fba82ef2cff04c68b7e6f5e845ff6cde4c74c8b448e2164a09d73e82008',
        '96a98e5db945867a9c3767b05bef27c29418118548045dde0fdcd835cdd93b44'),
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate key')
    return result


def finite(text):
    number = float(text)
    require(math.isfinite(number), 'nonfinite')
    return number


def parse(data):
    return json.loads(data.decode('utf8'), object_pairs_hook=unique, parse_float=finite,
                      parse_constant=finite)


def parts(name):
    items = name.split('/')
    for x in items:
        require(re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9_.-]*', x) and not x.endswith('.')
                and not re.fullmatch(r'(CON|PRN|AUX|NUL|COM\d|LPT\d)(\..*)?', x, re.I),
                'unsafe path')
    return items


def plain(st, directory):
    require(not (getattr(st, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            and (stat.S_ISDIR(st.st_mode) if directory else
                 stat.S_ISREG(st.st_mode) and st.st_nlink == 1), 'redirect or link')


def examine(path, directory):
    st = path.lstat()
    plain(st, directory)
    require(str(path.resolve(strict=True)) == str(path), 'alias')
    return st


def verified(data, size, pin):
    require(len(data) == size and sha(data) == pin, 'size or digest')
    return data


def load(name, pin=None, size=None, limit=128 * 1024):
    # The submitted matrix is never a source of paths. Trusted exclusive checkout.
    path = ROOT
    items = parts(name)
    for part in items[:-1]:
        path /= part
        examine(path, True)
    path /= items[-1]
    initial = examine(path, False)
    require(0 < initial.st_size <= limit and (size is None or initial.st_size == size),
            'file size')
    with path.open('rb') as fh:
        opened = os.fstat(fh.fileno())
        plain(opened, False)
        require(os.path.samestat(initial, opened), 'substitution')
        data = fh.read(initial.st_size + 1)
    final = examine(path, False)
    require(os.path.samestat(initial, final) and initial.st_mtime_ns == final.st_mtime_ns
            and initial.st_size == final.st_size == len(data), 'unstable or truncated')
    return verified(data, initial.st_size, pin) if pin else data


def checkout():
    require(re.fullmatch(r'[a-zA-Z]:\\', ROOT.anchor)
            and str(Path(__file__).absolute()) == str(ROOT / 'tools/check_release_readiness.py'),
            'run in local Windows checkout')
    for path in [*reversed(ROOT.parents), ROOT]:
        examine(path, True)
    for parent in ('', 'ledger', 'ledger/overseer', PACKETS.rstrip('/'),
                   PACKETS + 'W23-EVIDENCE', PACKETS + 'W23-EVIDENCE/a1', W31.rstrip('/')):
        examine(ROOT / parent, True)
        require(not os.path.lexists(ROOT / parent / 'STOP'), 'STOP')


def zero(value):
    return type(value) is int and value == 0


def stage(records, revision, branch, when):
    commands = {}
    for name, row in records.items():
        argv = row['command']
        require(row['revision'] == revision and row['branch'] == branch and zero(row['exit'])
                and re.fullmatch('[a-zA-Z0-9_-]+', name)
                and row['log'] == f'{when}-{name}.log' and re.fullmatch('[a-f0-9]{64}', row['sha256'])
                and type(argv) is list and argv and all(type(a) is str and a for a in argv)
                and type(row['seconds']) is float and 0 <= row['seconds'] < math.inf,
                'command evidence')
        commands[name] = dict(argv_sha256=sha(canonical(argv)), exit=row['exit'],
                              log=row['log'], sha256=row['sha256'], seconds=row['seconds'])
    return dict(revision=revision, branch=branch, commands=commands)


def packet(name, spec, receipt, review, protected):
    build, merge = spec['accepted_build'], spec['merge']
    family = spec['reviewer']
    model = REVIEWERS[family]
    marker = f'family={family} model={model} built_sha={build}'
    require(receipt['id'] == name and receipt['built_commit'] == build and receipt['commit'] == merge
            and {family, spec['builder']} == set(REVIEWERS)
            and review.splitlines()[:2] == ['ACCEPT', marker], 'identity or review')
    require(protected['continuation_head'] == merge and protected['matched'] is True
            and zero(protected['validator_exit']) and all(protected[k] == [] for k in
            ('repository_or_fixture_changes', 'paths_changed', 'manifest_drift')), 'protection')
    attempt = spec['relative_dir'].split('/')[-1]
    before = stage(receipt['before'], build, f'hive/{name}-{attempt}', 'before')
    after = stage(receipt['after'], merge, 'hx/next03-20261213', 'after')
    left, right = before['commands'], after['commands']
    require(list(left) == list(right) and len(left) == spec['after']
            and list(left)[:3] == ['test', 'contract', 'security'], 'command set')
    for key in left:
        pair = left[key]['argv_sha256'], right[key]['argv_sha256']
        if (name, key) in CHECKOUT:
            require(pair == CHECKOUT[name, key] and left[key]['sha256'] == right[key]['sha256'],
                    'checkout guard')
        else:
            require(pair[0] == pair[1], 'changed command')
    logs = {row['log']: row['sha256'] for row in right.values()}
    require(len(receipt['evidence']) == 3 and receipt['hashes'].keys() == receipt['evidence'].keys(),
            'criterion set')
    criteria = []
    for text, log in receipt['evidence'].items():
        require(log in logs and logs[log] == receipt['hashes'][text], 'criterion log')
        criteria.append(dict(criterion_sha256=sha(text.encode()), log=log, sha256=logs[log]))
    return dict(directory=spec['relative_dir'], hashes=spec['hashes'], builder=spec['builder'],
                reviewer=family, model=model, review='ACCEPT', protected_matched=True,
                unresolved_count=len(protected['unresolved']), runtime_flag=spec['runtime'],
                development_check='PASS', inputs=spec['inputs'], before=before, after=after,
                criteria=criteria)


# W23 describes a fixed historical roster. Only the two exact reviewed replacements
# below differ. Check the live files AND recover the captured bytes, with no Git,
# patch process, side effects, or paths derived from a submitted matrix.
W31 = PACKETS + 'W31-FAULTS/a1/'
W31_BUILD = 'ee56f949ad346576a09f2c9526e364dd1a5329bf'
W31_MERGE = '1137ff2109cb36f4bf8d5f11535c1693fed7eecb'
SUCCESSORS = {
    'scaffold/durable/test_composite_verification.py':
        (19345, '648a47743175fc791198acbaf752176b062f8bd2e76c88ec8852bf9b2b136f2e'),
    'scaffold/workspace/test_provider_settings.py':
        (20801, '861d2d7f6c1541b08ef197e5c2f1cf8295b17cf33dca999671405e79091823a5'),
}
W31_RECORDS = {
    'integration.json': 'c5f1aee54ceef253823aebfd45fc786ad15786d9c7b36124084bc9dabab9cd14',
    'review.md': '39612f9f36cd6d7c1f2e4a110418fead5186d89f72fb9b53ab5a884301fc2063',
    'protected.json': '92cc98208782b221e9e7e20eafbac2919ce241864ea8fadef8ea9ea521f84e9f',
    'change.diff': 'aa4634f48ee95c345e17cc41edd8ff4478b881a26d3ead24caee59a8b7897a5c',
}


def w31_check(records):
    for name, pin in W31_RECORDS.items():
        require(sha(records[name]) == pin, 'W31 evidence')
    record = parse(records['integration.json'])
    review = records['review.md'].decode().splitlines()
    protection = parse(records['protected.json'])
    require(record['id'] == 'W31-FAULTS' and record['commit'] == W31_MERGE
            and record['built_commit'] == W31_BUILD and review[0] == 'ACCEPT'
            and review[1] == 'family=claude model=claude-sonnet-5-5 reviewed_sha=' + W31_BUILD
            and protection['matched'] is True and protection['continuation_head'] == W31_MERGE,
            'W31 review and merge')
    for phase, rev in (('before', W31_BUILD), ('after', W31_MERGE)):
        by_log = {r['log']: r for r in record[phase].values()}
        require(len(by_log) == 6, 'W31 log set')
        for task in ('W18-LOCAL', 'W03-COMPOSITE'):
            for group in ('test', 'contract', 'security'):
                log = f'{phase}-a-{task}-{group}.log'
                row = by_log[log]
                require(row['revision'] == rev and zero(row['exit']), 'W31 check')
                load(W31 + log, row['sha256'])


def captured(path, current, section, meta):
    # Only the seven context hunks of the fixed W31 patch. Both sides are pinned.
    size, pin = SUCCESSORS[path]
    lines = verified(current, size, pin).splitlines(keepends=True)
    header = ('a/' + path + ' b/' + path + '\n').encode()
    require(section.startswith(header), 'W31 source')
    hunks = re.split(rb'(?m)^@@ -(\d+),(\d+) \+(\d+),(\d+) @@[^\n]*\n', section)[1:]
    require(len(hunks) == (25 if path.startswith('scaffold/durable/') else 10), 'W31 hunk count')
    old, cursor = [], 0
    for index in range(0, len(hunks), 5):
        a, n, b, m = map(int, hunks[index:index+4])
        block = hunks[index+4].splitlines(keepends=True)
        require(all(line[:1] in (b' ', b'-', b'+') for line in block), 'W31 hunk marker')
        before = [line[1:] for line in block if line[:1] != b'+']
        after = [line[1:] for line in block if line[:1] != b'-']
        require(cursor <= b-1 and len(before) == n and len(after) == m
                and lines[b-1:b-1+m] == after, 'W31 successor context')
        old.extend(lines[cursor:b-1])
        require(len(old) == a-1, 'W31 original position')
        old.extend(before)
        cursor = b-1+m
    # The original capture hashed Windows CRLF checkout bytes, then checked its LF Git blob.
    original = b''.join(old + lines[cursor:]).replace(b'\n', b'\r\n')
    return verified(original, meta['bytes'], meta['sha256'])


def w31_originals(paths):
    records = {k: load(W31 + k) for k in W31_RECORDS}
    w31_check(records)
    parts = records['change.diff'].split(b'diff --git ')
    require(len(parts) == 3 and not parts[0], 'W31 diff set')
    return {path: captured(path, load(path), section, paths[path])
            for path, section in zip(SUCCESSORS, parts[1:], strict=True)}


def artifacts(dev):
    paths = dev['paths']
    covered = set()
    for spec in dev['integrations'].values():
        for item in spec['inputs']:
            path = item['name']
            covered.add(path)
            require((item['reviewed_blob'] == paths[path]['current_blob']) is item['unchanged_since'],
                    'artifact binding')
    require(covered == paths.keys() and len(paths) == 103, 'artifact roster')
    files = {}
    historical = w31_originals(paths)
    for path, meta in paths.items():
        raw = historical[path] if path in historical else load(path, meta['sha256'], meta['bytes'])
        lf = raw.replace(b'\r\n', b'\n')
        require(any(hashlib.sha1(b'blob %d\0' % len(b) + b).hexdigest() == meta['current_blob']
                    for b in (raw, lf)), 'Git blob')
        files[path] = lf
    return files


def supplements(dev, files):
    pins = dev['supplements']
    os_path = PACKETS + 'W14/a1/s9-public-metadata.json'
    web_path = PACKETS + 'W21-STAGE/a1/s9-markup-checks.json'
    require(pins.keys() == {os_path, web_path}, 'supplement roster')
    os_obs, web = (parse(load(k, pins[k]['sha256'], pins[k]['bytes'])) for k in (os_path, web_path))
    report = files['reports/W14_FIXTURE.md'].decode()
    deb, registry = os_obs['debian'], os_obs['registry']
    require(os_obs['admission'] == 'WITHHELD' and os_obs['selection'] is None
            and os_obs['execution'] == os_obs['signed_rollback'] == 'NOT_RUN'
            and deb['signature'] == 'PRESENT_NOT_VERIFIED' and deb['installed'] is False
            and all(os_obs[x] in report for x in ('pinned_plan', 'local_observations')),
            'OS limits')
    packages = {}
    for name, item in deb['inputs'].items():
        require(name in report and item['sha256'] in report, 'Debian identity')
        packages[name] = dict(bytes=item['bytes'], sha256=item['sha256'])
    manifests = {}
    for name, item in registry.items():
        digest = item['observed_digest']
        require(item['match'] is True and digest == item['pin'], 'registry identity')
        if name.endswith('_amd64'):
            parent = registry[name[:-6]]['linux_amd64']
            require(parent == [dict(digest=digest, bytes=item['bytes'])], 'child identity')
        if name != 'akmods_amd64':
            require(digest in report, 'Fedora reference')
        manifests[name] = dict(bytes=item['bytes'], digest=digest)
    require(web['reviewed_merge'] == dev['integrations']['W21-STAGE']['merge']
            and web['checker_sha256'] == dev['paths']['scaffold/website/test_static_preview.py']['sha256']
            and all(pin == sha(files['scaffold/website/hex-genesis/' + f]) for f, pin in web['pins'].items()),
            'page references')
    substitutions = web['substitutions']
    require(len(substitutions) == 16 and [k for k, v in substitutions.items()
            if v == 'unreviewed projection'] == ['art-empty', 'art-hidden', 'policy'], 'page scope')
    return dict(pins=pins, L01=dict(debian=packages, manifests=manifests),
                L18=dict(page_lf_sha256=web['pins'], controls=substitutions))


def examples(files):
    # Historical temporary outputs are attested by reports. No ZIP is opened.
    desk = files['reports/W15_WORKSPACE.md'].decode()
    channels = files['reports/W22_CHANNELS.md'].decode()
    portfolios = re.findall(r'- (Prints|Glass) `(wo-\w+)` completed in ([\d.]+) active seconds\. '
                            r'The (\d+)-byte ZIP has SHA-256 `([0-9a-f]{64})`', desk)
    routes = re.findall(r'\| (resume|dj|transfer) \| (\w+) \| (wo-\w+) \| ([\d.]+) \| '
                        r'(\d+) \| ([0-9a-f]{64}) \|', channels)
    require(len(portfolios) == 2 and len(routes) == 4, 'sample ZIP reports')
    samples = [('W15-WORKSPACE', 'desk', *row) for row in portfolios]
    samples += [('W22-CHANNELS', *row) for row in routes]
    return [dict(source=source, route=route, sample=sample, job=job, active_seconds=float(seconds),
                 bytes=int(size), sha256=digest)
            for source, route, sample, job, seconds, size, digest in samples]


def reconcile():
    acceptance, dev = (parse(load(path, pin)) for path, pin in CAPTURES.items())
    ids = [f'L{i:02}' for i in range(1, 21)]
    require(dev['acceptance_sha256'] == CAPTURES[REQUIREMENTS]
            and [g['id'] for g in acceptance['gates']] == list(dev['gates']) == ids,
            'source order')
    specs = dev['integrations']
    require(len(specs) == 35 and set(sum(dev['gates'].values(), [])) == specs.keys(), 'roster')
    files = artifacts(dev)
    extra = supplements(dev, files)
    packets, originals = {}, {}
    for name, spec in specs.items():
        directory = spec['relative_dir']
        require(re.fullmatch(PACKETS + re.escape(name) + r'/a[1-9]\d*', directory), 'packet directory')
        raw = [load(directory + '/' + f, spec['hashes'][f])
               for f in ('integration.json', 'review.md', 'protected.json')]
        originals[name] = (name, spec, parse(raw[0]), raw[1].decode(), parse(raw[2]))
        packets[name] = packet(*originals[name])
    gates = [{**g, 'reviewed': dev['gates'][g['id']]} for g in acceptance['gates']]
    evidence = dict(captures=CAPTURES, requirements={k: v for k, v in acceptance.items() if k != 'gates'},
                    development={k: dev[k] for k in ('utc', 'base', 'scope')},
                    supplements=extra, historical_zip_reports=examples(files),
                    integrations=packets, artifacts=dev['paths'])
    return gates, evidence, originals


def assessment(matrix):
    # Pin editorial judgments independently of the sourcebook and receipt joins.
    return [{k: v for k, v in matrix.items() if k not in ('gates', 'evidence')},
            [{k: v for k, v in g.items() if k not in ('journey', 'requirement', 'reviewed')}
             for g in matrix['gates']]]


def verify(matrix, required, evidence):
    require(matrix['mode'] == 'LOCAL_DEVELOPMENT_EVIDENCE_ONLY' and matrix['status'] == 'BLOCKED'
            and matrix['release']['admission'] == matrix['release']['public_launch'] == 'WITHHELD'
            and matrix['release']['published'] is False, 'release boundary')
    for row, gate in zip(matrix['gates'], required, strict=True):
        require(all(row[k] == v for k, v in gate.items()), 'gate order, requirement or association')
        require(row['development']['status'] == 'PASS'
                and row['release']['status'] in ('BLOCKED', 'NOT_RUN'), 'scope')
    require(sha(canonical(assessment(matrix))) == ASSESSMENT_SHA, 'assessment')
    # JSON representation distinguishes true from 1 and 0 from 0.0.
    require(canonical(matrix['evidence']) == canonical(evidence), 'receipt projection')


def refused(check, *args):
    try:
        check(*args)
    except (ValueError, KeyError, TypeError):
        return
    raise ValueError('negative control escaped ' + check.__name__)


def altered(obj, path, value=...):
    result = deepcopy(obj)
    node = result
    for key in path[:-1]:
        node = node[key]
    if value is ...:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return result


def contract(matrix, required, evidence, originals):
    verify(parse(canonical(matrix)), required, evidence)
    gates = matrix['gates']
    for change in (gates[1:], gates + gates[-1:], gates[::-1], gates[:1] * 20):
        refused(verify, dict(matrix, gates=change), required, evidence)
    for path, value in [
        (['gates', 2, 'reviewed'], gates[1]['reviewed']),
        (['gates', 0, 'requirement'], gates[1]['requirement']),
        (['gates', 4, 'release', 'status'], 'PASS'),
        (['gates', 0, 'historical_gates', 'licenses', 0, 'status'], 'NOT_RUN'),
        (['gates', 11, 'observations', 0, 'status'], 'PASS'),
        (['gates', 11, 'release', 'unmet'], 'Automatic failover verified'),
        (['gates', 12, 'machines'], 2),
        (['gates', 12, 'operation'], 'remote_shell'),
        (['gates', 19, 'rubric_score'], 1),
        (['unknowns', 'energy'], 0),
        (['status'], 'PASS'), (['mode'], 'RELEASE'),
        (['release', 'owner_approval'], 'APPROVED'), (['release', 'admission'], 'ACCEPT'),
        (['release', 'public_launch'], 'PASS'), (['release', 'activation'], True),
        (['release', 'supported_platforms'], ['Fedora', 'Android']),
        (['release', 'artifact_hashes'], [evidence['historical_zip_reports'][0]['sha256']]),
        (['support', 'license'], 'CLEARED'), (['support', 'ownership'], 'new executor'),
        (['cross_journey', 'checks', 2, 1], 'PASS'),
        (['evidence', 'development', 'base'], evidence['requirements']['base']),
        (['evidence', 'integrations', 'W17'], evidence['integrations']['W16']),
        (['evidence', 'integrations', 'W17', 'protected_matched'], 1),
        (['evidence', 'historical_zip_reports', 0, 'bytes'], True),
        (['evidence', 'integrations', 'W17', 'after', 'commands', 'test', 'exit'], 0.0),
    ]:
        refused(verify, altered(matrix, path, value), required, evidence)

    # Exercise the receipt joins directly, after the upstream digest boundary.
    case = originals['W17']
    other = originals['W16']
    refused(packet, *case[:2], *other[2:])
    refused(packet, *case[:3], other[3], case[4])
    refused(packet, *case[:4], other[4])
    for field, value in [('family=claude', 'family=codex'), ('ACCEPT', 'REJECT'),
                         ('claude-sonnet-5-5', 'claude-other'), ('ACCEPT', 'ACCEPT forged')]:
        refused(packet, *case[:3], case[3].replace(field, value, 1), case[4])
    for key, value in [('matched', 1), ('matched', False), ('validator_exit', False),
                       ('continuation_head', other[1]['merge']), ('manifest_drift', ['drift'])]:
        refused(packet, *case[:4], dict(case[4], **{key: value}))
    for phase in ('before', 'after'):
        cmd = [phase, 'test']
        for path, value in [
            ([phase, 'contract'], ...), (cmd + ['exit'], ...), (cmd + ['exit'], False),
            (cmd + ['exit'], 0.0), (cmd + ['exit'], 1), (cmd + ['branch'], 'unrelated'),
            (cmd + ['command'], other[2][phase]['test']['command']),
            (cmd + ['revision'], other[2][phase]['test']['revision']),
            (cmd + ['log'], '../test.log'), (cmd + ['seconds'], True),
            (['hashes', next(iter(case[2]['hashes']))], '0' * 64)
        ]:
            refused(packet, *case[:2], altered(case[2], path, value), *case[3:])
    for (name, key) in CHECKOUT:
        source = originals[name]
        refused(packet, *source[:2], altered(source[2], ['after', key, 'command'],
                                             source[2]['before'][key]['command']), *source[3:])


def security():
    records = {k: load(W31 + k) for k in W31_RECORDS}
    for name, raw in records.items():
        changed = raw.replace(W31_BUILD.encode(), b'0'*40) if W31_BUILD.encode() in raw else raw[:-1]+b'x'
        require(changed != raw, 'mutation')
        refused(w31_check, {**records, name: changed})
    paths = parse(load(ROSTER, CAPTURES[ROSTER]))['paths']
    sections = records['change.diff'].split(b'diff --git ')[1:]
    for path, section in zip(SUCCESSORS, sections, strict=True):
        current, meta = load(path), paths[path]
        original = captured(path, current, section, meta)
        refused(captured, path, original, section, meta)
        refused(captured, path, current[:-1]+b'x', section, meta)
        refused(captured, path, current, section, dict(meta, sha256='0'*64))
        refused(captured, path, current, section, dict(meta, bytes=meta['bytes']-1))
        refused(captured, path, current, section.replace(b'\n+ ', b'\n- ', 1), meta)
    for text in (b'{"x":1,"x":2}', b'{"x":{"a":0,"a":1}}', b'NaN', b'Infinity', b'-Infinity',
                 b'1e400', b'{"x":1', b'{}\x00', b'\xff'):
        refused(parse, text)
    for path in ('../x', 'a/.', 'a//x', 'C:/x', 'x:y', '//host/a', r'a\b', 'x.', 'x ',
                 'NUL.py', 'COM1', 'FiLE~1.py', 'x\0y', '/etc/passwd', 'a/../b'):
        refused(parts, path)
    for mode, links, flags in [(stat.S_IFREG, 2, 0), (stat.S_IFLNK, 1, 0),
                               (stat.S_IFREG, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT)]:
        stub = type('Stat', (), dict(st_mode=mode, st_nlink=links, st_file_attributes=flags))
        refused(plain, stub, False)
    raw = load(ROSTER, CAPTURES[ROSTER])
    refused(verified, raw, len(raw), CAPTURES[REQUIREMENTS])
    refused(verified, raw[:-1], len(raw), sha(raw[:-1]))
    refused(verified, raw[:-1] + bytes([raw[-1] ^ 1]), len(raw), CAPTURES[ROSTER])
    refused(load, ROSTER, CAPTURES[ROSTER], None, 16)


def main():
    require(len(sys.argv) == 2 and sys.argv[1] in ('test', 'contract', 'security'), 'usage')
    checkout()
    gates, evidence, originals = reconcile()
    matrix = parse(load(RESULT, limit=512 * 1024))
    verify(matrix, gates, evidence)
    require(sha(load(SUMMARY).replace(b'\r\n', b'\n')) == SUMMARY_LF_SHA, 'summary')
    if sys.argv[1] == 'contract':
        contract(matrix, gates, evidence, originals)
    if sys.argv[1] == 'security':
        security()
    checkout()
    packets = evidence['integrations']
    count = sum(len(p[s]['commands']) for p in packets.values() for s in ('before', 'after'))
    print(f'{sys.argv[1]} PASS (local record only) | {len(gates)} gates | {len(packets)} packets | '
          f'{count} command records | {len(evidence["artifacts"])} historical files | 2 reviewed W31 successors | release BLOCKED | launch WITHHELD')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError):
        sys.exit('FAIL: W23 evidence invalid or unavailable. Launch withheld.')
