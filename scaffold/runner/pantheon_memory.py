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
