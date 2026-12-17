"""python -IB scaffold/runner/test_skill_quarantine.py test|contract|security"""
import ast
import base64
import csv
import hashlib
import io
import json
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import warnings
from dataclasses import replace
from pathlib import Path, PurePosixPath
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W26-QUARANTINE/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SITE = PYTHON.parents[1] / "Lib/site-packages"
_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_ROOT  # noqa: E402
OWNER = HIVE_ROOT
RUNNER = BASE / "scaffold/runner"
DURABLE = BASE / "scaffold/durable"
W06 = RUNNER / "resource_window.py"
CLOSURE = DURABLE / "executor_dependencies.json"
LOCAL = {
    CLOSURE: "80e92fcd3aae6adfce1bfa2877ea6433971639c79da1c72276bb3d96959861ce",
    DURABLE / "executor_bridge.py": "d90fea8b729e951f89e3b4bf8c368b252141d3e8d641c09ec5676c82fdecf277",
    DURABLE / "receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    RUNNER / "stage_receipt.py": "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037",
    RUNNER / "file_primitives.py": "5d009c7cf1e0233c9442baa2c05d30fbf7bdd8912348b3aa33b70ff6eac48cec",
    RUNNER / "site_recipe.py": "b98e8647434606650962c1728f81b2bdc4db6787472b25ea96f7d54e398a162f",
    W06: "ee17d2f562e2c844524e1a5bd9a97556b26fdd690e63ce600283376e499798c5",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, expected=None):
    info = path.lstat()
    assert stat.S_ISREG(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert info.st_nlink == 1 and path.resolve(strict=True) == path and info.st_size < 20 << 20
    data = path.read_bytes()
    assert len(data) == info.st_size and (expected is None or sha(data) == expected)
    return data


def boundary():
    assert Path.cwd() == BASE.resolve(strict=True) == BASE and PACKET.resolve(strict=True) == PACKET
    assert not any(os.path.lexists(p / "STOP") for p in (BASE, LEDGER))


def preflight():
    boundary()
    w05 = json.loads(read(LEDGER / "packets/W05/a1/s9-dbos-preflight.json",
                          "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    w19 = json.loads(read(LEDGER / "packets/W19/a1/s9-tls-dependencies.json",
                          "5f3c9019b1d619f12c49e8956054f508a811c612c2ce5e90066d54ce4de9f4c9"))
    pins = json.loads(read(BASE / "pins.yaml", "5edd01af540d26e6cbff3d8439cc0d18ba57c015385936f8606a6b8d44e5f6ef"))
    assert Path(sys.executable) == Path(w05["python"]) == PYTHON and sys.version_info[:2] == (3, 11)
    assert w05["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    read(PYTHON, w05["interpreter_sha256"])
    assert w19["exit"] == 0 and w05["lock_sha256"] == pins["python_lock"]["sha256"]
    read(BASE / "requirements.lock", w05["lock_sha256"])
    for path, expected in LOCAL.items():
        read(path, expected)
    allowed = {}
    records = {k: v["record_hash"] for k, v in w05["records"].items()}
    for pkg, item in w19["evidence"].items():
        records[pkg + "-" + item["version"] + ".dist-info"] = item["record_sha256"]
    for folder, expected in records.items():
        raw = read(SITE / folder / "RECORD", expected)
        pkg = folder.split("-")[0]
        if pkg not in {"pyyaml", "psutil", "cryptography", "cffi", "pycparser"}:
            continue
        native, total, count = {}, 0, 0
        for label, signature, size in csv.reader(io.StringIO(raw.decode())):
            rel = PurePosixPath(label.replace("\\", "/"))
            if pkg == "cffi" and str(rel) == "../../Scripts/cffi-gen-src.exe":
                continue
            assert not rel.is_absolute() and ":" not in label and ".." not in rel.parts
            assert rel.suffix not in (".pth", ".ps1", ".bat", ".exe")
            if not signature:
                assert rel.suffix == ".pyc" or str(rel) == folder + "/RECORD"
                continue
            path = SITE / rel
            data = read(path)
            assert len(data) == int(size) and path not in allowed
            assert signature == "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            allowed[path] = sha(data)
            count += 1
            total += len(data)
            if rel.suffix in (".dll", ".pyd"):
                native[str(rel)] = sha(data)
        if pkg in w19["evidence"]:
            item = w19["evidence"][pkg]
            assert (count, total, native) == (item["records"], item["bytes"], item["native"])
    return allowed


def launch(group):
    start = time.perf_counter()
    packages = preflight()
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="w26-") as tmp:
        home = Path(tmp)
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "OS", "PROCESSOR_ARCHITECTURE")}
        env.update(dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA",
                                  "HIVE_STATE_DIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"), tmp))
        env.update(HIVE_RESOURCE_FIXTURE="1", DO_NOT_TRACK="1", DBOS_DISABLE_TELEMETRY="true",
                   OTEL_SDK_DISABLED="true", PATH=str(PYTHON.parent) + ";" + env["SYSTEMROOT"] + r"\System32")
        boundary()
        result = subprocess.run([str(PYTHON), "-IB", "-S", __file__, group, "--child"], cwd=BASE, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
        if result.returncode or result.stderr:
            print("FAIL", group, re.findall(r'([\w_]+\.py)", line (\d+)', result.stderr.decode("ascii", "replace"))[-12:])
            raise SystemExit(1)
        assert len(result.stdout) < 2048
        report = json.loads(result.stdout)
        assert report["group"] == group and list(home.iterdir()) == [home / "policy.yaml"]
    assert not home.exists() and preflight() == packages
    print(json.dumps(report | dict(child_exit=result.returncode, cleaned=True, package_files=len(packages),
                                   wall_s=round(time.perf_counter() - start, 3)), sort_keys=True))


def isolate(home, packages):
    """Fail closed on unexpected Python I/O. This hook is not an OS sandbox."""
    pins = {OWNER / k: v for k, v in json.loads(read(CLOSURE, LOCAL[CLOSURE]))["files"].items()}
    pins.update(packages)
    pins.update(LOCAL)
    skill = BASE / "scaffold/skills/site-preview-transfer"
    proof = LEDGER / "packets/W11/a1"
    reads = {RUNNER / "skill_quarantine.py", skill / "SKILL.md", skill / "hive.capability.yaml"}
    reads.update(proof / name for name in ("after-test.log", "s9-recipe-baseline.json", "integration.json", "review.md"))
    dirs = {BASE, RUNNER.parent, RUNNER, DURABLE, skill, SITE, OWNER, OWNER / "src", *(p.parent for p in pins)}
    stdlib = (Path(sys.base_prefix) / "Lib", Path(sys.base_prefix) / "DLLs")
    denied, busy = [], set()

    def deny(event):
        denied.append(event)
        raise PermissionError(event)

    def audit(event, args):
        if event.startswith(("socket.", "subprocess.", "os.startfile", "os.system", "os.exec", "os.fork",
                             "os.spawn", "os.posix_spawn", "sqlite3.connect", "winreg.", "ctypes.dlopen")):
            deny(event)
        if event in ("os.link", "os.symlink", "os.chmod", "os.truncate", "os.utime"):
            deny(event)
        if event in ("os.remove", "os.mkdir", "os.rmdir", "os.rename"):
            for arg in args[:2 if event == "os.rename" else 1]:
                if not Path(arg).resolve().is_relative_to(home):
                    deny(event)
        if event not in ("open", "os.listdir", "os.scandir", "os.walk") or type(args[0]) is int:
            return
        path = Path(args[0] or ".").resolve()
        if path.is_relative_to(home):
            return
        if event == "open" and args[2] & (os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR | os.O_APPEND):
            deny(event)
        if path in pins:
            if path not in busy:
                busy.add(path)
                try:
                    read(path, pins[path])
                finally:
                    busy.remove(path)
            return
        if path in reads or event != "open" and path in dirs:
            return
        if not any(path.is_relative_to(lib) for lib in stdlib) or "site-packages" in path.parts:
            deny(event)

    sys.pycache_prefix = str(home / "cache")
    sys.addaudithook(audit)
    return denied


def assessor():
    # W06 imports a live pipeline at module scope. Load ONLY its pinned pure assessment
    # and three constants. No worker, sensors, preflight command or archive is evaluated.
    tree = ast.parse(read(W06, LOCAL[W06]))
    selected = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "assess"
                or isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("FRAMES", "FLOORS", "CEILINGS")]
    assert len(selected) == 4
    scope = dict(time=time, math=math)
    exec(compile(ast.Module(selected, []), str(W06), "exec"), scope)
    return scope["assess"]


class Fixture:
    def __init__(self):
        self.interrupt = None
        self.row = {}
        self.idle, self.foreground, self.memory = True, False, False

    def __call__(self, phase):
        now = time.monotonic()
        sample = dict(at=now, obs_at=now, cpu=10, gpu=5, temp_c=42, ram_free=5 << 30,
                      ram_total=16 << 30, disk_free=8 << 30, disk_total=20 << 30, vram_free=1 << 30,
                      vram_total=8 << 30, vram_used=7 << 30, renderSkippedFrames=0,
                      outputSkippedFrames=0, outputTotalFrames=0, renderTotalFrames=0, activeFps=60)
        return self.idle, self.foreground or phase == self.interrupt, self.memory, sample | self.row


def refused(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("unexpected success")


def scanners(q):
    """Trusted-driver test doubles only. No malware or instruction detection claim."""
    def injection(raw):
        return q.Verdict("injection", sha(raw), True)

    def malware(raw):
        return q.Verdict("malware", sha(raw), True)

    return injection, malware


def import_controls(q, host, signer, gateway):
    cases = ("no_consent", "wrong_digest", "no_injection", "no_malware", "same_check",
             "bad_kind", "other_bytes", "bad_result", "injection_failed", "malware_failed",
             "scanner_failed", "revoked_after_auth", "revoked_at_stage", "withdraw_before_write")
    for case in cases:
        check, scan = scanners(q)
        exposure = Fixture()
        approval = None

        def observe(phase):
            if approval is not None:
                if (case, phase) in (("revoked_after_auth", "authenticated"), ("revoked_at_stage", "stage")):
                    approval.revoke()
                if (case, phase) == ("withdraw_before_write", "write"):
                    sample.withdraw()
            return exposure(phase)

        def injection(raw):
            if case == "injection_failed":
                return replace(check(raw), passed=False)
            if case == "scanner_failed":
                raise ValueError("fixture")
            if case == "bad_kind":
                return scan(raw)
            return check(raw)

        def malware(raw):
            if case == "malware_failed":
                return replace(scan(raw), passed=False)
            if case == "other_bytes":
                return scan(raw + b".")
            if case == "bad_result":
                return dict(passed=True)
            return scan(raw)

        a = q.Anchor(signer.public_key(), time.time_ns() + q.WALL_S * 10**9)
        sample = q.Trial(host, a, observe, assessor(),
                         injection=None if case == "no_injection" else injection,
                         malware=None if case == "no_malware" else injection if case == "same_check" else malware)
        sample.authorize(True)
        wire = sample.export(signer)
        staged = sample.staged
        calls = gateway.call_count
        if case == "wrong_digest":
            refused(lambda: sample.approve_import(sha(wire+b"."), True))
        elif case == "no_consent":
            refused(lambda: sample.approve_import(sha(wire), 1))
        else:
            approval = sample.approve_import(sha(wire), True)
        assert sample.receive(wire) == "denied"
        assert sample.verified == int(case not in ("no_consent", "wrong_digest"))
        assert sample.staged == staged and sample.imports == 0
        assert sample.quarantine is None and gateway.call_count == calls
        sample.withdraw()
    return list(cases)


def workflow(q, trial, key, fixture):
    refused(lambda: trial.export(key))
    assert trial.transfers == 0 and trial.receive(b"") == "denied"
    original = trial.authorize(True)
    wire = trial.export(key)
    body = q.inventory()
    assert trial.transfers == 1 and trial.quarantine is None
    consent = trial.approve_import(sha(wire), True)
    fixture.interrupt = "authenticated"
    assert trial.receive(wire) == "denied" and not original.active() and trial.verified == 1
    assert trial.quarantine is None and trial.transfers == 1
    assert not consent.active()
    fixture.interrupt = None
    assert trial.receive(wire) == "denied" and trial.verified == 1
    renewed = trial.authorize(True)
    permit = trial.approve_import(sha(wire), True)
    refused(lambda: trial.approve_import(sha(wire), True))
    assert permit is not consent and permit.active()
    assert renewed is not original and trial.receive(wire) == "quarantined"
    assert trial.quarantine == sha(body) and trial.imports == 1 and trial.transfers == 2
    before = trial.staged
    assert trial.receive(wire) == "unchanged" and trial.imports == 1 and trial.staged == before
    renewed.revoke()
    assert trial.receive(wire) == "denied" and trial.staged == before and trial.imports == 1
    assert not permit.active() and not renewed.active() and trial.quarantine is trial.exported is None and trial.closed
    trial.withdraw()
    refused(lambda: trial.authorize(True))
    return dict(sightings=json.loads(body)["sightings"], inventory_bytes=len(body), archive_bytes=len(wire),
                after_auth_pressure="held", reauthorized=True, replay="unchanged", withdrawn=True)


def contract(q, trial, key, fixture):
    for absent in (None, False, 1, "yes"):
        refused(lambda: trial.authorize(absent))
    trial.authorize(True)
    wire = trial.export(key)
    body, signature = (item[1] for item in q.files._unpack(wire))
    key.public_key().verify(signature, body)
    data = json.loads(body)
    assert set(data) == {"application", "source", "scope", "name", "version", "capability", "candidate",
                         "sightings", "proof_sha256", "evidence_sha256", "license", "permitted_operations",
                         "can_promote", "credit", "trusted_for_use"}
    assert data["capability"] == "HIVE-437" and data["name"] == "site-preview-transfer" and data["version"] == "1.0.0"
    assert data["license"] == "review-required" and data["permitted_operations"] == []
    assert data["credit"] is data["can_promote"] is data["trusted_for_use"] is False
    assert len(set(data["proof_sha256"])) == data["sightings"] == 2
    assert all(re.fullmatch("[0-9a-f]{64}", ref) for ref in data["proof_sha256"])
    for field, value in (("idle", False), ("idle", 1), ("foreground", True), ("memory", True)):
        setattr(fixture, field, value)
        assert trial.receive(wire) == "denied" and trial.grant is None
        setattr(fixture, field, field == "idle")
        trial.authorize(True)
    for sample in (dict(cpu=None), dict(at=0), dict(cpu=85), dict(gpu=30), dict(temp_c=80),
                   dict(disk_free=1), dict(activeFps=20), dict(ram_free=0), dict(vram_free=0)):
        fixture.row = sample
        assert trial.receive(wire) == "denied" and trial.grant is None
        fixture.row = {}
        trial.authorize(True)
    stop = trial.host._root / "STOP"
    stop.touch(exist_ok=False)
    assert trial.receive(wire) == "denied" and trial.grant is None
    stop.unlink()
    assert trial.receive(wire) == "denied"
    trial.authorize(True).revoke()
    assert trial.receive(wire) == "denied"
    trial.authorize(True)
    with patch.object(q.time, "time_ns", return_value=trial.grant.expires_ns):
        assert trial.receive(wire) == "denied"
    for override in ({}, dict(input_digest="0" * 64)):
        issued = trial.authorize(True)
        trial.grant = replace(issued, **override)
        assert trial.receive(wire) == "denied" and not issued.active()
    trial.authorize(True)
    with patch.object(q.time, "monotonic", return_value=trial.deadline):
        assert trial.receive(wire) == "denied" and trial.grant is None
    assert trial.transfers == 1 and trial.verified == 0
    trial.authorize(True)
    trial.approve_import(sha(wire), True)
    with patch.object(trial.host._gateway, "decide", return_value=None) as deny:
        assert trial.receive(wire) == "denied"
        assert deny.call_count == 1 and deny.call_args.args[0]["tool"] == "file_unpack"
    assert trial.imports == 0 and trial.quarantine is None
    trial.withdraw()
    return dict(nonconsent=4, context_denials=4, sensor_denials=9, stop_latched=True,
                invalid_grants=4, deadline_held=True, gateway_refused=True)


def security(q, trial, key, fixture, other):
    trial.authorize(True)
    wire = trial.export(key)
    trial.approve_import(sha(wire), True)
    body, signature = (m[1] for m in q.files._unpack(wire))
    info = json.loads(body)
    pack = q.files._pack

    def forged(data, sig=None, name="inventory.json"):
        return pack(((name, data), ("proof.sig", sig if sig is not None else key.sign(data))))

    def blocked(raw):
        assert trial.receive(raw) == "denied" and trial.imports == 0 and trial.transfers == 1
        assert trial.quarantine is None

    changed = body.replace(b"1.0.0", b"1.0.1")
    assert len(changed) == len(body) and changed != body
    for bad in (forged(changed, signature), forged(body, other.sign(body)),
                forged(body, bytes([signature[0] ^ 1]) + signature[1:])):
        blocked(bad)
    assert trial.verified == 0
    # Use authentic test signatures even on hostile data. No parser accepts a
    # second serialization, duplicate keys or content beyond the exact inventory.
    alterations = [
        dict(source="another-issuer"), dict(application="other-app"), dict(capability="HIVE-593"),
        dict(credit=True), dict(trusted_for_use=True), dict(license="approved"), dict(can_promote=True),
        dict(sightings=5), dict(scope="outside-scope"), dict(evidence_sha256="0" * 64),
        dict(proof_sha256=info["proof_sha256"] * 2), dict(proof_sha256=info["proof_sha256"][::-1]),
        dict(role="owner"), dict(grant=True), dict(permitted_operations=["install"]),
        dict(extra={"private_key": "synthetic-marker"}), dict(script="synthetic-marker"),
        dict(instructions="synthetic-marker"), dict(publish=True), dict(public_key="unapproved"),
    ]
    signed = [q.canonical(info | item) for item in alterations]
    signed += [changed, b"{", b'{"credit":true,' + body[1:], wire]
    for altered in signed:
        blocked(forged(altered))
    assert trial.verified == len(signed)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        archives = [pack((("inventory.json", body), (name, body))) for name in ("inventory.json", "Inventory.json")]
    archives += [forged(body, signature, name) for name in ("../out", "C:/out", "aux", "out:stream", "nested.zip")]
    archives += [wire[:-1], wire + b"x", b"invalid", b"x" * (q.MAX_ZIP + 1),
                 forged(b"x" * (q.files.FILE + 1), signature), forged(b"x" * (q.MAX_BODY + 1), signature),
                 pack((("archive.zip", wire),)), bytearray(wire)]
    for raw in archives:
        blocked(raw)
    assert trial.verified == len(signed)
    original = trial.anchor
    for override in (dict(application="other-app"), dict(source="unknown"), dict(revoked=True),
                     dict(expires_ns=0)):
        trial.anchor = replace(original, **override)
        blocked(wire)
        assert trial.grant is None
        trial.anchor = original
        trial.authorize(True)
        trial.approve_import(sha(wire), True)
    assert trial.ops < q.MAX_OPS
    # Exhaust the same driver budget. A valid artifact can no longer enter.
    while trial.ops < q.MAX_OPS:
        blocked(b"")
    blocked(wire)
    assert trial.grant is None and trial.closed and trial.ops == q.MAX_OPS
    trial.withdraw()
    return dict(bad_signatures=3, signed_negatives=len(signed), archive_controls=len(archives),
                issuer_controls=4, operation_limit=True)


def child(group):
    assert sys.flags.no_site and os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    home = Path(os.environ["HIVE_STATE_DIR"])
    assert home.parent == PACKET and home.resolve(strict=True) == home and not any(home.iterdir())
    assert re.fullmatch("w26-[a-z0-9_]{8}", home.name)
    packages = preflight()
    denied = isolate(home, packages)
    sys.path.extend((str(BASE), str(SITE)))
    from scaffold.runner import skill_quarantine as q
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    boundary()
    with (home / "policy.yaml").open("xb") as policy:
        policy.write(b"policy_version: 1\n")
    host = q.files.FileHost(home)
    started = time.perf_counter()
    fixture = Fixture()
    signer = Ed25519PrivateKey.generate()
    anchor = q.Anchor(signer.public_key(), time.time_ns() + q.WALL_S * 10**9)
    injection, malware = scanners(q)
    trial = q.Trial(host, anchor, fixture, assessor(), injection=injection, malware=malware)
    with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as gateway:
        if group == "security":
            details = security(q, trial, signer, fixture, Ed25519PrivateKey.generate())
        elif group == "contract":
            details = contract(q, trial, signer, fixture)
        else:
            details = workflow(q, trial, signer, fixture)
        assert [call.args[0]["tool"] for call in gateway.call_args_list] == (
            ["file_pack", "file_unpack"] if group == "test" else ["file_pack"])
        if group == "security":
            prior = gateway.call_count
            checks = import_controls(q, host, signer, gateway)
            assert [call.args[0]["tool"] for call in gateway.call_args_list[prior:]] == ["file_pack"] * len(checks)
            details.update(import_denials=checks, scanner_evidence="simulated only")
    del signer
    assert trial.closed and not denied and trial.staged <= q.MAX_BODY + 64 + q.MAX_ZIP
    assert trial.input_bytes <= q.MAX_INPUT and time.monotonic() < trial.deadline
    assert q.w11.skill()["X02"]["can_promote"] is False
    boundary()
    print(json.dumps(dict(group=group, scope="synthetic-only", details=details, imports=trial.imports,
                          operations=trial.ops, staged_bytes=trial.staged, input_bytes=trial.input_bytes,
                          gateway_calls=gateway.call_count, valid_test_signatures=trial.verified,
                          verify_ms=round(trial.verify_ns / 1e6, 3), trial_s=round(time.perf_counter() - started, 3),
                          model_calls=0, paid_usd=0, activation="NOT_RUN", violations=len(denied))))


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    assert Path(__file__).resolve() == RUNNER / "test_skill_quarantine.py"
    mode = sys.argv[1]
    assert mode in ("test", "contract", "security")
    if len(sys.argv) == 2:
        launch(mode)
    else:
        assert sys.argv[2:] == ["--child"]
        child(mode)
