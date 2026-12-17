"""Offline Debian mirror media: stage the locked archives, then verify the content alone.

Layout is file:///mirror/debian and file:///mirror/debian-security. Stdlib, offline: no download,
mount, install, package execution or service. Source is read-only; staging writes only under WORK.
Nothing here is a new trust root: the pinned keyring, locks and signer fingerprints are the ones the
W14-DUAL/a1 evidence already holds, and a missing gpgv is reported as not_run, never as verified.
"""
import argparse, datetime, email.utils, gzip, hashlib, io, json, lzma, os, re, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The offline keyring and pool are intentionally kept out of Git. The immutable
# artifact source is mounted by Windows or its dedicated hexgenie WSL distro.
HIVE = Path('D:/hive-work' if os.name == 'nt' else '/mnt/d/hive-work')
LOCAL = ROOT / 'ledger/overseer/packets'
SHARED = HIVE / 'hx-resume-20261213/integration/ledger/overseer/packets'
PACKETS = LOCAL if (LOCAL / 'W14-GUEST/a1/debian/debian-2025.gpg').is_file() and (
    LOCAL / 'W14-DUAL/a1/mirror1').is_dir() else SHARED
A1 = PACKETS / 'W14-DUAL/a1'            # locks2.json (meta1), actual mirror1 pool
GUEST = PACKETS / 'W14-GUEST/a1/debian'  # offline-plans.json (older bootstrap archives), keyring
WORK = HIVE / 'genesis-checks-1217/mirror'
PINS = dict(  # same digests the W14-DUAL cache.py / indexes.py already assert
    locks='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59',
    plans='f212a312dd38d5b6d0c2e4910940100e7239fa236148fe7fad99b5fa42b07e49',
    keys='506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017')
SIGNER = {'trixie-security': '89C87ACEA5DD6B8E6A7068808E9F831205B4BA95'}
SIGNER_DEFAULT = 'B8E5F13176D2A7A75220028078DBA3BC47EF2265'
LIMIT = 700_000_000  # bytes of pool allowed into one staging
INDEX = 'main/binary-amd64/Packages'
sha = lambda b: hashlib.sha256(b).hexdigest()
group = lambda s: 'debian-security' if s == 'trixie-security' else 'debian'


def guard():
    for d in [ROOT, ROOT / 'ledger/overseer', LOCAL / 'W14-DUAL/a1',
              A1.parents[4], A1.parents[2], A1, GUEST.parent, WORK]:
        if os.path.lexists(d / 'STOP'):
            raise RuntimeError('STOP present at ' + str(d))


def load(a1=A1, guest=GUEST):
    """Pinned lock, older bootstrap plan and keyring path. Any drift is a ValueError."""
    paths = dict(locks=a1 / 'meta1/locks2.json', plans=guest / 'offline-plans.json', keys=guest / 'debian-2025.gpg')
    guard()
    data = {k:p.read_bytes() for k,p in paths.items()}
    for k, p in paths.items():
        if sha(data[k]) != PINS[k]:
            raise ValueError(k + ' pin mismatch: ' + str(p))
    return json.loads(data['locks']), json.loads(data['plans']), paths['keys']


class Mem:  # {relative path: bytes}
    def __init__(s, d): s.d = d
    def names(s): return set(s.d)
    def read(s, r): return s.d[r]


class Tree(Mem):
    def __init__(s, root):
        s.root = Path(root)
    def names(s): return {p.relative_to(s.root).as_posix() for p in s.root.rglob('*') if p.is_file()}
    def read(s, r): return (s.root / r).read_bytes()


class Tar(Mem):
    """Members are mirror/<rel>. Structure problems are collected in .bad, content read lazily."""
    def __init__(s, path):
        s.t, s.bad, s.m, last = tarfile.open(path), [], {}, ''
        for i in s.t.getmembers():
            n = i.name
            if not (i.isreg() and n.startswith('mirror/') and '..' not in n.split('/') and not n.startswith('/')):
                s.bad.append('bad member ' + n); continue
            if (i.mode, i.mtime, i.uid, i.gid, i.uname, i.gname) != (0o444, 0, 0, 0, '', ''):
                s.bad.append('metadata not normalised: ' + n)
            if n <= last: s.bad.append('unsorted or duplicate: ' + n)
            last = n; s.m[n[7:]] = i
    def names(s): return set(s.m)
    def read(s, r): return s.t.extractfile(s.m[r]).read()
    def close(s): s.t.close()


def expected(lock, old):
    """rel -> (sha256|None, size|None), derived from the locks alone. None = derived from signed Release."""
    e, bad = {}, []
    for s, pin in lock['inputs'].items():
        d = group(s) + '/dists/' + s + '/'
        e[d + 'InRelease'] = (pin['release'], None)
        h, n = pin['files'][INDEX + '.xz']
        e[d + INDEX + '.xz'] = (h, n); e[d + 'main/binary-amd64/by-hash/SHA256/' + h] = (h, n)
        if s == 'trixie':
            for x in ('Release', 'Release.gpg', INDEX + '.gz'): e[d + x] = (None, None)
    for x in list(lock['packages'].values()) + list(old['packages'].values()):
        r = group(x.get('suite')) + '/' + x['Filename']
        v = (x['SHA256'], int(x['Size']))
        if '..' in r.split('/') or not x['Filename'].startswith('pool/'): bad.append('bad Filename ' + r)
        if e.setdefault(r, v) != v: bad.append('conflicting lock entries for ' + r)
    return e, bad


def release(text):
    """Fields and SHA256 block of a clearsigned InRelease (dash-escaping removed)."""
    body = re.sub(r'(?m)^- ', '', text.split('\n\n', 1)[1].split('-----BEGIN PGP SIGNATURE-----')[0])
    f = dict(re.findall(r'(?m)^([A-Za-z-]+): (.*)$', body))
    return f, {m[2]: (m[0], int(m[1])) for m in re.findall(r'(?m)^ ([0-9a-f]{64}) +(\d+) (\S+)$', body.split('SHA256:\n')[1])}, body


def gpg(gpgv, keys, files, name, sig=None, signed=None):
    with tempfile.TemporaryDirectory() as t:
        for n, b in files.items(): (Path(t) / n).write_bytes(b)
        trusted = Path(keys).read_bytes()
        if sha(trusted) != PINS['keys']: raise ValueError('changed keyring')
        (Path(t) / 'keys.gpg').write_bytes(trusted)  # MSYS gpgv requires the explicit ./ path.
        r = subprocess.run([gpgv, '--status-fd', '1', '--keyring', './keys.gpg'] + [n for n in (sig, signed or name) if n],
                           cwd=t, capture_output=True, timeout=30)
    return r.returncode == 0, sorted(set(re.findall(rb'VALIDSIG (\w+)', r.stdout)))


def check(src, lock, old, now, keys=None, gpgv=None):
    """Independent content verification. Returns dict(errors=[...], ...); errors empty means verified."""
    err = []
    e, bad = expected(lock, old); err += bad
    have = src.names()
    err += ['missing ' + r for r in sorted(set(e) - have)] + ['unexpected ' + r for r in sorted(have - set(e))]
    err += getattr(src, 'bad', [])
    for r in sorted(set(e) & have):
        h, n = e[r]; b = src.read(r)
        if h and sha(b) != h: err.append('tampered (sha256) ' + r)
        elif n is not None and len(b) != n: err.append('wrong size ' + r)
    sig = 'not_run'
    if gpgv and keys:
        if sha(Path(keys).read_bytes()) != PINS['keys']: err.append('keyring pin mismatch')
        sig = 'checking'
    idx = {}
    for s, pin in lock['inputs'].items():
        d, rel = group(s) + '/', group(s) + '/dists/' + s + '/'
        if rel + 'InRelease' not in have or rel + INDEX + '.xz' not in have: continue
        raw = src.read(rel + 'InRelease'); f, block, body = release(raw.decode())
        if f.get('Codename') != s or f.get('Origin') != 'Debian': err.append(s + ': wrong Codename/Origin')
        if email.utils.parsedate_to_datetime(f['Date']) > now + datetime.timedelta(minutes=1): err.append(s + ': Date in future')
        until = f.get('Valid-Until')
        if until and email.utils.parsedate_to_datetime(until) <= now: err.append('stale ' + s + ': Valid-Until ' + until)
        if (until or None) != (pin['until'] or None): err.append(s + ': Valid-Until differs from lock')
        xz = src.read(rel + INDEX + '.xz')
        if block.get(INDEX + '.xz') != (sha(xz), len(xz)): err.append(s + ': Packages.xz not matching signed Release')
        try: pk = lzma.decompress(xz)
        except lzma.LZMAError: err.append(s + ': Packages.xz not decodable'); continue
        if block.get(INDEX) != (sha(pk), len(pk)) or sha(pk) != pin['files'][INDEX][0]: err.append(s + ': Packages differs from Release/lock')
        idx[s] = {}
        for st in pk.decode().split('\n\n'):
            m = dict(re.findall(r'(?m)^(Filename|Size|SHA256): (\S+)$', st))
            if 'Filename' in m: idx[s][m['Filename']] = (m['SHA256'], int(m['Size']))
        if s == 'trixie':
            for k in ('Release', 'Release.gpg', INDEX + '.gz'):
                if rel + k not in have: break
            else:
                rel_b, gz = src.read(rel + 'Release'), src.read(rel + INDEX + '.gz')
                if rel_b != body.encode(): err.append('trixie Release differs from signed InRelease payload')
                if block.get(INDEX + '.gz') != (sha(gz), len(gz)): err.append('trixie Packages.gz not matching signed Release')
                try:
                    if gzip.decompress(gz) != pk: err.append('trixie Packages.gz decodes differently from Packages.xz')
                except OSError: err.append('trixie Packages.gz not decodable')
        want = SIGNER.get(s, SIGNER_DEFAULT)
        if sig != 'not_run':
            ok, fp = gpg(gpgv, keys, {'InRelease': raw}, 'InRelease')
            if not ok or len(fp) < 2 or want.encode() not in fp: err.append(s + ': InRelease signature not valid'); sig = 'failed'
            if s == 'trixie' and rel + 'Release.gpg' in have and rel + 'Release' in have:
                ok, fp = gpg(gpgv, keys, {'Release': src.read(rel + 'Release'), 'Release.gpg': src.read(rel + 'Release.gpg')}, 'Release', 'Release.gpg', 'Release')
                if not ok or len(fp) < 2 or want.encode() not in fp: err.append('trixie Release.gpg signature not valid'); sig = 'failed'
    for x in list(lock['packages'].values()) + list(old['packages'].values()):  # pool objects agree with the signed index
        s = x.get('suite') or 'trixie'
        if s in idx and idx[s].get(x['Filename']) != (x['SHA256'], int(x['Size'])): err.append('not in signed ' + s + ' index: ' + x['Filename'])
    if sig == 'checking':
        sig = 'verified' if not err and set(idx) == set(lock['inputs']) and idx else 'failed'
    return dict(errors=err, files=len(have), expected=len(e), signature=sig)


def verify(src, lock, old, now, keys=None, gpgv=None):
    r = check(src, lock, old, now, keys, gpgv)
    if r['errors']: raise ValueError('%d problem(s), first: %s' % (len(r['errors']), r['errors'][:5]))
    return r


def media(tree, files, tar):
    """Deterministic USTAR: sorted, flat files, uid/gid 0, mode 0444, mtime 0, no directory entries."""
    with open(tar, 'xb') as f, tarfile.open(fileobj=f, mode='w', format=tarfile.USTAR_FORMAT) as t:
        for r in sorted(files):
            i = tarfile.TarInfo('mirror/' + r); p = Path(tree) / r
            i.size, i.mode, i.mtime = p.stat().st_size, 0o444, 0
            with p.open('rb') as g: t.addfile(i, g)
    with open(tar, 'rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def stage(src, dest, now=None, gpgv=None, a1=A1, guest=GUEST):
    """Verify src, copy exactly the locked set to dest/mirror, build dest/mirror.tar, re-verify both."""
    guard()
    now = now or datetime.datetime.now(datetime.timezone.utc)
    dest, src = Path(dest), Path(src)
    if not dest.resolve().is_relative_to(WORK.resolve()) or dest.exists(): raise ValueError('dest must be a new path under ' + str(WORK))
    lock, old, keys = load(a1, guest)
    e, _ = expected(lock, old)
    if sum(n or 0 for _, n in e.values()) > LIMIT: raise ValueError('over staging bound')
    verify(Tree(src), lock, old, now, keys, gpgv)
    tree = dest / 'mirror'
    for r in sorted(e):
        guard(); (tree / r).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src / r, tree / r)
    digest = media(tree, e, dest / 'mirror.tar')
    a, tar = verify(Tree(tree), lock, old, now, keys, gpgv), Tar(dest / 'mirror.tar')
    try: b = verify(tar, lock, old, now, keys, gpgv)
    finally: tar.close()
    rec = dict(files=len(e), packages=sum(r.endswith('.deb') for r in e), tar_sha256=digest,
               tar_bytes=(dest / 'mirror.tar').stat().st_size, locks=PINS['locks'], plans=PINS['plans'], keys=PINS['keys'],
               layout=['file:///mirror/debian', 'file:///mirror/debian-security'], signature=a['signature'] if a['signature'] == b['signature'] else 'mixed')
    (dest / 'stage.json').write_text(json.dumps(rec, indent=1, sort_keys=True) + '\n')
    return rec


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('cmd', choices=['stage', 'verify']); ap.add_argument('path'); ap.add_argument('dest', nargs='?')
    ap.add_argument('--gpgv', default=shutil.which('gpgv')); ap.add_argument('--require-signature', action='store_true')
    a = ap.parse_args()
    if a.require_signature and not a.gpgv: sys.exit('gpgv not found')
    if a.cmd == 'stage': print(json.dumps(stage(a.path, a.dest, gpgv=a.gpgv), indent=1))
    else:
        lock, old, keys = load()
        src = Tar(a.path) if a.path.endswith('.tar') else Tree(a.path)
        try:
            r = verify(src, lock, old, datetime.datetime.now(datetime.timezone.utc), keys, a.gpgv)
            guard()
        finally:
            if isinstance(src, Tar): src.close()
        print(json.dumps(r)); sys.exit(1 if a.require_signature and r['signature'] != 'verified' else 0)
