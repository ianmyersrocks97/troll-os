"""Stdlib-only hash-checked wheel installer for the owned WSL distro `hexgenie` (no pip, no root, no apt).

  python3 linux_wheel_install.py install <plan.json> <requirements.lock> <NEW venv dir> <cache dir>
  python3 linux_wheel_install.py verify  <plan.json> <venv dir> <cache dir>     # uses this checkout's requirements.lock

Integrity rules (each has an offline negative test in test_wheel_installer.py):
  * the plan's lock_sha256 must equal the SHA-256 of the lock file given; every planned (name, version, sha256)
    must be in that lock; `unresolved` and `not_in_lock` must be empty (no unpinned dependency);
  * wheel filenames are plain basenames matching ^[A-Za-z0-9][A-Za-z0-9._+-]*\\.whl$ (no separators, no '..');
    the resolved destination must sit directly inside the resolved cache; the cache must not be a symlink;
  * a cached wheel with the wrong hash is REFUSED and left in place (never deleted); only this run's own
    `<name>.part` temp file is ever deleted;
  * downloads are verified (SHA-256) on the temp file BEFORE create-only hardlink publication into
    the same cache; a destination appearing during download is refused, never replaced;
  * only https://files.pythonhosted.org wheels; no sdists, so no build step can run; nothing is executed;
  * the venv must not exist (create-only). Archive members must be relative, free of '..', not symlinks;
    every file is created with exclusive-create, so any overlap (with a pre-existing file or another wheel)
    is refused rather than overwritten; afterwards EVERY installed file is re-hashed against the wheel bytes and
    no extra file or distribution may exist; a manifest of the result is written create-only;
  * the plan's target interpreter version and glibc must fit the running interpreter.
"""
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

SAFE_WHEEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*\.whl$")
URL_PREFIX = "https://files.pythonhosted.org/"
TRUSTED_LOCK = Path(__file__).resolve().parents[2] / "requirements.lock"
# Reviewed linux_wheel_plan.closure() for this lock. Do not infer completeness
# from the supplied plan or import packages from the environment under test.
EXPECTED_PACKAGES = frozenset({
    "click", "croniter", "dbos", "greenlet", "psycopg", "psycopg-binary",
    "python-dateutil", "pyyaml", "six", "sqlalchemy", "typing-extensions",
})


class Refused(SystemExit):
    pass


def refuse(msg):
    raise Refused("REFUSED: " + msg)


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def lock_hashes(lock: Path) -> dict:
    out, cur = {}, None
    for line in lock.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", line)
        if m:
            cur = (re.sub(r"[-_.]+", "-", m.group(1)).lower(), m.group(2))
            out[cur] = set()
        elif cur and "--hash=sha256:" in line:
            out[cur].add(line.split("sha256:")[1].split()[0].strip("\\ "))
    return out


def default_fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def check_plan(plan: dict, lock: Path, *, expected_packages=EXPECTED_PACKAGES):
    if not isinstance(plan, dict) or not isinstance(plan.get("packages"), list) or not plan["packages"]:
        refuse("plan must have a nonempty package list")
    if not lock.is_file() or lock.is_symlink():
        refuse("missing or linked requirements lock")
    if plan.get("lock_sha256") != sha_file(lock):
        refuse("plan lock_sha256 does not match the lock file given")
    if plan.get("unresolved") != []:
        refuse("plan has unresolved packages (no source builds)")
    if "not_in_lock" not in plan and "markers_excluded_or_not_in_lock" not in plan:
        refuse("plan lacks the not_in_lock field")
    if plan.get("not_in_lock", []) != [] or plan.get("markers_excluded_or_not_in_lock", []) != []:
        refuse("plan lists dependencies that are not in the lock (unpinned)")
    pins = lock_hashes(lock)
    seen = set()
    for p in plan["packages"]:
        if not isinstance(p, dict) or not all(isinstance(p.get(k), str) for k in ("name", "version", "sha256", "filename", "url")):
            refuse("malformed wheel entry")
        key = (p["name"], p["version"])
        if p["sha256"] not in pins.get(key, set()):
            refuse(f"{key}: plan hash is not in the lock")
        if key[0] in seen:
            refuse(f"{key}: duplicate package in plan")
        seen.add(key[0])
        if not SAFE_WHEEL.fullmatch(p["filename"]) or ".." in p["filename"]:
            refuse(f"{key}: unsafe wheel filename {p['filename']!r}")
        if not p["url"].startswith(URL_PREFIX) or not p["url"].endswith("/" + p["filename"]):
            refuse(f"{key}: url is not the PyPI wheel for this filename")
    if seen != expected_packages:
        refuse("plan does not match the expected package set")
    tgt = plan.get("target", {})
    if not isinstance(tgt, dict) or not isinstance(tgt.get("python"), str) or not re.fullmatch(r"[0-9]+\.[0-9]+", tgt["python"]):
        refuse("invalid target Python version")
    if tgt.get("glibc") is not None and (not isinstance(tgt["glibc"], str) or not re.fullmatch(r"[0-9]+\.[0-9]+", tgt["glibc"])):
        refuse("invalid target glibc version")
    want_py = tuple(int(x) for x in tgt.get("python", "0.0").split("."))
    if sys.version_info[:2] != want_py:
        refuse(f"plan targets Python {tgt.get('python')}, running {sys.version_info[0]}.{sys.version_info[1]}")
    if platform.system() == "Linux" and tgt.get("glibc"):
        lib, ver = platform.libc_ver()
        have = tuple(int(x) for x in ver.split(".")[:2]) if lib == "glibc" and ver else (0, 0)
        if have < tuple(int(x) for x in tgt["glibc"].split(".")):
            refuse(f"plan assumes glibc {tgt['glibc']}, running {lib} {ver}")


def safe_cache(cache: Path, *, create: bool) -> Path:
    cache = Path(os.path.abspath(cache))
    if cache.is_symlink() or cache.resolve() != cache:
        refuse("cache path is or contains a symlink")
    if create:
        cache.mkdir(parents=True, exist_ok=True)
    if not cache.is_dir():
        refuse("cache directory missing")
    return cache


def fetch_wheel(p: dict, cache: Path, fetch) -> Path:
    dest = cache / p["filename"]
    if dest.resolve() != dest:
        refuse(f"{p['filename']}: destination escapes or aliases the cache")
    if dest.is_symlink():
        refuse(f"{p['filename']}: cached path is a symlink")
    if dest.exists():
        if sha_file(dest) != p["sha256"]:
            refuse(f"{p['filename']}: cached file exists with a different hash; left untouched, not deleted")
        return dest
    part = cache / (p["filename"] + ".part")
    if part.is_symlink():
        refuse(f"{part.name}: temp path is a symlink")
    if part.exists():
        refuse(f"{part.name}: pre-existing temp file; ownership is unproven, left untouched")
    data = fetch(p["url"])
    try:
        with open(part, "xb") as f:
            f.write(data)
            owned = os.fstat(f.fileno())
    except FileExistsError:
        refuse(f"{part.name}: temp path appeared during download; left untouched")
    if not os.path.samestat(owned, part.lstat()):
        refuse(f"{part.name}: temp path changed ownership")
    if sha_file(part) != p["sha256"]:
        part.unlink()  # only our own temp file
        refuse(f"{p['filename']}: SHA-256 mismatch after download; temp deleted, nothing installed from it")
    # Publish create-only on both Windows and Linux. A destination created while
    # fetching must never be replaced, even if the initial exists() check passed.
    try:
        os.link(part, dest)
    except FileExistsError:
        refuse(f"{dest.name}: cache destination appeared during download; no overwrite; temp retained")
    except OSError as exc:
        if os.path.samestat(owned, part.lstat()):
            part.unlink()
        refuse(f"{dest.name}: create-only hardlink failed ({exc}); use a private cache with hardlink support")
    if not os.path.samestat(owned, dest.lstat()) or sha_file(dest) != p["sha256"]:
        refuse(f"{dest.name}: published wheel changed; files retained")
    part.unlink()  # only the exclusive-created, verified temp owned by this call
    return dest


def members(z: zipfile.ZipFile, name: str):
    out = []
    for info in z.infolist():
        n = info.filename
        pp = PurePosixPath(n)
        if n.startswith(("/", "\\")) or "\\" in n or ":" in n.split("/")[0] or ".." in pp.parts or not n:
            refuse(f"{name}: unsafe archive member {n!r}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            refuse(f"{name}: symlink member {n!r}")
        if info.is_dir():
            continue
        out.append((n, info))
    return out


def find_site(venv: Path) -> Path:
    venv = Path(os.path.abspath(venv))
    config = venv / "pyvenv.cfg"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if venv.resolve() != venv or not config.is_file() or config.is_symlink() or not python.is_file():
        refuse("missing or invalid virtual environment")
    lib = "Lib" if os.name == "nt" else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
    site = venv / lib / "site-packages"
    if not site.is_dir() or site.resolve() != site:
        refuse("missing or linked site-packages directory")
    return site


def wheel_files(wheels) -> dict:
    """Validate the complete wheel set identically for install and read-only verification."""
    owner, plan_files = {}, {}
    for p, path in wheels:
        if not path.is_file() or path.is_symlink() or sha_file(path) != p["sha256"]:
            refuse(f"{p['filename']}: cached wheel missing or hash mismatch")
        with zipfile.ZipFile(path) as z:
            entries = members(z, p["filename"])
            for n, info in entries:
                if n in owner:
                    refuse(f"{p['filename']}: file {n!r} overlaps wheel {owner[n]}")
                owner[n] = p["filename"]
                plan_files[n] = sha_bytes(z.read(info))
            metadata = p["name"].replace("-", "_") + "-" + p["version"] + ".dist-info/METADATA"
            if not any(n.lower() == metadata.lower() for n, _ in entries):
                refuse(f"{p['filename']}: missing distribution metadata")
    return plan_files


def install(plan: dict, lock: Path, venv: Path, cache: Path, fetch=default_fetch, *, expected_packages=EXPECTED_PACKAGES) -> dict:
    check_plan(plan, lock, expected_packages=expected_packages)
    venv = Path(os.path.abspath(venv))
    if venv.exists() or venv.is_symlink():
        refuse("venv already exists; installs are create-only into a fresh directory (use `verify` for an existing one)")
    cache = safe_cache(cache, create=True)
    wheels = [(p, fetch_wheel(p, cache, fetch)) for p in plan["packages"]]
    plan_files = wheel_files(wheels)  # validate everything before the venv is created
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    site = find_site(venv)
    if any(site.iterdir()):
        refuse("fresh venv site-packages is not empty")
    for p, path in wheels:
        with zipfile.ZipFile(path) as z:
            for n, info in members(z, p["filename"]):
                target = (site / n)
                if site not in target.resolve().parents:
                    refuse(f"{p['filename']}: member escapes site-packages: {n!r}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(target, "xb") as f:  # exclusive create: any overlap is an error, never an overwrite
                    f.write(z.read(info))
    report = verify_files(site, plan_files)
    manifest = {"venv": str(venv), "python": sys.version.split()[0], "plan_lock_sha256": plan["lock_sha256"],
                "wheels": [{"name": p["name"], "version": p["version"], "file": p["filename"], "sha256": p["sha256"]} for p, _ in wheels],
                "files_verified": report["files"], "dist_infos": report["dist_infos"], "sdists_used": 0, "scripts_executed": 0}
    with open(venv / "hexgenie-install-manifest.json", "x", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def verify_files(site: Path, expected: dict) -> dict:
    """Every expected file present with identical bytes; nothing else present (except __pycache__)."""
    if not expected:
        refuse("no wheel files to verify")
    for n, h in expected.items():
        f = site / n
        if not f.is_file() or f.resolve() != f or sha_file(f) != h:
            refuse(f"installed file differs from wheel bytes or is missing: {n}")
    extra = []
    for root, dirs, files in os.walk(site, onerror=lambda exc: refuse(f"cannot inspect site-packages: {exc}")):
        if any(Path(root, d).is_symlink() for d in dirs):
            refuse("unexpected symlink in site-packages")
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fn in files:
            rel = Path(root, fn).relative_to(site).as_posix()
            if rel not in expected:
                extra.append(rel)
    if extra:
        refuse(f"unexpected files not from any planned wheel: {extra[:5]}")
    return {"files": len(expected), "dist_infos": sorted({n.split("/")[0] for n in expected if n.split("/")[0].endswith(".dist-info")})}


def verify_existing(plan: dict, venv: Path, cache: Path, *, lock=TRUSTED_LOCK, expected_packages=EXPECTED_PACKAGES) -> dict:
    check_plan(plan, lock, expected_packages=expected_packages)
    cache = safe_cache(cache, create=False)
    site = find_site(venv)
    expected = wheel_files((p, cache / p["filename"]) for p in plan["packages"])
    return verify_files(site, expected)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "install" and len(sys.argv) == 6:
        out = install(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]))
        print(json.dumps({k: out[k] for k in ("venv", "python", "files_verified", "sdists_used", "scripts_executed")} | {"wheels": len(out["wheels"])}))
    elif cmd == "verify" and len(sys.argv) == 5:
        print(json.dumps(verify_existing(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), Path(sys.argv[3]), Path(sys.argv[4]))))
    else:
        raise SystemExit("usage: install PLAN LOCK NEW_VENV CACHE | verify PLAN VENV CACHE")
