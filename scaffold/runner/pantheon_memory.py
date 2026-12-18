"""HI-03 synthetic swatches only. A single trusted supervisor owns the disposable
Store, private key, independent witness, role binding and evidence. Workers see
only inert bytes. No service, personal corpus, live keys or general write API.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scaffold.runner.stage_receipt import Grant
from scaffold.runner.scoped_recall import canonical, digest, records, require, SOURCE

SCOPE = "user/a"
FIXTURES = {row["key"]: row["value"] for row in records(SCOPE)}
ROLE = dict(add="recorder", correct="teacher", dispute="teacher", verify="verifier",
            forget="cleanup", rotate="supervisor")
KEY = "HI-03:synthetic:sealed:v1"
DOMAIN = b"HI-03/swatches/snapshot/v1\0"


@dataclass(frozen=True)
class Witness:
    project: str
    serial: int
    epoch: int
    head: str
    public: object


def encode(obj):
    return canonical(obj).encode()


def evidence(key, claim):
    """Host fixture check only. An incoming claim cannot assign its own verdict."""
    require(key in FIXTURES and claim == FIXTURES[key])
    return digest([SCOPE, SOURCE, key, claim, "exact-v1"])


def inspect(raw, witness):
    require(type(raw) is bytes and 0 < len(raw) <= 16384
            and sha256(raw).hexdigest() == witness.head)
    packet = json.loads(raw)
    body = packet["body"]
    try:
        witness.public.verify(bytes.fromhex(packet["signature"]), DOMAIN + encode(body))
    except (InvalidSignature, ValueError) as exc:
        raise PermissionError("invalid snapshot") from exc
    require(raw == encode(packet) and set(packet) == {"body", "signature"}
            and body["project"] == witness.project and body["epoch"] == witness.epoch
            and body["serial"] == witness.serial and body["scope"] == SCOPE
            and body["manifest"] == digest([body["records"], body["forgotten"]])
            and not set(body["records"]).intersection(body["forgotten"]))
    return body


def archive(store, witness):
    raw = encode(store.get(KEY))
    inspect(raw, witness)
    return raw


def restore(empty_store, raw, witness):
    """New Store only. An old valid archive cannot move the external witness back."""
    inspect(raw, witness)
    with transaction(empty_store):
        require(empty_store.get(KEY) is None)
        empty_store.set(KEY, json.loads(raw))
        require(archive(empty_store, witness) == raw)


def index(store, witness):
    """IDs are the original stable keys, never the new position after deletion."""
    rows = inspect(archive(store, witness), witness)["records"]
    return {k: row["claim"] for k, row in rows.items() if row["status"] != "DIS"}


class transaction:
    def __init__(self, store):
        self.db = store.db

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, value, trace):
        self.db.execute("ROLLBACK" if kind else "COMMIT")


class FixtureHost:
    """No worker may construct or receive this object. No caller-chosen files."""
    def __init__(self):
        self.signer = Ed25519PrivateKey.generate()
        self.witness = Witness(secrets.token_hex(16), 0, 1, "", self.signer.public_key())

    def bind(self, store, grant, role):
        """Only exact bytes on a preapproved, single-use teaching channel can commit."""
        parent = self.witness
        require(type(grant) is Grant and grant.work_id == parent.project
                and grant.operation == "correct" and role == ROLE["correct"]
                and grant.destination == store.root / "hive.sqlite3" and grant.active())

        def submit(raw):
            try:
                require(type(raw) is bytes and 0 < len(raw) <= 1024 and grant.active()
                        and sha256(raw).hexdigest() == grant.input_digest)
                msg = json.loads(raw)
                require(type(msg) is dict and set(msg) == {"key", "claim", "source", "head"}
                        and raw == encode(msg) and msg["head"] == parent.head)
                return self.apply(store, role=role, source=msg["source"], action="correct",
                                  key=msg["key"], claim=msg["claim"], parent=parent,
                                  active=grant.active)
            finally:
                grant.revoke()

        return submit

    def apply(self, store, *, role, source, action, key, parent, claim=None, proof=None,
              active=lambda: True):
        # Both role and source are supplied by the authenticated host, never by a passage.
        require(active() and role and source == SOURCE and action in ROLE and role == ROLE[action]
                and parent == self.witness and (action == "rotate" or key in FIXTURES))
        signer = self.signer
        with transaction(store):
            if parent.serial:
                state = inspect(archive(store, parent), parent)
                rows, forgotten = state["records"], state["forgotten"]
            else:
                require(store.get(KEY) is None)
                rows, forgotten = {}, []
            require(action == "verify" or proof is None)
            require(action in ("add", "correct") or claim is None)
            now = datetime.now(timezone.utc).isoformat()
            if action == "rotate":
                require(key is None)
                signer = Ed25519PrivateKey.generate()
            else:
                require(key not in forgotten and (key in rows) == (action != "add"))
                if action in ("add", "correct"):
                    require(claim in FIXTURES.values())
                    rows[key] = dict(claim=claim, origin="SIM", status="UNK", proof=None,
                                     source=source, role=role, created=now, revision=parent.serial + 1)
                elif action == "forget":
                    del rows[key]
                    forgotten.append(key)
                elif action == "dispute":
                    rows[key].update(status="DIS", proof=None)
                elif action == "verify":
                    require(rows[key]["status"] == "UNK" and proof == evidence(key, rows[key]["claim"]))
                    rows[key].update(status="VER", proof=proof)
                if key in rows:
                    rows[key].update(last_role=role, updated=now)
            body = dict(project=parent.project, scope=SCOPE, epoch=parent.epoch + int(action == "rotate"),
                        serial=parent.serial + 1, previous=parent.head, source=source,
                        stamp=now, role=role, action=action, records=rows, forgotten=forgotten,
                        manifest=digest([rows, forgotten]))
            packet = dict(body=body, signature=signer.sign(DOMAIN + encode(body)).hex())
            witness = Witness(body["project"], body["serial"], body["epoch"],
                              sha256(encode(packet)).hexdigest(), signer.public_key())
            store.set(KEY, packet)
            require(archive(store, witness) == encode(packet) and active())
        self.signer, self.witness = signer, witness
        return witness


class PersonalMemoryBridge:
    """Real fixture-free bridge over canonical HIVE Store + bitemporal MemoryStore (HV4-01/02/03).

    Supports optional SQLCipher + AES-GCM encryption at rest, Ed25519 signed entries,
    project/scope pre-filtered FTS5 + sqlite-vec hybrid search, tombstone forget, atomic
    rollback, TTL purging, and Graceful Exit plaintext export.
    """

    HANDSFREE_LEVEL = "H0"

    def __init__(
        self,
        state_dir,
        *,
        passphrase: str | None = None,
        recovery_code: str | None = None,
        embed_endpoint: str | None = None,
    ):
        import sys
        from pathlib import Path
        from scaffold import hive_root

        if str(hive_root.HIVE_SRC) not in sys.path:
            sys.path.insert(0, str(hive_root.HIVE_SRC))
        from hive.memory_store import MemoryStore
        from hive.storage import Store

        self.state_dir = Path(state_dir)
        self.store = Store(self.state_dir, passphrase=passphrase, recovery_code=recovery_code)
        self.memory = MemoryStore(self.store, embed_endpoint=embed_endpoint)

    @property
    def is_encrypted(self) -> bool:
        return self.store.is_encrypted

    @property
    def recovery_code(self) -> str | None:
        return self.store.recovery_code

    def remember(
        self,
        *,
        key: str,
        value,
        project_id: str = "default",
        scope: str = "user",
        data_class: str = "P0",
        source: str = "user",
        ttl_seconds: int | None = None,
        valid_from: float | None = None,
        reason: str = "remember",
    ) -> dict:
        return self.memory.remember(
            key=key,
            value=value,
            project_id=project_id,
            scope=scope,
            data_class=data_class,
            source=source,
            ttl_seconds=ttl_seconds,
            valid_from=valid_from,
            reason=reason,
        )

    def semantic_search(self, query: str, *, project_id: str = "default", allowed_scopes=("user",), limit: int = 10) -> list[dict]:
        return self.memory.semantic_search(
            query,
            project_id=project_id,
            allowed_scopes=allowed_scopes,
            limit=limit,
        )

    def forget(self, key: str, *, project_id: str = "default", reason: str = "user_forget") -> dict:
        return self.memory.forget(key, project_id=project_id, reason=reason)

    def rollback(self, commit_id: str, *, reason: str = "rollback") -> dict:
        return self.memory.rollback(commit_id, reason=reason)

    def purge_expired(self, now: float | None = None) -> dict:
        return self.memory.purge_expired(now=now)

    def verify_entry(self, entry) -> bool:
        return self.memory.verify_entry(entry)

    def export_plaintext_db(self, dest_path):
        return self.store.export_plaintext_db(dest_path)

    def close(self) -> None:
        self.store.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
