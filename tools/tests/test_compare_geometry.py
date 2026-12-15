"""Closed Windows-only W12 trial. Run with python -IB and one named suite."""
import sys
import time

now = time.perf_counter_ns
ENTERED = now()
import base64
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import secrets
import stat
import statistics
import struct
import subprocess
import tempfile
from importlib.machinery import PathFinder
from pathlib import Path
from threading import Timer

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W12-GEO/a1"
SCRIPT = BASE / "tools/tests/test_compare_geometry.py"
SOURCE = BASE / "tools/compare_geometry.py"
SYSTEM = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311")
PY = SYSTEM / "python.exe"
ENV = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix")
VENV = ENV / "Scripts/python.exe"
SITE = ENV / "Lib/site-packages"
DIST = "numpy-2.4.6.dist-info"
W05 = LEDGER / "packets/W05/a1/s9-dbos-preflight.json"
W12 = LEDGER / "packets/W12/a1/s9-numpy-pins.json"
LOCK = BASE / "requirements.lock"
CATALOG = BASE / "catalog/HIVE_catalog_620_flagged_v2.csv"
PINS = {
    PY: "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec",
    SYSTEM / "python311.dll": "0817a2a657a24c0d5fbb60df56960f42fc66b3039d522ec952dab83e2d869364",
    SYSTEM / "LICENSE.txt": "e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419",
    ENV / "pyvenv.cfg": "d6220be5f9c9bd529a706cdf314a49ca8134e05f7fabfff8600603e5bfffa315",
    VENV: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
    W05: "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7",
    W12: "3cadc244995a95c190717a9dbeb5ed8102da2d95fd981a0b2a720bb4ba72086a",
    LOCK: "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1",
    BASE / "pins.yaml": "99662a1760e057ca8d574213dcc67e9155423685c5e0babfa01454dc6d9a65b6",
    CATALOG: "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae",
    SOURCE: "bf3c785e2b1f3ff8b95a3fad663dd29aa918c9c1aec5f310915becdf1ab901fe",
}
BATCH = "a8b3bc09c6f038b4f086a42459f4cf76bffd92edd98d71f364288ed41e69d519"
OUTPUTS = (
    "4987f59f83d58e2d73f6ddbef52971f8899c889ba91f956ca267fa6635ce8408",
    "b41755cb1218df23dfbbf1dc735e492de3ec0e52b3d55d0eab15a348ef1fd377",
    "41ba85506473d9d6f729bbab793706904cba79fb1f19902addd084b034ecb3fc",
)
# Independent analytic boxes and volumes. Area under the chord by trapezoid sum.
TARGETS = (((-4, 3, -3), (1, 10, 1), 6*5*7*4),
           ((-11, -5, -6), (4, -1, 11), 6*((13+10)*2 + 2*4//2)*17),
           ((-30, -600, -2), (30, 300, 3), 6*5*((4*30**3 - 30)//3)))
ARMS = ("scalar", "numpy")
ORDER = (ARMS, ARMS[::-1], ARMS[::-1], ARMS)
REPEATS = 6
CAP = 16384
SECOND = 10**9


def check(ok):
    if not ok:
        raise ValueError("trial refused")


def running():
    for root in BASE, LEDGER, PACKET, Path.cwd():
        try:
            (root / "STOP").lstat()
        except FileNotFoundError:
            continue
        raise PermissionError("STOP")


def regular(path, ceiling):
    meta = path.lstat()
    check(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_size <= ceiling
          and not meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
          and path.resolve(strict=True) == path)
    with path.open("rb") as f:
        data = f.read(meta.st_size + 1)
    check(len(data) == meta.st_size)
    return data


def authenticated(data, digest, source=False):
    if source:
        lf = data.replace(b"\r\n", b"\n")
        check(b"\r" not in lf and data in (lf, lf.replace(b"\n", b"\r\n")))
        data = lf
    check(hashlib.sha256(data).hexdigest() == digest)
    return data


def preflight(exe):
    running()
    check(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.platform == "win32"
          and sys.version_info[:3] == (3, 11, 9) and sys.implementation.name == "cpython"
          and Path(sys.executable) == exe and Path(sys.base_prefix) == SYSTEM
          and Path(sys._base_executable) == PY and sys.byteorder == "little" and sys.dllhandle
          and Path(__file__).resolve(strict=True) == SCRIPT and PACKET.resolve(strict=True) == PACKET)
    inputs = {p: authenticated(regular(p, 8_000_000), digest, p in (SOURCE, LOCK, CATALOG, BASE / "pins.yaml"))
              for p, digest in PINS.items()}
    pf = json.loads(inputs[W05])
    check(Path(pf["python"]) == VENV and pf["interpreter_sha256"] == PINS[VENV]
          and pf["lock_sha256"] == PINS[LOCK] and inputs[LOCK].count(b"\nnumpy==2.4.6 ") == 1)
    check(b"HIVE-261,Inspect and convert 3D models,L3,G,geometry," in inputs[CATALOG])
    proof = json.loads(inputs[W12])["verified"]["numpy"]
    row = json.loads(inputs[BASE / "pins.yaml"])["tools"]["numpy"]
    check(row["version"] == proof["version"] == "2.4.6" and row["sha256_manifest_digest"] == PINS[LOCK]
          and row["status"] == proof["admission"] == "HASH_VERIFIED_INSTALLED"
          and not proof["dependency_labels"] and proof["osv_matches_at_capture"] == 0)
    return inputs[SOURCE], proof


def payload(proof):
    record = authenticated(regular(SITE / DIST / "RECORD", 200000), proof["record_sha256"])
    files, native, total = set(), {}, 0
    for label, digest, size in csv.reader(io.StringIO(record.decode("utf8"))):
        # The preflight excludes two console launchers. Neither is on the search path.
        if label in ("../../Scripts/f2py.exe", "../../Scripts/numpy-config.exe", DIST + "/RECORD"):
            continue
        rel = Path(label)
        check(rel.parts[0] in ("numpy", "numpy.libs", DIST) and ".." not in rel.parts
              and ":" not in label and rel.as_posix() == label and digest.startswith("sha256="))
        path = SITE / rel
        data = regular(path, 32_000_000)
        check(len(data) == int(size))
        hashed = hashlib.sha256(data).digest()
        check("sha256=" + base64.urlsafe_b64encode(hashed).decode().rstrip("=") == digest)
        if path.suffix in (".dll", ".pyd"):
            native[label] = hashed.hex()
        if label in proof["notices"]:
            check(hashed.hex() == proof["notices"][label])
        files.add(path)
        total += len(data)
    check(len(files) == proof["hashes_checked"] and total == proof["bytes_checked"]
          and native == proof["native"] and all(SITE / n in files for n in proof["notices"]))
    check(set((SITE / "numpy.libs").iterdir()) == {p for p in files if p.suffix == ".dll"})
    for folder in {p.parent for p in files if p.suffix == ".pyd"}:
        check(all(p in files for p in folder.iterdir() if p.suffix.lower() in (".pyd", ".dll")))
    return files


class NumpyOnly:
    """No site directory on sys.path. Intercept every numpy lookup before loading."""
    def __init__(self, files):
        self.files = files

    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] != "numpy":
            return None
        spec = PathFinder.find_spec(fullname, [str(SITE)] if fullname == "numpy" else path)
        if spec is None:
            raise ModuleNotFoundError(fullname, name=fullname)
        check(spec.origin and Path(spec.origin) in self.files and Path(spec.origin).resolve() in self.files)
        return spec


def clean_import():
    check(sys.meta_path == [importlib.machinery.BuiltinImporter, importlib.machinery.FrozenImporter, PathFinder])
    check(sys.flags.no_site and "site" not in sys.modules
          and not any(name.partition(".")[0] == "numpy" for name in sys.modules)
          and all(Path(p) in (SYSTEM, SYSTEM / "DLLs", SYSTEM / "Lib", SYSTEM / "python311.zip")
                  for p in sys.path))
    sys.path[:] = [str(SYSTEM / "DLLs"), str(SYSTEM / "Lib")]


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile",
                         "os.remove", "os.mkdir", "os.rmdir", "os.rename", "os.link", "os.symlink",
                         "os.chmod", "os.chdir", "os.truncate", "shutil.", "winreg.")):
        raise PermissionError
    if event == "open":
        if type(args[0]) is not str or args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise PermissionError
        path = Path(args[0])
        if (".." in path.parts or path.is_relative_to(SYSTEM / "Lib/site-packages")
                or not (path in PINS or path.is_relative_to(SYSTEM / "Lib")
                        or path.is_relative_to(SYSTEM / "DLLs") or path.is_relative_to(Path.cwd())
                        or path.is_relative_to(SITE / "numpy") or path.is_relative_to(SITE / "numpy.libs")
                        or path.is_relative_to(SITE / DIST))):
            raise PermissionError
    if event == "os.add_dll_directory" and Path(args[0]) != SITE / "numpy.libs":
        raise PermissionError


def environment(tmp, nonce):
    env = dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                         "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"), tmp)
    env.update(dict.fromkeys(("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"), "1"))
    env.update(SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", PATH=r"C:\Windows\System32",
               TRIAL_ID=nonce.hex())
    return env


def plan(meshes):
    check(type(meshes) is tuple and len(meshes) == len(TARGETS))
    for mesh in meshes:
        geo.validate(mesh)
    check(geo.sha(geo.canonical(meshes)) == BATCH)


def child(arm):
    here = Path.cwd()
    check(arm in ARMS and here.parent == PACKET and here.resolve() == here
          and re.fullmatch("geo-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
          and sys.pycache_prefix == str(here))
    nonce = sys.stdin.buffer.read(33)
    check(len(nonce) == 32 and environment(str(here), nonce) == dict(os.environ))
    sys.addaudithook(audit)
    # Synthetic audit events only. Never issue a real network or process request.
    for event in (("socket.connect",), ("subprocess.Popen",), ("os.system",),
                  ("open", "denied", "r", os.O_RDONLY), ("open", str(SOURCE), "w", os.O_WRONLY),
                  ("os.add_dll_directory", str(BASE))):
        refused(lambda: sys.audit(*event))
    clean_import()
    files = payload(proof)
    running()
    ready = now()
    if arm == "numpy":
        sys.meta_path.insert(0, NumpyOnly(files))
        import numpy as np
        check(np.__version__ == "2.4.6" and Path(np.__file__) == SITE / "numpy/__init__.py"
              and Path(np._core._multiarray_umath.__file__) in files)
        geo._numpy = np
    imported = now()
    first = None
    times = []
    for _ in range(REPEATS):
        running()
        start = now()
        outputs = tuple(geo.convert(mesh, arm) for mesh in geo.SOLIDS)
        elapsed = now() - start
        check(0 < elapsed < SECOND)
        times.append(elapsed)
        for mesh, output, target in zip(geo.SOLIDS, outputs, TARGETS, strict=True):
            geo.verify(mesh, output, target)
        if first is None:
            first = outputs
        check(first == outputs)
    check(preflight(VENV)[1] == proof and payload(proof) == files and not any(here.iterdir()))
    info = dict(arm=arm, nonce=nonce.hex(), batch=BATCH, entered=ENTERED,
                setup_ns=ready-ENTERED, import_ns=imported-ready, compute_ns=times)
    data = geo.canonical(info) + b"\n" + b"".join(raw for raw, _ in first)
    running()
    check(len(data) <= CAP)
    sys.stdout.buffer.write(data)


def decode(data, arm, nonce, start, end):
    header, sep, raw = data.partition(b"\n")
    check(sep and len(header) <= 1024 and len(data) <= CAP)
    info = json.loads(header)
    check(header == geo.canonical(info) and type(info) is dict
          and info.keys() == {"arm", "nonce", "batch", "entered", "setup_ns", "import_ns", "compute_ns"}
          and info.pop("nonce") == nonce.hex() and info.pop("batch") == BATCH and info["arm"] == arm
          and type(info["entered"]) is int and type(info["compute_ns"]) is list
          and len(info["compute_ns"]) == REPEATS)
    info["launch_ns"] = info.pop("entered") - start
    info["wall_ns"] = end - start
    times = [info["launch_ns"], info["setup_ns"], info["import_ns"], *info["compute_ns"]]
    check(all(type(t) is int and t > 0 for t in times) and max(info["compute_ns"]) < SECOND
          and sum(times) < end - start <= 15 * SECOND)
    hashes = []
    for mesh, expected in zip(geo.SOLIDS, TARGETS, strict=True):
        size = 84 + 50 * len(mesh[1])
        hashes.append(geo.verify(mesh, (raw[:size], expected), expected))
        raw = raw[size:]
    check(not raw and tuple(hashes) == OUTPUTS)
    return info, tuple(hashes)


def launch(arm, deadline):
    check(type(arm) is str and arm in ARMS and type(deadline) is int and 0 < deadline - now() <= 60 * SECOND)
    preflight(PY)
    nonce = secrets.token_bytes(32)
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="geo-") as tmp:
        check(Path(tmp).resolve() == Path(tmp))
        cmd = [str(VENV), "-IB", "-S", "-X", "pycache_prefix=" + tmp, str(SCRIPT), arm, "--child"]
        running()
        start = now()
        check(start < deadline)
        with subprocess.Popen(cmd, env=environment(tmp, nonce), cwd=tmp, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            timer = Timer(min(15, (deadline-start)/SECOND), proc.kill)
            timer.start()
            try:
                proc.stdin.write(nonce)
                proc.stdin.close()
                data = proc.stdout.read(CAP + 1)
                check(len(data) <= CAP)
                if proc.wait(timeout=2):
                    if re.fullmatch(rb"refused [A-Za-z]+ \[[\d, ]+\]\r?\n", data):
                        print(data.decode("ascii").strip())
                    raise ValueError("child failed")
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        end = now()
        check(end < deadline and not any(Path(tmp).iterdir()))
    check(not Path(tmp).exists())
    running()
    return decode(data, arm, nonce, start, end)


def trial(meshes):
    plan(meshes)
    deadline = now() + 60 * SECOND
    payload(preflight(PY)[1])
    runs, prior = [], None
    for pair in ORDER:
        for arm in pair:
            info, hashes = launch(arm, deadline)
            if prior is None:
                prior = hashes
            check(prior == hashes)
            runs.append(info)
    payload(preflight(PY)[1])
    check(now() < deadline)
    # Exact agreement is mandatory. Rank on median full child wall, scalar wins ties.
    wall = {arm: statistics.median(row["wall_ns"] for row in runs if row["arm"] == arm) for arm in ARMS}
    return dict(experiment="PASS", activation="NOT_RUN", batch=BATCH, input_bytes=len(geo.canonical(meshes)),
                output_bytes=sum(84 + 50*len(faces) for _, faces in meshes), output_sha256=prior,
                runs=runs, median_wall_ns=wall, first=min(ARMS, key=wall.get), fallback="scalar")


def refused(call):
    try:
        call()
    except (ValueError, PermissionError):
        return
    raise AssertionError("missing denial")


def contract():
    from unittest.mock import patch
    box, other, large = geo.SOLIDS
    points, faces = box
    bad = [None, "mesh.stl", b"", list(box), (points, list(faces)), (points, faces[:-1]),
           (points * 17, faces), (points, faces * 22), ((points[1], *points[1:]), faces),
           (points, ((1, 1, 0), *faces[1:])), (points, (faces[1], *faces[1:])),
           (points, (faces[0][::-1], *faces[1:])), (points, faces[::-1]),
           (points[::-1], faces), (points, ((1, 2, 3, 4), *faces[1:])),
           (((1, 4, -3), *points[1:]), faces)]  # three distinct collinear corners
    for x in True, 0.0, float("nan"), float("inf"), 10**100, -1025, 1025, "0", None:
        bad.extend(((((x, 3, -3), *points[1:]), faces), (points, ((x, 2, 1), *faces[1:]))))
    bad.extend((points, ((i, 2, 1), *faces[1:])) for i in (-1, len(points)))
    with patch.object(subprocess, "Popen") as spawn:
        for mesh in bad:
            refused(lambda: trial((mesh, other, large)))
            for arm in ARMS:
                refused(lambda: geo.convert(mesh, arm))
        refused(lambda: trial((other, box, large)))
        refused(lambda: trial((box,)))
        spawn.assert_not_called()

    for mesh, target, digest in zip(geo.SOLIDS, TARGETS, OUTPUTS, strict=True):
        check(geo.verify(mesh, geo.convert(mesh, "scalar"), target) == digest)
    raw, claim = geo.convert(box, "scalar")
    check(claim == TARGETS[0] and len(raw) == 684)

    def replace(pos, part):
        return raw[:pos] + part + raw[pos+len(part):]

    # Replace ABC by ABD on the bottom, retaining two distinct outward triangles.
    # Their union now has both a gap and an overlap, with identical total area.
    seam = replace(108, struct.pack("<3f", *points[3]))
    measured, triangles, sealed = geo.inspect(box, seam)
    check(measured == claim and not sealed and len(set(triangles)) == len(faces)
          and {i for f in triangles for i in f} == set(range(len(points))))
    permuted = replace(84, raw[134:184] + raw[84:134])
    cyclic = replace(96, raw[108:132] + raw[96:108])
    for changed in permuted, cyclic:
        measured, triangles, sealed = geo.inspect(box, changed)
        check(sealed and measured == claim and triangles != faces)
    invalid = [seam, permuted, cyclic, replace(84, raw[134:184]), replace(108, raw[96:108]),
               replace(108, raw[120:132] + raw[108:120]), replace(84, struct.pack("<fff", 0, 0, 1)),
               replace(84, struct.pack("<f", -0.0)), replace(96, struct.pack("<f", float("nan"))),
               replace(96, struct.pack("<f", float("inf"))), replace(96, struct.pack("<f", -4.5)),
               replace(80, b"\xff"*4), replace(0, b"X"), replace(132, b"\1"), raw[:-50], raw[:-1],
               raw + b"\0", bytearray(raw), b"x"*(geo.MAX_STL+1)]
    for changed in invalid:
        refused(lambda: geo.verify(box, (changed, claim), TARGETS[0]))
    for fake in (claim[0], claim[1], -claim[2]), TARGETS[1], (claim[0], claim[1], float(claim[2])):
        refused(lambda: geo.verify(box, (raw, fake), TARGETS[0]))
    nonce = bytes(32)
    header = geo.canonical(dict(arm="scalar", nonce=nonce.hex(), batch=BATCH, entered=1, setup_ns=2,
                                import_ns=1, compute_ns=[5]*REPEATS))
    packet = header + b"\n" + b"".join(geo.convert(m, "scalar")[0] for m in geo.SOLIDS)
    check(decode(packet, "scalar", nonce, 0, 100)[1] == OUTPUTS)
    for altered in packet[:-1], packet + b"x", b" " + packet, packet.ljust(CAP+1, b"x"):
        refused(lambda: decode(altered, "scalar", nonce, 0, 100))
    refused(lambda: decode(packet, "scalar", b"unrelated", 0, 100))
    refused(lambda: decode(packet, "numpy", nonce, 0, 100))
    refused(lambda: decode(packet, "scalar", nonce, 0, 16*SECOND))
    return dict(contract="PASS", rejected_packets=7, rejected_meshes=len(bad), rejected_outputs=len(invalid),
                rejected_claims=3, children=0, seam=dict(same_bounds=True, distinct_faces=len(faces),
                volume6=claim[2], watertight=False), order_controls=2)


def fallback(prior, deadline):
    # A separate scalar replay after a verified trial. Never retry a denied call.
    check(type(prior) is tuple and prior == OUTPUTS)
    info, hashes = launch("scalar", deadline)
    check(hashes == prior)
    return info


def security():
    from unittest.mock import patch
    module = sys.modules[__name__]
    original = regular
    seen = []

    def corrupt(path, ceiling):
        data = original(path, ceiling)
        if path == victim:
            seen.append(path)
            return bytes([data[0] ^ 1]) + data[1:]
        return data

    with patch.object(subprocess, "Popen") as spawn:
        for key in PINS:
            with patch.dict(PINS, {key: "0"*64}):
                refused(lambda: trial(geo.SOLIDS))
        for victim in (SITE / DIST / "RECORD", SITE / "numpy/__init__.py",
                       *(SITE / key for key in proof["native"] if key.endswith((".dll", "_umath.cp311-win_amd64.pyd")))):
            with patch.object(module, "regular", side_effect=corrupt):
                refused(lambda: trial(geo.SOLIDS))
                check(seen[-1] == victim)
        with patch.object(Path, "resolve", return_value=BASE):
            refused(lambda: regular(SOURCE, 20000))
        with patch.dict(sys.modules, numpy=object()):
            refused(clean_import)
        with patch.object(sys, "path", [str(SITE)]):
            refused(clean_import)
        fake = importlib.util.spec_from_file_location("numpy", SOURCE)
        with patch.object(PathFinder, "find_spec", return_value=fake):
            refused(lambda: NumpyOnly({SITE / "numpy/__init__.py"}).find_spec("numpy"))
        crlf = source.replace(b"\n", b"\r\n")
        check(authenticated(crlf, PINS[SOURCE], True) == source)
        refused(lambda: authenticated(crlf, PINS[SOURCE]))
        refused(lambda: authenticated(source.replace(b"\n", b"\r\n", 1), PINS[SOURCE], True))
        refused(lambda: authenticated(source.replace(b"\n", b"\r", 1), PINS[SOURCE], True))
        for bad in "../numpy", "python.exe", {"path": "out"}, object():
            refused(lambda: launch(bad, now()+SECOND))
            refused(lambda: geo.convert(geo.SOLIDS[0], bad))
        refused(lambda: geo.convert(geo.SOLIDS[0], "numpy"))
        refused(lambda: launch("scalar", now()-1))
        refused(lambda: fallback(OUTPUTS[::-1], now()+SECOND))
        with tempfile.TemporaryDirectory(dir=PACKET, prefix="geo-") as tmp:
            (Path(tmp) / "STOP").touch(exist_ok=False)
            with patch.object(Path, "cwd", return_value=Path(tmp)):
                refused(lambda: trial(geo.SOLIDS))
        check(not Path(tmp).exists())
        spawn.assert_not_called()

    deadline = now() + 60*SECOND
    _, prior = launch("numpy", deadline)
    replay = fallback(prior, deadline)
    check(replay["arm"] == "scalar")
    return dict(security="PASS", fixed_pins=len(PINS), changed_record_or_package=len(seen),
                stop=1, shadow=3, preflight_spawns=0, audit_controls_per_child=6, verified_scalar_replay=True, output_sha256=prior,
                empty_scratch=True, activation="NOT_RUN")


if __name__ == "__main__":
    is_child = len(sys.argv) == 3 and sys.argv[2] == "--child"
    try:
        if not is_child:
            check(len(sys.argv) == 2 and sys.argv[1] in ("test", "contract", "security") and Path.cwd() == BASE)
        source, proof = preflight(VENV if is_child else PY)
        if not is_child and not sys.flags.no_site:
            # The prescribed -IB entry point restarts under -S before loading the adapter.
            with tempfile.TemporaryDirectory(dir=PACKET, prefix="geo-") as tmp:
                result = subprocess.run([str(PY), "-IB", "-S", "-X", "pycache_prefix=" + tmp,
                                         str(SCRIPT), sys.argv[1]], env=environment(tmp, b""),
                                        stdin=subprocess.DEVNULL, timeout=80)
                check(not any(Path(tmp).iterdir()))
            check(not Path(tmp).exists())
            raise SystemExit(result.returncode)
        check(sys.flags.no_site)
        geo = importlib.util.module_from_spec(importlib.util.spec_from_loader("compare_geometry", None))
        exec(compile(source, str(SOURCE), "exec"), geo.__dict__)
        plan(geo.SOLIDS)
        if is_child:
            child(sys.argv[1])
        else:
            if sys.argv[1] == "test":
                summary = trial(geo.SOLIDS)
            elif sys.argv[1] == "contract":
                summary = contract()
            else:
                summary = security()
            running()
            data = geo.canonical(summary)
            check(len(data) <= CAP)
            print(data.decode("ascii"))
    except Exception as error:
        import traceback
        print("refused", type(error).__name__, [f.lineno for f in traceback.extract_tb(error.__traceback__)][-8:])
        raise SystemExit(1)
