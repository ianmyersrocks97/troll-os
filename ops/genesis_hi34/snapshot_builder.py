"""Scratch builder (not shipped): trims saved anonymous upstream responses + local pack read into one snapshot."""
import json, hashlib, zlib, struct, base64, os, sys
UP = 'D:/hive-work/genesis-checks-1217/hi34/up/'
REPO = 'D:/hive-work/genesis-1217/'
L = lambda f: json.load(open(UP + f))
sha = lambda b: hashlib.sha256(b).hexdigest()
raw = {f: sha(open(UP + f, 'rb').read()) for f in sorted(os.listdir(UP))}

# ---- git pack reader (data only; idx v2) ----
PACK = 'D:/hive-work/hx-resume-20261213/acquisition/sources/09/.git/objects/pack/pack-5d163aa4a04284eb82e4f8d224495b48db6843ad'
idx = open(PACK + '.idx', 'rb').read(); pk = open(PACK + '.pack', 'rb')
assert idx[:8] == b'\xfftOc\x00\x00\x00\x02'
n = struct.unpack('>I', idx[8 + 255 * 4:8 + 256 * 4])[0]
names = idx[8 + 1024:8 + 1024 + 20 * n]; offs = 8 + 1024 + 20 * n + 4 * n
big = offs + 4 * n
def off_of(h):
    b = bytes.fromhex(h)
    for i in range(n):
        if names[i * 20:i * 20 + 20] == b:
            o = struct.unpack('>I', idx[offs + 4 * i:offs + 4 * i + 4])[0]
            if o & 0x80000000: o = struct.unpack('>Q', idx[big + 8 * (o & 0x7fffffff):][:8])[0]
            return o
def read_at(o):
    pk.seek(o); c = pk.read(1)[0]; t = (c >> 4) & 7; sz = c & 15; s = 4
    while c & 0x80: c = pk.read(1)[0]; sz |= (c & 0x7f) << s; s += 7
    if t == 6:
        c = pk.read(1)[0]; d = c & 0x7f
        while c & 0x80: c = pk.read(1)[0]; d = ((d + 1) << 7) | (c & 0x7f)
        here = pk.tell(); base_t, base = read_at(o - d); pk.seek(here)
    elif t == 7:
        ref = pk.read(20).hex(); here = pk.tell(); base_t, base = read_at(off_of(ref)); pk.seek(here)
    z = zlib.decompressobj(); data = b''
    while not z.eof: data += z.decompress(pk.read(1 << 16))
    if t in (6, 7):
        # apply delta
        def vi(b, i):
            r = s = 0
            while True:
                c = b[i]; i += 1; r |= (c & 0x7f) << s; s += 7
                if not c & 0x80: return r, i
        _, i = vi(data, 0); tsz, i = vi(data, i); out = bytearray()
        while i < len(data):
            c = data[i]; i += 1
            if c & 0x80:
                of = sz2 = 0
                for k in range(4):
                    if c & (1 << k): of |= data[i] << (8 * k); i += 1
                for k in range(3):
                    if c & (16 << k): sz2 |= data[i] << (8 * k); i += 1
                out += base[of:of + (sz2 or 0x10000)]
            else: out += data[i:i + c]; i += c
        assert len(out) == tsz; return base_t, bytes(out)
    return t, data

locks = json.load(open(REPO + 'ledger/overseer/packets/W28/a1/hi-locks.json'))['rows']
g = locks['TGT-09']
want = {p: h for p, h in g['manifests'].items()}
want.update({p: v['sha256'] for p, v in g['notices'].items()})
tr = lambda f: {e['path']: e['sha'] for e in L(f)['tree'] if e['type'] == 'blob'}
t152, t153 = tr('gc_tree152.json'), tr('gc_tree153.json')
files = {}
for p, s256 in sorted(want.items()):
    bid = t152[p]; ty, data = read_at(off_of(bid)); assert ty == 3
    assert hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest() == bid, p
    files[p] = {'blob_v152': bid, 'sha256': sha(data), 'repo_sha256': s256, 'bytes': len(data), 'blob_v153': t153.get(p)}
    print(p, sha(data) == s256, bid == t153.get(p))

def npmv(f):
    d = L(f); di = d['dist']
    return {'name': d['name'], 'version': d['version'], 'license': d.get('license'), 'integrity': di['integrity'],
            'shasum': di['shasum'], 'fileCount': di.get('fileCount'), 'unpackedSize': di.get('unpackedSize'),
            'signatures': di['signatures'], 'scripts': sorted(d.get('scripts', {})),
            'dependencies': d.get('dependencies', {}), 'optionalDependencies': d.get('optionalDependencies', {}),
            'bundled': d.get('bundledDependencies') or d.get('bundleDependencies') or [], 'engines': d.get('engines'),
            'has_provenance': 'attestations' in di}
def att(f):
    for a in L(f)['attestations']:
        if 'slsa' in a['predicateType']:
            st = json.loads(base64.b64decode(a['bundle']['dsseEnvelope']['payload']))
            return {'subject': st['subject'][0]['name'], 'sha512_hex': st['subject'][0]['digest']['sha512'],
                    'repository': st['predicate']['buildDefinition']['externalParameters']['workflow']['repository'],
                    'workflow': st['predicate']['buildDefinition']['externalParameters']['workflow']['path'],
                    'git_commit': st['predicate']['buildDefinition']['resolvedDependencies'][0]['digest']['gitCommit']}
keys = {k['keyid']: k for k in L('npm_keys.json')['keys']}
bs = L('gh_bs3_rel.json'); asset = [a for a in bs['assets'] if a['name'] == 'better-sqlite3-v12.11.1-node-v137-win32-x64.tar.gz'][0]
bsn = L('npm_bs3.json')
rel = lambda f, tag: [r for r in L(f) if r['tag_name'] == tag][0]
snap = {
 'schema': 1, 'retrieved_utc': '2026-12-16T21:20:00+00:00',
 'method': 'Anonymous unauthenticated GET of public GitHub REST and registry.npmjs.org JSON; no keys, no installs, no package or source execution. Gas City files read as data from the existing local object store.',
 'raw_response_sha256': raw,
 'ruflo': {
  'repo_license_spdx': L('gh_ruflo_repo.json')['license']['spdx_id'],
  'tags': {'v3.87.0': L('gh_ruflo_tag387.json')['object']['sha'], 'v3.88.0': L('gh_ruflo_tag388.json')['object']['sha']},
  'releases': {t: {'published_at': rel('gh_ruflo_rel.json', t)['published_at'], 'prerelease': rel('gh_ruflo_rel.json', t)['prerelease']} for t in ('v3.87.0', 'v3.88.0')},
  'npm': {'ruflo@3.87.0': npmv('npm_ruflo_387.json'), 'ruflo@3.88.0': npmv('npm_ruflo_388.json'),
          '@claude-flow/cli@3.87.0': npmv('npm_cli_387.json'), '@claude-flow/cli@3.88.0': npmv('npm_cli_388.json')},
  'attestations': {'ruflo@3.87.0': att('att_ruflo_3.87.0.json'), 'ruflo@3.88.0': att('att_ruflo_3.88.0.json'),
                   '@claude-flow/cli@3.87.0': att('att__claude-flow_2fcli_3.87.0.json'), '@claude-flow/cli@3.88.0': att('att__claude-flow_2fcli_3.88.0.json')},
  'registry_keys': {k: {'keytype': v['keytype'], 'expires': v.get('expires'), 'spki_b64': v['key']} for k, v in keys.items()},
  'no_license_field_latest': {n: {'version': L(f'npm_cf_{n}.json')['version'], 'license': L(f'npm_cf_{n}.json').get('license')} for n in ('memory', 'shared', 'security', 'mcp')},
  'better_sqlite3': {'version': bsn['version'], 'license': bsn['license'], 'install_script': bsn['scripts']['install'],
                     'asset': asset['name'], 'asset_sha256': asset['digest'].split(':', 1)[1], 'asset_bytes': asset['size']},
 },
 'gascity': {
  'repo_license_spdx': L('gh_gc_repo.json')['license']['spdx_id'],
  'tag_object_v1.5.2': L('gh_gc_tag.json')['object']['sha'], 'tag_v1.5.2_commit': L('gh_gc_tagobj.json')['object']['sha'],
  'tag_v1.5.2_verified': L('gh_gc_tagobj.json')['verification']['verified'], 'tag_v1.5.2_reason': L('gh_gc_tagobj.json')['verification']['reason'],
  'commit_v1.5.2_verified': L('gh_gc_c152.json')['commit']['verification']['verified'],
  'tag_v1.5.3_commit': L('gh_gc_tagobj153.json')['object']['sha'], 'tag_v1.5.3_verified': L('gh_gc_tagobj153.json')['verification']['verified'],
  'commit_v1.5.3_verified': L('gh_gc_c153.json')['commit']['verification']['verified'],
  'releases': {t: {'published_at': rel('gh_gc_rel.json', t)['published_at'], 'prerelease': rel('gh_gc_rel.json', t)['prerelease']} for t in ('v1.5.2', 'v1.5.3')},
  'files': files,
 },
}
os.makedirs(REPO + 'ops/genesis_hi34', exist_ok=True)
open(REPO + 'ops/genesis_hi34/upstream_snapshot.json', 'w', newline='\n').write(json.dumps(snap, indent=1, sort_keys=True) + '\n')
print('ok')
