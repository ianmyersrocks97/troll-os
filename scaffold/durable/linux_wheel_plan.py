"""Plan a hash-pinned Linux (CPython 3.12, x86_64, glibc <= target) install of `dbos` from requirements.lock.

  <pinned windows python> linux_wheel_plan.py <NEW plan.json> --glibc 2.39

Runs on the pinned Windows runtime (has packaging + dbos metadata). Per package of the dbos closure
(markers evaluated for Linux/cp312, extras ignored; roots: dbos and psycopg-binary):
  1. exact version + sha256 set come from requirements.lock (no resolver, no new versions);
  2. PyPI's JSON API lists that version's files; only files whose sha256 is IN the lock are kept;
  3. a wheel is acceptable only if one of its tags is in packaging.tags' supported list for
     cp312 / linux x86_64 with manylinux up to the target glibc (default = what the distro reports):
     arbitrary newer manylinux tags are NOT accepted; best-ranked tag wins; sdists never.
Any closure member that is not in the lock is recorded in `not_in_lock` and the installer refuses the plan.
"""
import argparse
import hashlib
import json
import re
import urllib.request
from importlib import metadata
from pathlib import Path

from packaging import tags as ptags
from packaging.markers import Marker  # noqa: F401
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name, parse_wheel_filename

ROOT = Path(__file__).resolve().parents[2]
PY = (3, 12)
ENV = {"sys_platform": "linux", "platform_system": "Linux", "os_name": "posix", "platform_machine": "x86_64",
       "python_version": "3.12", "python_full_version": "3.12.3", "implementation_name": "cpython",
       "platform_python_implementation": "CPython", "extra": ""}
ROOTS = ("dbos", "psycopg-binary")  # psycopg-binary: dbos imports psycopg, which needs a libpq wrapper (no apt/root here)


def lock_pins():
    pins, cur = {}, None
    for line in (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)", line)
        if m:
            cur = canonicalize_name(m.group(1))
            pins[cur] = {"version": m.group(2), "hashes": set()}
        elif cur and "--hash=sha256:" in line:
            pins[cur]["hashes"].add(line.split("sha256:")[1].split()[0].strip("\\ "))
    return pins


def closure():
    seen, todo = {}, [canonicalize_name(r) for r in ROOTS]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        try:
            reqs = metadata.requires(n) or []
        except metadata.PackageNotFoundError:
            seen[n] = None
            continue
        seen[n] = True
        for r in reqs:
            q = Requirement(r)
            if q.marker is None or q.marker.evaluate(ENV):
                todo.append(canonicalize_name(q.name))
    return sorted(seen)


def platforms(glibc_minor: int):
    plats = [f"manylinux_2_{m}_x86_64" for m in range(glibc_minor, 4, -1)]
    legacy = {17: "manylinux2014_x86_64", 12: "manylinux2010_x86_64", 5: "manylinux1_x86_64"}
    out = []
    for m in range(glibc_minor, 4, -1):
        out.append(f"manylinux_2_{m}_x86_64")
        if m in legacy:
            out.append(legacy[m])
    return out + ["linux_x86_64"]


def supported(glibc_minor: int):
    plats = platforms(glibc_minor)
    order = list(ptags.cpython_tags(PY, abis=["cp312"], platforms=plats)) + list(ptags.compatible_tags(PY, "cp312", plats))
    return {t: i for i, t in reversed(list(enumerate(order)))}


def rank(filename, sup):
    if not filename.endswith(".whl"):
        return None
    _, _, _, wtags = parse_wheel_filename(filename)
    r = [sup[t] for t in wtags if t in sup]
    return min(r) if r else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--glibc", required=True, help="target glibc as reported by the distro, e.g. 2.39")
    a = ap.parse_args()
    major, minor = (int(x) for x in a.glibc.split("."))
    assert major == 2
    sup = supported(minor)
    pins, plan, unresolved, not_in_lock = lock_pins(), [], [], []
    for name in closure():
        if name not in pins:
            not_in_lock.append(name)
            continue
        pin = pins[name]
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{pin['version']}/json", timeout=60) as r:
            files = json.load(r)["urls"]
        cands = []
        for f in files:
            rk = rank(f["filename"], sup)
            if rk is not None and f["digests"]["sha256"] in pin["hashes"]:
                cands.append((rk, f["filename"], f))
        if not cands:
            unresolved.append({"name": name, "version": pin["version"], "reason": "no locked wheel with a supported tag"})
            continue
        f = sorted(cands, key=lambda c: (c[0], c[1]))[0][2]
        plan.append({"name": name, "version": pin["version"], "filename": f["filename"], "url": f["url"], "sha256": f["digests"]["sha256"]})
    out = {"target": {"python": "3.12", "abi": "cp312", "platform": "linux x86_64", "glibc": a.glibc, "tag_source": "packaging.tags " + metadata.version("packaging")},
           "roots": list(ROOTS), "lock_sha256": hashlib.sha256((ROOT / "requirements.lock").read_bytes()).hexdigest(),
           "packages": plan, "unresolved": unresolved, "not_in_lock": not_in_lock}
    with open(a.out, "x", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(len(plan), "wheels planned;", len(unresolved), "unresolved; not_in_lock:", not_in_lock)


if __name__ == "__main__":
    main()
