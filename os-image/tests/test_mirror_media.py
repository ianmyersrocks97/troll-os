"""Offline mirror media controls: missing, tampered, stale and extra negatives plus the actual approved artifacts.

Run: python -IB test_mirror_media.py            (subset negatives + full read-only check of the actual mirror)
     MIRROR_MEDIA_FULL=1 python -IB test_mirror_media.py   (also stage the whole mirror under WORK twice)
No network, VM, mount, install or Git write. Scratch is under WORK only and removed afterwards.
"""
import datetime, json, os, runpy, shutil, sys, tarfile, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace

m = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name('mirror_media.py'))))
UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # inside every Valid-Until, after every Date
REAL = (m.A1 / 'mirror1').is_dir() and (m.GUEST / 'offline-plans.json').is_file()
GPGV = shutil.which('gpgv')


def subset(lock, old):
    """One smallest package per suite, all real metadata, as an in-memory mirror."""
    pick = {}
    for n, x in lock['packages'].items():
        if int(x['Size']) < int(pick.get(x['suite'], (0, {'Size': 10**12}))[1]['Size']): pick[x['suite']] = (n, x)
    lk = dict(lock, packages=dict(pick.values()))
    ol = dict(old, packages={})
    e, _ = m.expected(lk, ol)
    return lk, ol, {r: (m.A1 / 'mirror1' / r).read_bytes() for r in e}


@unittest.skipUnless(REAL, 'actual W14 artifacts not present')
class Mirror(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.lock, c.old, c.keys = m.load()
        c.sub_lock, c.sub_old, c.files = subset(c.lock, c.old)

    def run_check(self, files=None, lock=None, now=NOW, gpgv=GPGV):
        return m.check(m.Mem(dict(self.files if files is None else files)), lock or self.sub_lock, self.sub_old, now, self.keys, gpgv)

    def bad(self, needle, **kw):
        r = self.run_check(**kw)
        self.assertTrue(any(needle in e for e in r['errors']), (needle, r['errors']))
        with self.assertRaises(ValueError): m.verify(m.Mem(kw.get('files') or self.files), kw.get('lock') or self.sub_lock, self.sub_old, kw.get('now', NOW), self.keys, kw.get('gpgv', GPGV))

    def mut(self, rel, f):
        d = dict(self.files); d[rel] = f(d[rel]); return d

    def pool(self):
        return next(r for r in self.files if r.endswith('.deb'))

    # -- positive
    def test_subset_verifies(self):
        r = self.run_check()
        self.assertEqual(r['errors'], [])
        self.assertEqual(r['signature'], 'verified' if GPGV else 'not_run')

    def test_pins_refuse_drift(self):
        with tempfile.TemporaryDirectory(dir=m.WORK if m.WORK.exists() else None) as t:
            g = Path(t) / 'meta1'; g.mkdir(); (g / 'locks2.json').write_bytes(json.dumps(self.lock).encode())
            with self.assertRaises(ValueError): m.load(Path(t), m.GUEST)

    def test_expected_set_matches_actual_mirror_manifest(self):
        e, bad = m.expected(self.lock, self.old)
        self.assertEqual(bad, [])
        self.assertEqual((len(e), sum(r.endswith('.deb') for r in e)), (391, 379))
        self.assertEqual(set(e), set(json.loads((m.A1 / 'mirror1.json').read_bytes())['files']))

    # -- negatives
    def test_missing_pool_file(self):
        d = dict(self.files); r = self.pool(); del d[r]; self.bad('missing ' + r, files=d)

    def test_missing_signed_metadata(self):
        d = dict(self.files); del d['debian/dists/trixie/InRelease']; self.bad('missing debian/dists/trixie/InRelease', files=d)

    def test_tampered_pool_same_size(self):
        r = self.pool(); self.bad('tampered (sha256) ' + r, files=self.mut(r, lambda b: b[:-1] + bytes([b[-1] ^ 1])))

    def test_truncated_pool(self):
        r = self.pool(); self.bad('tampered (sha256) ' + r, files=self.mut(r, lambda b: b[:-1]))

    def test_tampered_index(self):
        self.bad('tampered (sha256) debian-security/dists/trixie-security/main/binary-amd64/Packages.xz',
                 files=self.mut('debian-security/dists/trixie-security/main/binary-amd64/Packages.xz', lambda b: b[:-1] + bytes([b[-1] ^ 1])))

    def test_tampered_release(self):
        self.bad('tampered (sha256) debian/dists/trixie-updates/InRelease', files=self.mut('debian/dists/trixie-updates/InRelease', lambda b: b.replace(b'Codename: trixie-updates', b'Codename: trixie-updatez')))

    def test_extra_file(self):
        d = dict(self.files); d['debian/pool/main/x/x/x_1_all.deb'] = b'x'; self.bad('unexpected debian/pool/main/x/x/x_1_all.deb', files=d)

    def test_stale_after_valid_until(self):
        self.bad('stale trixie-updates', now=datetime.datetime(2026, 12, 22, 14, 12, 13, tzinfo=UTC))
        self.bad('stale trixie-security', now=datetime.datetime(2026, 12, 23, tzinfo=UTC))

    def test_not_yet_issued(self):
        self.bad('Date in future', now=datetime.datetime(2026, 12, 1, tzinfo=UTC))

    def test_lock_disagrees_with_signed_index(self):
        n, x = next(iter(self.sub_lock['packages'].items()))
        lk = dict(self.sub_lock, packages={**self.sub_lock['packages'], n: dict(x, SHA256='0' * 64)})
        self.bad('not in signed ' + x['suite'] + ' index', lock=lk, files=self.files)

    @unittest.skipUnless(GPGV, 'gpgv not installed: signature checks are an external prerequisite')
    def test_signature_negatives(self):
        self.bad('Release.gpg signature not valid', files=self.mut('debian/dists/trixie/Release.gpg', lambda b: b[:400] + bytes(b[400] ^ 0xFF for _ in range(1)) + b[401:]))
        # same-hash InRelease cannot be forged; a pin-matching but unsigned body fails on signature too
        lk = json.loads(json.dumps(self.sub_lock)); body = self.files['debian/dists/trixie/InRelease']
        forged = body.replace(b'Acquire-By-Hash: yes', b'Acquire-By-Hash: no')
        self.assertNotEqual(forged, body)
        lk['inputs']['trixie']['release'] = m.sha(forged)
        self.bad('trixie: InRelease signature not valid', lock=lk, files=self.mut('debian/dists/trixie/InRelease', lambda b: forged))

    def test_missing_gpgv_is_not_verified(self):
        self.assertEqual(self.run_check(gpgv=None)['signature'], 'not_run')

    # -- media tar
    def test_tar_is_deterministic_and_verifies(self):
        m.WORK.mkdir(parents=True, exist_ok=True)
        t = Path(tempfile.mkdtemp(dir=m.WORK))
        try:
            for r, b in self.files.items(): (t / 'tree' / r).parent.mkdir(parents=True, exist_ok=True); (t / 'tree' / r).write_bytes(b)
            a, b2 = m.media(t / 'tree', self.files, t / 'a.tar'), m.media(t / 'tree', self.files, t / 'b.tar')
            self.assertEqual(a, b2)
            self.assertEqual((t / 'a.tar').stat().st_size % 512, 0)
            ta = m.Tar(t / 'a.tar'); self.assertEqual(m.check(ta, self.sub_lock, self.sub_old, NOW, self.keys, GPGV)['errors'], []); ta.close()
            with tarfile.open(t / 'a.tar') as f: names = f.getnames()
            self.assertEqual(names, sorted(names)); self.assertTrue(all(n.startswith('mirror/') for n in names))
            # un-normalised metadata and a traversal member are refused
            with tarfile.open(t / 'c.tar', 'w', format=tarfile.USTAR_FORMAT) as w:
                for n, mt in (('mirror/' + self.pool(), 5), ('mirror/../evil', 0)):
                    i = tarfile.TarInfo(n); i.mtime, i.mode = mt, 0o444; w.addfile(i)
            tc = m.Tar(t / 'c.tar')
            self.assertTrue(any('not normalised' in e for e in tc.bad) and any('bad member' in e for e in tc.bad), tc.bad)
            self.assertTrue(m.check(tc, self.sub_lock, self.sub_old, NOW, self.keys, GPGV)['errors']); tc.close()
        finally:
            shutil.rmtree(t, ignore_errors=True)

    def test_stage_refuses_outside_work_and_existing(self):
        with self.assertRaises(ValueError): m.stage(m.A1 / 'mirror1', Path(tempfile.gettempdir()) / 'mirror-escape')
        with self.assertRaises(ValueError): m.stage(m.A1 / 'mirror1', m.WORK / '..' / 'escape')

    # -- actual approved artifacts
    def test_actual_mirror_verifies(self):
        r = m.verify(m.Tree(m.A1 / 'mirror1'), self.lock, self.old, NOW, self.keys, GPGV)
        self.assertEqual((r['files'], r['expected']), (391, 391))
        self.assertEqual(r['signature'], 'verified' if GPGV else 'not_run')

    @unittest.skipUnless(os.environ.get('MIRROR_MEDIA_FULL'), 'set MIRROR_MEDIA_FULL=1 to stage the full 406 MB mirror twice')
    def test_stage_full_twice_identical(self):
        recs = []
        m.WORK.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='verify-', dir=m.WORK) as folder:
            root = Path(folder).resolve(strict=True)
            self.assertEqual(root.parent, m.WORK.resolve(strict=True))
            for k in 'ab':
                recs.append(m.stage(m.A1 / 'mirror1', root / k, now=NOW, gpgv=GPGV))
            self.assertEqual(recs[0], recs[1])
            self.assertEqual((root / 'a/stage.json').read_bytes(), (root / 'b/stage.json').read_bytes())
        self.assertEqual(recs[0]['files'], 391)


if __name__ == '__main__':
    unittest.main(verbosity=2)
