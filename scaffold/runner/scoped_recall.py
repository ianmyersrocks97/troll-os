"""HI-03 fixed swatch trial. Only the trusted disposable launcher constructs a Trial.
No service or generic memory API. Only the bound request is treated as untrusted data.
"""
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
from pathlib import Path

from scaffold.runner import stage_receipt as w04

_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_SRC  # noqa: E402

LEDGER = Path("D:/hive-work/hx-resume-20261213/integration/ledger/overseer")
PACKET = LEDGER / "packets/HI-03-SCOPE/a1"
POLICY = b"policy_version: 1\n"
DB = "hive.sqlite3"
SOURCE = "synthetic-swatches-v1"
# Synthetic labels only. No profile resolution, caller strings, TTL or dynamic queries.
SWATCHES = {
    "agent/a": ("blue lake", "blue sky", "blue ink"),
    "persona/a": ("blue day", "blue ice", "blue fog"),
    "user/a": ("blue sea", "blue gem", "rose jet"),
    "user/ab": ("blue sea",),
}
RETIRE = "user/a/1"
QUERY = "blue swatch"
LIMIT = 5


def require(valid):
    if not valid:
        raise PermissionError


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def records(scope):
    for slot, color in enumerate(SWATCHES[scope], 1):
        key = f"{scope}/{slot}"
        value = color + " swatch"
        yield dict(key=key, value=value, source=SOURCE,
                   provenance=dict(kind="working", origin_id=key, sha256=digest([SOURCE, key, value])))


def expected(record, timestamp):
    """Reconstruct both wire formats from the fixed corpus and host-witnessed time."""
    payload = dict(key=record["key"], value=record["value"], source=SOURCE, timestamp=timestamp,
                   verified=True, ttl_seconds=None, metadata=dict(provenance=record["provenance"]))
    payload["digest"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    common = {k: payload[k] for k in ("key", "digest", "verified", "timestamp", "source")}
    index = dict(common, provenance=record["provenance"], ref=f"artifacts/{digest(payload)}.json")
    return payload, index, dict(common, op="store")


def identities(root):
    """Only filesystem metadata, never a scan of artifact contents."""
    w04._directory(root)
    names = {}
    size = 0

    def walk(path):
        nonlocal size
        info = path.lstat()
        name = path.relative_to(root).as_posix()
        require(len(names) < 22 and w04._plain(info) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)
        ident = [info.st_dev, info.st_ino]
        if stat.S_ISDIR(info.st_mode):
            require(name in (".", "state", "state/artifacts"))
            names[name] = ident
            for child in path.iterdir():
                walk(child)
            return
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        size += info.st_size
        require(size <= 2 << 20)
        if name in ("state/" + DB + suffix for suffix in ("", "-wal", "-shm")):
            names[name] = ident
        else:
            require(name in ("policy.yaml", "STOP")
                    or re.fullmatch(r"state/artifacts/[0-9a-f]{64}\.json", name))
            require(info.st_size <= 1024)
            names[name] = ident + [info.st_size, info.st_mtime_ns]

    walk(root)
    return names


def seal(root):
    """Closed SQLite hash + file identities. Trusted launcher holds the witness out of band."""
    names = identities(root)
    db = root / "state" / DB
    require(all("sqlite3-" not in name for name in names))
    database = hashlib.sha256(db.read_bytes()).hexdigest() if "state/" + DB in names else None
    return digest([names, database])


def sql_guard(action, table, column, db, source):
    if not source and (action in (sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SELECT)
                       or (db == "main" and table == "kv" and action in
                           (sqlite3.SQLITE_READ, sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE))
                       or (action == sqlite3.SQLITE_FUNCTION and column == "like")
                       or (action == sqlite3.SQLITE_PRAGMA and table == "data_version" and not column)):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


class Trial:
    def __init__(self, checkpoint):
        root = self.root = Path.cwd()
        self.destination = root / "state" / DB
        require(root.parent == PACKET and re.fullmatch("swatch-[a-z0-9_]{8}", root.name)
                and os.environ.get("HIVE_RESOURCE_FIXTURE") == "1"
                and os.environ.get("HIVE_STATE_DIR") == str(root) and not (LEDGER / "STOP").exists())
        require(seal(root) == checkpoint["seal"])
        self.events = dict(checkpoint["events"])
        initial = identities(root)
        require("policy.yaml" in initial and (root / "policy.yaml").read_bytes() == POLICY)
        require(bool(self.events) == ("state" in initial))
        if not self.events:
            require(set(initial) == {".", "policy.yaml"})
        self.authority = w04.ReceiptHost(root)
        from hive import memory_store, storage
        for mod in (memory_store, storage):
            require(Path(mod.__file__).resolve() == (HIVE_SRC / (mod.__name__.replace(".", "/") + ".py")).resolve())
        require(seal(root) == checkpoint["seal"])
        self.store = storage.Store(self.destination.parent)
        self.memory = memory_store.MemoryStore(self.store)
        self.db = db = self.store.db
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA busy_timeout=500")
            require(db.execute("PRAGMA max_page_count=128").fetchone()[0] == 128)
            db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4096)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 512)
            db.set_authorizer(sql_guard)
            self.version = db.execute("PRAGMA data_version").fetchone()[0]
            self.files = identities(root)
            self.changes = db.total_changes
            self.check_keys(self.events)
        except BaseException:
            self.store.close()
            raise

    def check_keys(self, events):
        # Inspect key membership only. Never fetch another scope's values.
        keys, artifacts = set(), set()
        for key, ts in events.items():
            if key.startswith("-"):
                require(key == "-" + RETIRE and RETIRE in events)
                keys.add(f"audit:{RETIRE}:deindex:{ts}")
            else:
                record, = [r for r in records(key.rsplit("/", 1)[0]) if r["key"] == key]
                artifacts.add("state/" + expected(record, ts)[1]["ref"])
                keys.add(f"audit:{key}:{ts}")
                if "-" + key not in events:
                    keys.add("memory:" + key)
        require({r[0] for r in self.db.execute("SELECT key FROM kv LIMIT 22")} == keys)
        require({n for n in identities(self.root) if n.endswith(".json")} == artifacts)

    def plan(self, scope, op):
        """Host only. Bind the current label set, version and local sink to a W04 grant."""
        require(scope in SWATCHES and op in ("create", "lookup", "export", "withdraw"))
        batch = list(records(scope))
        if op == "withdraw":
            require(scope == "user/a")
            batch = [r for r in batch if r["key"] == RETIRE]
        versions = []
        if op != "create":
            for row in batch:
                key = row["key"]
                versions.append((self.events[key], None if op == "withdraw" else self.events.get("-" + key)))
        return dict(subject="fixture-" + scope.replace("/", "-"), namespace=scope, operation=op,
                    evidence=digest([batch, versions]), question=QUERY if op == "lookup" else "",
                    sink="local-projection" if op in ("lookup", "export") else "fixture-store")

    def permit(self, grant, plan):
        require(os.environ.get("HIVE_RESOURCE_FIXTURE") == "1" and os.environ.get("HIVE_STATE_DIR") == str(self.root)
                and type(grant) is w04.Grant and grant.active() and grant.vault_ref is None
                and type(grant.destination) is type(self.destination)
                and str(grant.destination) == str(self.destination)
                and all(type(v) is str for v in (grant.work_id, grant.operation, grant.input_digest))
                and grant.work_id == "HX-HI03" and grant.operation == plan["operation"]
                and grant.input_digest == digest(plan) and plan == self.plan(plan["namespace"], grant.operation))
        names = identities(self.root)
        require(not (LEDGER / "STOP").exists() and names.get("policy.yaml") == self.files["policy.yaml"]
                and (self.root / "policy.yaml").read_bytes() == POLICY)
        m = self.authority._module
        check = dict(kind="PERMISSION_CHECK", tool=grant.operation, allowed_tools=[grant.operation],
                     path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                     input_digest=grant.input_digest)
        identity = m.DecisionRequest.from_mapping(check).sha256()
        answer = self.authority._gateway.decide(check)
        require(type(answer) is m.Decision and answer.kind is m.DecisionKind.PERMISSION_CHECK
                and type(answer.policy_version) is int and answer.policy_version == 1
                and type(answer.outcome) is str and answer.outcome == "ALLOW"
                and type(answer.inputs_sha256) is str and answer.inputs_sha256 == identity)
        require(os.environ.get("HIVE_RESOURCE_FIXTURE") == "1" and os.environ.get("HIVE_STATE_DIR") == str(self.root)
                and identities(self.root) == self.files and (self.root / "policy.yaml").read_bytes() == POLICY
                and not (LEDGER / "STOP").exists() and not (self.root / "STOP").exists()
                and self.db.execute("PRAGMA data_version").fetchone()[0] == self.version
                and self.db.total_changes == self.changes and grant.active())

    def match(self, key, value):
        require(self.db.execute("SELECT 1 FROM kv WHERE key=? AND value=?", (key, canonical(value))).fetchone())

    def evidence(self, row, events):
        key = row["key"]
        ts = events[key]
        payload, index, audit = expected(row, ts)
        self.match(f"audit:{key}:{ts}", audit)
        if "-" + key in events:
            removed = events["-" + key]
            self.match(f"audit:{key}:deindex:{removed}", dict(op="deindex", key=key, timestamp=removed))
            return None
        self.match("memory:" + key, index)
        return payload

    def effect(self, row, events, remove):
        key = row["key"]
        if remove:
            require(self.memory.deindex(key) == 1)
        else:
            self.memory.store_verified(**row)
        # Exactly one audit receipt and one index change. No unobserved effect can be retried.
        require(self.db.total_changes == self.changes + 2)
        self.changes += 2
        prefix = f"audit:{key}:" + ("deindex:" if remove else "")
        receipt, = [r[0] for r in self.db.execute("SELECT key FROM kv LIMIT 22") if r[0].startswith(prefix)]
        events[("-" if remove else "") + key] = float(receipt[len(prefix):])
        self.check_keys(events)
        files = identities(self.root)
        require(all(files.get(k) == v for k, v in self.files.items()))
        self.files = files

    def bind(self, grant, scope, op):
        plan = self.plan(scope, op)

        def permit():
            self.permit(grant, plan)

        def submit(request):
            try:
                require(type(request) is dict and len(request) == len(plan)
                        and all(type(k) is str and type(v) is str and len(k) <= 16 and len(v) <= 64
                                for k, v in request.items()) and request == plan)
                permit()
                require(not self.db.in_transaction)
                self.db.execute("BEGIN IMMEDIATE")
                try:
                    events = self.events.copy()
                    self.check_keys(events)
                    changed = False
                    projection = []
                    for row in records(scope):
                        key = row["key"]
                        if op == "withdraw" and key != RETIRE:
                            continue
                        permit()
                        if op == "create":
                            require("-" + key not in events)
                            if key not in events:
                                self.effect(row, events, False)
                                changed = True
                                permit()
                        payload = self.evidence(row, events)
                        if payload is None:
                            continue
                        # A pinned exact index and content address precede every value read.
                        permit()
                        entry = self.memory.get_verified(key)
                        require(canonical(entry) == canonical(payload))
                        if op == "withdraw":
                            permit()
                            self.effect(row, events, True)
                            changed = True
                            permit()
                            require(self.evidence(row, events) is None)
                        elif op == "export" or (op == "lookup" and all(
                                term in entry["value"] for term in QUERY.split())):
                            projection.append(dict(slot=key.rsplit("/", 1)[1], swatch=entry["value"],
                                                   source=SOURCE, sha256=row["provenance"]["sha256"]))
                    result = projection[:LIMIT] if op in ("lookup", "export") else ("applied" if changed else "replay")
                    require(len(canonical(result)) <= 1024)
                    self.check_keys(events)
                    permit()
                    self.db.execute("COMMIT")
                    self.events = events
                    return result
                except BaseException:
                    if self.db.in_transaction:
                        self.db.execute("ROLLBACK")
                    raise
            except Exception:
                return "denied"

        return submit
