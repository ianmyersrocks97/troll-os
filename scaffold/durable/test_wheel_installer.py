"""Offline tests for linux_wheel_install.py (no network, no pip): positive control + negatives.

  python test_wheel_installer.py [--out result.json]      (any python >= 3.9; Windows or Linux)
"""
import copy
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import linux_wheel_install as L  # noqa: E402

PYV = f"{sys.version_info[0]}.{sys.version_info[1]}"
BASE = "https://files.pythonhosted.org/packages/aa/bb/"


def make_wheel(members: dict, symlink=None) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in members.items():
            z.writestr(n, data)
        if symlink:
            zi = zipfile.ZipInfo(symlink)
            zi.external_attr = (0o120777 << 16)
            z.writestr(zi, "target")
    return b.getvalue()


class Env:
    def __init__(self, root: Path, wheels: dict):
        """wheels: {filename: (name, version, bytes)}"""
        self.root = root
        self.blobs = {BASE + fn: data for fn, (_, _, data) in wheels.items()}
        lines = []
        for fn, (name, ver, data) in wheels.items():
            lines.append(f"{name}=={ver} \\\n    --hash=sha256:{hashlib.sha256(data).hexdigest()}\n")
        self.lock = root / "requirements.lock"
        self.lock.write_text("".join(lines), encoding="utf-8")
        self.plan = {"target": {"python": PYV, "glibc": None}, "lock_sha256": L.sha_file(self.lock), "unresolved": [], "not_in_lock": [],
                     "packages": [{"name": n, "version": v, "filename": fn, "url": BASE + fn, "sha256": hashlib.sha256(d).hexdigest()}
                                  for fn, (n, v, d) in wheels.items()]}
        self.cache = root / "cache"
        self.fetch = lambda url: self.blobs[url]

    def run(self, venv_name="venv", plan=None, fetch=None):
        return L.install(plan or self.plan, self.lock, self.root / venv_name, self.cache, fetch or self.fetch)


def refused(fn, needle):
    try:
        fn()
    except L.Refused as e:
        return needle in str(e)
    return False


def main():
    results, tmp = {}, Path(tempfile.mkdtemp(prefix="wheel-test-"))
    good = {"alpha-1.0-py3-none-any.whl": ("alpha", "1.0", make_wheel({"alpha/__init__.py": "x=1\n", "alpha-1.0.dist-info/METADATA": "m\n"})),
            "beta-2.0-py3-none-any.whl": ("beta", "2.0", make_wheel({"beta/__init__.py": "y=2\n", "beta-2.0.dist-info/METADATA": "m\n"}))}

    def fresh(name, wheels=None):
        d = tmp / name
        d.mkdir()
        return Env(d, wheels or good)

    # positive control
    e = fresh("pos")
    m = e.run()
    results["positive_install_and_verify"] = m["files_verified"] == 4 and L.verify_existing(e.plan, e.root / "venv", e.cache)["files"] == 4
    site = next((e.root / "venv").glob("[Ll]ib/**/site-packages")) if list((e.root / "venv").glob("[Ll]ib/**/site-packages")) else None
    # bytes changed after install -> verify refuses
    target = next(Path(e.root / "venv").rglob("alpha/__init__.py"))
    target.write_bytes(b"x=666\n")
    results["tampered_installed_file_detected"] = refused(lambda: L.verify_existing(e.plan, e.root / "venv", e.cache), "differs")
    target.write_bytes(b"x=1\n")
    (target.parent.parent / "stray.py").write_text("evil")
    results["extra_file_detected"] = refused(lambda: L.verify_existing(e.plan, e.root / "venv", e.cache), "unexpected files")

    # parent's probe: traversal filename with an allowed lock hash must not delete outside the cache
    e = fresh("trav")
    sentinel = e.root / "outside.whl"
    sentinel.write_bytes(b"precious")
    data = good["alpha-1.0-py3-none-any.whl"][2]
    bad_plan = copy.deepcopy(e.plan)
    bad_plan["packages"][0]["filename"] = "../outside.whl"
    bad_plan["packages"][0]["url"] = BASE + "../outside.whl"
    results["traversal_filename_refused"] = refused(lambda: e.run(plan=bad_plan), "unsafe wheel filename")
    results["traversal_sentinel_untouched"] = sentinel.read_bytes() == b"precious"
    for evil in ("sub/x.whl", "..\\x.whl", "/abs.whl", "a..b/../c.whl", ".hidden.whl", "x.tar.gz"):
        p2 = copy.deepcopy(e.plan)
        p2["packages"][0]["filename"] = evil
        p2["packages"][0]["url"] = BASE + evil
        results[f"unsafe_name_{evil}"] = refused(lambda: e.run(plan=p2), "unsafe wheel filename")

    # existing cached file with wrong hash: refused AND kept
    e = fresh("mism")
    e.cache.mkdir()
    victim = e.cache / "alpha-1.0-py3-none-any.whl"
    victim.write_bytes(b"not the wheel")
    results["cached_mismatch_refused"] = refused(lambda: e.run(), "left untouched")
    results["cached_mismatch_not_deleted"] = victim.read_bytes() == b"not the wheel"

    # download that does not match: only own .part deleted, nothing cached
    e = fresh("dl")
    results["download_mismatch_refused"] = refused(lambda: e.run(fetch=lambda url: b"tampered"), "SHA-256 mismatch")
    results["download_mismatch_leaves_no_files"] = not any(e.cache.iterdir()) and not (e.root / "venv").exists()

    # a pre-existing temp file (ownership unproven) is refused and left untouched, never deleted
    e = fresh("partcollide")
    e.cache.mkdir()
    stranger = e.cache / "alpha-1.0-py3-none-any.whl.part"
    stranger.write_bytes(b"someone else's file")
    results["preexisting_part_refused"] = refused(lambda: e.run(), "pre-existing temp file")
    results["preexisting_part_not_deleted"] = stranger.read_bytes() == b"someone else's file" and not (e.root / "venv").exists()

    # plan integrity
    e = fresh("plan")
    p = copy.deepcopy(e.plan); p["lock_sha256"] = "0" * 64
    results["plan_lock_sha_mismatch_refused"] = refused(lambda: e.run(plan=p), "lock_sha256")
    p = copy.deepcopy(e.plan); p["not_in_lock"] = ["six"]
    results["plan_not_in_lock_refused"] = refused(lambda: e.run(plan=p), "not in the lock")
    p = copy.deepcopy(e.plan); del p["not_in_lock"]
    results["plan_missing_not_in_lock_field_refused"] = refused(lambda: e.run(plan=p), "not_in_lock")
    p = copy.deepcopy(e.plan); p["unresolved"] = [{"name": "x"}]
    results["plan_unresolved_refused"] = refused(lambda: e.run(plan=p), "unresolved")
    p = copy.deepcopy(e.plan); p["packages"][0]["sha256"] = "1" * 64
    results["plan_hash_not_in_lock_refused"] = refused(lambda: e.run(plan=p), "not in the lock")
    p = copy.deepcopy(e.plan); p["packages"][0]["url"] = "http://evil.example/alpha-1.0-py3-none-any.whl"
    results["non_pypi_url_refused"] = refused(lambda: e.run(plan=p), "PyPI wheel")
    p = copy.deepcopy(e.plan); p["target"]["python"] = "2.7"
    results["wrong_python_refused"] = refused(lambda: e.run(plan=p), "targets Python")

    # venv must be fresh
    e = fresh("venvex")
    (e.root / "venv").mkdir()
    results["existing_venv_refused"] = refused(lambda: e.run(), "already exists")

    # overlap between wheels / unsafe members: refused before any venv is created
    clash = dict(good)
    clash["gamma-3.0-py3-none-any.whl"] = ("gamma", "3.0", make_wheel({"alpha/__init__.py": "stolen\n"}))
    e = fresh("overlap", clash)
    results["wheel_overlap_refused"] = refused(lambda: e.run(), "overlaps") and not (e.root / "venv").exists()
    evilw = {"evil-1.0-py3-none-any.whl": ("evil", "1.0", make_wheel({"../escape.py": "x"}))}
    e = fresh("memtrav", evilw)
    results["member_traversal_refused"] = refused(lambda: e.run(), "unsafe archive member") and not (e.root / "escape.py").exists()
    sym = {"sym-1.0-py3-none-any.whl": ("sym", "1.0", make_wheel({"sym/__init__.py": "x"}, symlink="sym/link"))}
    e = fresh("symm", sym)
    results["symlink_member_refused"] = refused(lambda: e.run(), "symlink member")

    # cache must not be a symlink
    e = fresh("symcache")
    real = e.root / "real"; real.mkdir()
    try:
        os.symlink(real, e.cache, target_is_directory=True)
        results["symlink_cache_refused"] = refused(lambda: e.run(), "symlink")
    except (OSError, NotImplementedError):
        results["symlink_cache_refused"] = "SKIPPED: symlink creation not permitted here"

    ok = all(v is True or (isinstance(v, str) and v.startswith("SKIPPED")) for v in results.values())
    shutil.rmtree(tmp, ignore_errors=True)
    out = {"python": sys.version.split()[0], "platform": sys.platform, "installer_sha256": L.sha_file(HERE / "linux_wheel_install.py"),
           "overall": "PASS" if ok else "FAIL", "results": results}
    if "--out" in sys.argv:
        with open(sys.argv[sys.argv.index("--out") + 1], "x", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
    print(json.dumps(out, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
