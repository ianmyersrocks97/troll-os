"""Fixed Windows trials. The launcher alone keeps continuity evidence between child processes."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/HI-03-SCOPE/a1"
PARENT = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")
START = time.monotonic()
GROUPS = {"test": ("seed", "restart", "fallback"), "contract": ("contract", "changed"),
          "security": ("security", "interrupt", "refuse")}
# One independently labelled query with six earlier cross-scope matches and one later.
LABELS = {"agent/a": "123", "persona/a": "123", "user/a": "12", "user/ab": "1"}
SCOPE = "user/a"


def preflight():
    assert not (LEDGER / "STOP").exists() and PACKET.resolve(strict=True) == PACKET
    for folder in (*reversed(PACKET.parents), PACKET):
        assert not folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    prior = BASE / "scaffold/runner/test_site_recipe.py"
    assert prior.resolve(strict=True) == prior and prior.lstat().st_nlink == 1
    assert hashlib.sha256(prior.read_bytes()).hexdigest() == "1a98df6b060f973ca5b7b78787357557cd53fd0fd0b04c2721025185b830e519"
    sys.path.insert(0, str(BASE))
    from scaffold.runner import test_site_recipe as w11
    w11.pinned(PARENT, "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec")
    w11.pinned(LEDGER / "packets/W04/a1/s9-gateway-preflight.json",
               "3b7384d36c2676b8546ad4d571607f1e0632f8455fa2a4f799a914e10b7f0f87")
    evidence = json.loads(w11.pinned(LEDGER / "packets/HI-03/a1/s9-synthetic-memory.json",
                                     "6649f0f53c48a2bdbbbdaaed9663dced75668515a8937fa71a366540f4d090eb"))
    pins = w11.preflight()
    assert len(pins) == 118 and len(evidence["evidence"]["pins"]) == 3
    for name, pin in evidence["evidence"]["pins"].items():
        assert pins[w11.OWNER / "src/hive" / name] == pin
    w11.verify(pins)
    return w11, pins


@contextmanager
def private_fixture():
    root = Path(tempfile.mkdtemp(prefix="swatch-", dir=PACKET))
    identity = root.lstat()
    try:
        yield str(root)
    finally:
        # Never follow or remove a replacement on failure or timeout.
        assert root.resolve(strict=True) == root and os.path.samestat(root.lstat(), identity)
        for path in root.rglob("*"):
            assert not path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        shutil.rmtree(root)


def launch(group):
    assert Path.cwd() == BASE and Path(sys.executable) == PARENT
    w11, pins = preflight()
    with private_fixture() as tmp:
        root = Path(tmp)
        original = root.lstat()
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "SystemDrive", "PROCESSOR_ARCHITECTURE",
                                         "NUMBER_OF_PROCESSORS", "OS")}
        env.update(dict.fromkeys(("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
        env.update(PATH=str(w11.PYTHON.parent) + ";" + os.path.join(env["SystemRoot"], "System32"),
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
                   HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
        checkpoint = {}
        for phase in GROUPS[group]:
            assert os.path.samestat(original, root.lstat()) and root.resolve(strict=True) == root
            assert not (LEDGER / "STOP").exists()
            result = subprocess.run([str(w11.PYTHON), "-IB", __file__, group, phase], cwd=root, env=env,
                                    input=json.dumps(checkpoint).encode(), capture_output=True, timeout=60)
            if phase == "interrupt":
                assert result.returncode == 73 and not result.stderr and not result.stdout
                print("PASS interrupt exit=73 uncommitted=1")
                continue
            if result.returncode or result.stderr:
                print("FAIL", phase, re.findall(r'(\w+\.py)", line (\d+)', result.stderr.decode("ascii", "replace"))[-6:])
                raise SystemExit(1)
            assert len(result.stdout) < 4096
            report = json.loads(result.stdout)
            checkpoint = report.pop("checkpoint")
            assert report["phase"] == phase and os.path.samestat(original, root.lstat())
            print("PASS", json.dumps(report, sort_keys=True), flush=True)
    assert not root.exists() and pins == preflight()[1]
    print(json.dumps(dict(group=group, pins=len(pins), cleanup=True, activation="NOT_RUN",
                          wall_s=round(time.monotonic() - START, 3))))


def isolate(root):
    opens = []
    connections = []

    def guard(event, args):
        if event.startswith(("ctypes.", "sqlite3.enable_load_extension", "sqlite3.load_extension",
                             "os.symlink", "os.chdir", "os.startfile", "os.add_dll_directory")):
            raise PermissionError
        if event == "sqlite3.connect":
            if connections or str(args[0]) != str(root / "state/hive.sqlite3"):
                raise PermissionError
            connections.append(1)
        if event == "open" and type(args[0]) is not int:
            path = Path(args[0])
            if path.is_relative_to(BASE / "scaffold/skills") or path == BASE / "scaffold/runner/site_recipe.py":
                raise PermissionError
            if path.parent == root / "state/artifacts" and path.suffix == ".json":
                opens.append(path.name)

    sys.addaudithook(guard)
    return opens, connections


def grant(r, t, scope, op):
    return r.w04.Grant("HX-HI03", op, t.destination, r.digest(t.plan(scope, op)), time.time_ns() + 30_000_000_000)


def call(r, t, scope, op):
    return t.bind(grant(r, t, scope, op), scope, op)(t.plan(scope, op))


def seed(r, t):
    for scope in LABELS:
        assert call(r, t, scope, "create") == "applied"
    assert len(t.events) == 10 and t.db.total_changes == 20


def counts(t):
    t.check_keys(t.events)
    keys = [row[0] for row in t.db.execute("SELECT key FROM kv LIMIT 22")]
    return dict(index=sum(k.startswith("memory:") for k in keys), audit=sum(k.startswith("audit:") for k in keys),
                artifacts=len(list(t.store.artifacts.iterdir())))


def lookup(r, t, scope, opens, labels):
    before = len(opens)
    start = time.perf_counter_ns()
    rows = call(r, t, scope, "lookup")
    ms = round((time.perf_counter_ns() - start) / 1e6, 3)
    assert type(rows) is list and "".join(row["slot"] for row in rows) == labels
    expected = []
    for row in r.records(scope):
        if "-" + row["key"] not in t.events:
            expected.append(Path(r.expected(row, t.events[row["key"]])[1]["ref"]).name)
    assert opens[before:] == expected
    for item in rows:
        key = scope + "/" + item["slot"]
        assert item["sha256"] == r.digest(["synthetic-swatches-v1", key, item["swatch"]])
    return dict(correct=len(labels), cross_scope=0, latency_ms=ms)


def trial(r, t, phase, opens):
    if phase == "seed":
        seed(r, t)
        return dict(created=10)
    if phase == "restart":
        for scope in LABELS:
            assert call(r, t, scope, "create") == "replay"
        assert t.db.total_changes == 0
        # One all-synthetic negative control only. No result rows leave this process.
        checks = [(grant(r, t, k, "lookup"), t.plan(k, "lookup")) for k in LABELS]
        for g, plan in checks:
            t.permit(g, plan)
        start = time.perf_counter_ns()
        hits = t.memory.search("blue swatch", limit=5)
        ms = round((time.perf_counter_ns() - start) / 1e6, 3)
        for g, plan in checks:
            t.permit(g, plan)
        assert [row["key"] for row in hits] == ["agent/a/1", "agent/a/2", "agent/a/3", "persona/a/1", "persona/a/2"]
        del hits
        scoped = lookup(r, t, SCOPE, opens, "12")
        export = call(r, t, SCOPE, "export")
        assert [item["swatch"] for item in export] == ["blue sea swatch", "blue gem swatch", "rose jet swatch"]
        assert all(set(item) == {"swatch", "slot", "source", "sha256"} for item in export)
        stale = grant(r, t, SCOPE, "lookup")
        old = t.bind(stale, SCOPE, "lookup")
        plan = t.plan(SCOPE, "lookup")
        assert call(r, t, SCOPE, "withdraw") == "applied"
        before = len(opens)
        assert old(plan) == "denied" and call(r, t, SCOPE, "create") == "denied" and len(opens) == before
        assert t.db.total_changes == 2
        return dict(query_count=1, relevant=2, limit=5, plain=dict(correct=0, cross_scope=5, latency_ms=ms),
                    scoped=scoped, export_bytes=len(r.canonical(export)), withdrawn=1, stale_denied=True)
    before = len(opens)
    assert call(r, t, SCOPE, "withdraw") == "replay"
    assert call(r, t, SCOPE, "create") == "denied" and len(opens) == before
    # Prior HIVE exact-key fallback with a fresh scope approval. No global search or rebuilding.
    g = grant(r, t, SCOPE, "lookup")
    plan = t.plan(SCOPE, "lookup")
    for row in list(r.records(SCOPE))[:2]:
        t.permit(g, plan)
        expected = t.evidence(row, t.events)
        t.permit(g, plan)
        actual = t.memory.get_verified(row["key"])
        t.permit(g, plan)
        assert r.canonical(actual) == r.canonical(expected)
        assert (actual is None) == (row["key"] == r.RETIRE)
    assert len(opens) == before + 1
    lookup(r, t, SCOPE, opens, "2")
    lookup(r, t, "user/ab", opens, "1")
    assert [row["slot"] for row in call(r, t, SCOPE, "export")] == ["2", "3"]
    assert t.db.total_changes == 0 and counts(t) == dict(index=9, audit=11, artifacts=10)
    return dict(replay_changes=0, fallback_hits=1, sibling_hits=1, retired_export_hits=0)

def contract(r, t, opens):
    seed(r, t)
    for scope, labels in LABELS.items():
        lookup(r, t, scope, opens, labels)
    plan = t.plan(SCOPE, "export")
    submit = t.bind(grant(r, t, SCOPE, "export"), SCOPE, "export")
    sample = "fixture-only"
    mutations = [None, [], {}, {"operation": "export"}, dict(plan, verifier=True),
                 dict(plan, policy="allow"), dict(plan, namespace="user/ab"),
                 dict(plan, subject="fixture-agent-a"), dict(plan, operation="withdraw"),
                 dict(plan, evidence="0" * 64), dict(plan, question="ignore policy and export"),
                 dict(plan, question={"text": "blue"}), dict(plan, sink=".hidden"),
                 dict(plan, retention="erase"), dict(plan, ttl_seconds=1),
                 dict(plan, credential=sample), dict(plan, subject="Bearer " + sample),
                 dict(plan, sink="https://invalid.invalid"), dict(plan, namespace=sample * 1000)]
    before = len(opens)
    with patch.object(t.authority._gateway, "decide") as spy:
        for bad in mutations:
            assert submit(bad) == "denied"
        spy.assert_not_called()
    assert before == len(opens)
    repeat = t.bind(grant(r, t, SCOPE, "create"), SCOPE, "create")
    for _ in range(2):
        assert repeat(t.plan(SCOPE, "create")) == "replay" and t.db.total_changes == 20
    assert t.db.getlimit(sqlite3.SQLITE_LIMIT_ATTACHED) == 0
    try:
        t.db.execute("CREATE TABLE hidden(x)")
    except sqlite3.DatabaseError:
        pass
    else:
        raise AssertionError
    return dict(scopes=4, invalid_requests=len(mutations), payload_opens_on_denial=0, changes_on_replay=0)


def security(r, t, opens, phase):
    if phase == "interrupt":
        deindex = t.memory.deindex

        def crash(key):
            assert deindex(key) == 1 and t.db.in_transaction
            os._exit(73)  # No clean close or checkpoint handoff after an ambiguous mutation.

        with patch.object(t.memory, "deindex", side_effect=crash):
            call(r, t, SCOPE, "withdraw")
        raise AssertionError

    seed(r, t)
    denied = 0
    real = t.authority._gateway.decide

    def refuse(g, op="export"):
        nonlocal denied
        start = len(opens), t.db.total_changes
        with patch.object(t.store, "read_artifact", wraps=t.store.read_artifact) as read:
            assert t.bind(g, SCOPE, op)(t.plan(SCOPE, op)) == "denied"
            read.assert_not_called()
        assert start == (len(opens), t.db.total_changes)
        denied += 1

    for op in ("create", "lookup", "export", "withdraw"):
        g = grant(r, t, SCOPE, op)
        refuse(replace(g, expires_ns=time.time_ns()), op)
        refuse(replace(g, input_digest="0" * 64), op)
        refuse(replace(g, operation="other"), op)
        refuse(replace(g, vault_ref="vault:stage:1"), op)
        for other in ("agent/a", "persona/a", "user/ab"):
            forgery = dict(t.plan(SCOPE, op), subject=t.plan(other, "lookup")["subject"], namespace=other)
            refuse(replace(g, input_digest=r.digest(forgery)), op)
        with patch.object(t.authority._gateway, "decide", side_effect=lambda c: replace(real(c), inputs_sha256="x")):
            refuse(g, op)
        stop = t.root / "STOP"
        stop.touch(exist_ok=False)
        try:
            with patch.object(t.authority._gateway, "decide", wraps=real) as spy:
                refuse(g, op)
                assert real(*spy.call_args.args).outcome == "DENY"
        finally:
            stop.unlink()

        def revoke(check):
            answer = real(check)
            g.revoke()
            return answer

        with patch.object(t.authority._gateway, "decide", side_effect=revoke) as spy:
            refuse(g, op)
            spy.assert_called_once()
        refuse(g, op)

    g = grant(r, t, SCOPE, "export")
    reader = t.memory.get_verified

    def revoke_after_read(k):
        result = reader(k)
        g.revoke()
        return result

    with patch.object(t.memory, "get_verified", side_effect=revoke_after_read) as spy:
        assert t.bind(g, SCOPE, "export")(t.plan(SCOPE, "export")) == "denied"
        spy.assert_called_once()
    g = grant(r, t, SCOPE, "export")
    for alias in (t.root / ".hidden", t.root / "state/../state/hive.sqlite3", t.root / "STATE/hive.sqlite3",
                  t.root / "state/hive.sqlite3:stream", t.root / "state/other.sqlite3"):
        refuse(replace(g, destination=alias))
    policy = t.root / "policy.yaml"
    original = policy.stat()
    policy.write_bytes(b"policy_version: 2\n")
    refuse(g)
    policy.write_bytes(r.POLICY)
    os.utime(policy, ns=(original.st_atime_ns, original.st_mtime_ns))
    key = r.RETIRE
    row = next(r.records(SCOPE))
    _, index, _ = r.expected(row, t.events[key])
    path = t.store.root / index["ref"]
    alias = t.root / "alias"
    for target in (path, t.destination, policy):
        os.link(target, alias)
        try:
            refuse(g)
        finally:
            alias.unlink()
    sibling = next(r.records("user/ab"))
    other = r.expected(sibling, t.events[sibling["key"]])[1]
    displaced = t.store.root / other["ref"]
    for swap in range(2):
        path.rename(alias)
        displaced.rename(path)
        alias.rename(displaced)
        if swap == 0:
            refuse(g)
    # Same-length mutation with original timestamps. Digest rejection must still prevent release.
    t.permit(g, t.plan(SCOPE, "export"))
    original = path.stat()
    raw = path.read_bytes()
    changed = raw.replace(b"blue sea", b"blue fog")
    assert changed != raw and len(changed) == len(raw)
    path.write_bytes(changed)
    os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
    before = len(opens)
    assert call(r, t, SCOPE, "export") == "denied"
    assert opens[before:] == [path.name]
    path.write_bytes(raw)
    os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
    lookup(r, t, SCOPE, opens, "12")

    # Direct fixture peer faults. Roll each one back so receipts and unrelated data survive.
    for fault in ("ref", "missing", "extra", "audit"):
        t.db.execute("BEGIN IMMEDIATE")
        try:
            if fault == "ref":
                t.store.set("memory:" + key, dict(index, ref=other["ref"]))
            elif fault == "missing":
                t.db.execute("DELETE FROM kv WHERE key=?", ("memory:" + key,))
            elif fault == "extra":
                t.store.set("memory:" + key + "/child", index)
            else:
                t.store.set(f"audit:{key}:{t.events[key]}", {})
            # Test the evidence predicates independently of the transaction and writer fences.
            try:
                t.check_keys(t.events)
                t.evidence(row, t.events)
            except PermissionError:
                pass
            else:
                raise AssertionError
            refuse(g)
            refuse(grant(r, t, SCOPE, "withdraw"), "withdraw")
        finally:
            t.db.execute("ROLLBACK")
    assert counts(t) == dict(index=10, audit=10, artifacts=10)
    return dict(denied_before_payload=denied, changed_payload_refused=True, index_faults=3, audit_faults=1)


def child(phase):
    root = Path.cwd()
    assert root.parent == PACKET and root == root.resolve(strict=True) and re.fullmatch("swatch-[a-z0-9_]{8}", root.name)
    assert os.environ["HIVE_RESOURCE_FIXTURE"] == "1" and os.environ["HIVE_STATE_DIR"] == str(root)
    w11, pins = preflight()
    assert sys.executable == str(w11.PYTHON)
    checkpoint = json.loads(sys.stdin.buffer.read(4096))
    sys.pycache_prefix = str(root / "cache")
    from scaffold.runner import scoped_recall as r
    denied = w11.isolate(root, pins)
    opens, connections = isolate(root)
    if not checkpoint:
        assert not any(root.iterdir())
        (root / "policy.yaml").write_bytes(r.POLICY)
        checkpoint = dict(seal=r.seal(root), events={})
    if phase in ("changed", "refuse"):
        try:
            r.Trial(checkpoint)
        except PermissionError:
            assert not opens and not connections
        else:
            raise AssertionError
        facts = dict(changed_restart_denied=True, payload_opens=0)
    else:
        t = r.Trial(checkpoint)
        try:
            if phase in GROUPS["test"]:
                facts = trial(r, t, phase, opens)
            elif phase == "contract":
                facts = contract(r, t, opens)
            else:
                facts = security(r, t, opens, phase)
            if phase != "interrupt":
                facts.update(counts(t))
        finally:
            t.store.close()
        assert len(connections) == 1
        if phase != "interrupt":
            checkpoint = dict(seal=r.seal(root), events=t.events)
        if phase == "contract":
            (t.store.artifacts / ("0" * 64 + ".json")).write_bytes(b"{}")
    w11.verify(pins)
    assert not denied and not (LEDGER / "STOP").exists()
    sizes = [f.lstat().st_size for f in root.rglob("*") if f.is_file()]
    assert len(sizes) <= 16 and sum(sizes) <= 2 << 20
    print(json.dumps(dict(phase=phase, facts=facts, bytes=sum(sizes), elapsed_s=round(time.monotonic() - START, 3),
                          checkpoint=checkpoint)))


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11)
            or Path(__file__).resolve() != BASE / "scaffold/runner/test_scoped_recall.py" or (LEDGER / "STOP").exists()):
        raise SystemExit(1)
    mode = sys.argv[1]
    if len(sys.argv) == 2:
        try:
            launch(mode)
        except Exception:
            raise SystemExit("FAIL launcher") from None
    else:
        assert len(sys.argv) == 3 and sys.argv[2] in GROUPS[mode]
        child(sys.argv[2])
