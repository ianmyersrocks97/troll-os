"""Private a2 update rehearsal. No artifact installation, key import or deployment.

The high-water mark is trusted local state outside the candidate partition.
An existing known-good slot can boot after a failed health check without
lowering that mark or authorizing any older package for fresh installation.
"""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

DOMAIN = b"HexGenieOS/a2/fixture/update/v1\0"
TARGET = "hexgenieos-bootc-linux-x86_64-private-rehearsal"


def manifest(sequence, artifact):
    if type(sequence) is not int or not 0 < sequence < 2**63:
        raise ValueError("invalid sequence")
    if not artifact:
        raise ValueError("empty payload")
    fields = dict(target=TARGET, sequence=sequence, size=len(artifact),
                  sha256=hashlib.sha256(artifact).hexdigest())
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("ascii")


def provision(db):
    """Trusted rehearsal setup only. Never reinitialize on verification failure."""
    with db:
        db.execute("CREATE TABLE trusted (id INTEGER PRIMARY KEY CHECK (id = 1), "
                   "highest INTEGER NOT NULL CHECK (highest >= 0)) STRICT")
        db.execute("INSERT INTO trusted VALUES (1, 0)")


def admit(db, trusted_public_key, raw, signature, payload):
    if len(raw) > 1024:
        raise ValueError("oversized manifest")
    trusted_public_key.verify(signature, DOMAIN + raw)
    claim = json.loads(raw)
    if type(claim) is not dict or raw != manifest(claim.get("sequence"), payload):
        raise ValueError("noncanonical or mismatched manifest")
    sequence = claim["sequence"]
    with db:
        changed = db.execute("UPDATE trusted SET highest = ? WHERE id = 1 AND highest < ?",
                             (sequence, sequence))
        if changed.rowcount != 1:
            raise ValueError("missing state, replay or downgrade")
    return sequence


def rehearsal():
    # No private bytes leave memory. Only the synthetic payload is signed.
    key = Ed25519PrivateKey.generate()
    public = key.public_key()
    payload = b"synthetic bootc payload for private HexGenieOS rehearsal"
    raw = manifest(2, payload)
    signature = key.sign(DOMAIN + raw)
    with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as folder:
        path = Path(folder) / "trusted.sqlite"
        with closing(sqlite3.connect(path)) as db:
            provision(db)
            accepted = admit(db, public, raw, signature, payload)
        checks = {}
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
            for case, seq, data in (("replay", 2, payload), ("downgrade", 1, payload),
                                    ("tamper", 3, payload + b"!")):
                candidate = manifest(seq, payload)
                try:
                    admit(db, public, candidate, key.sign(DOMAIN + candidate), data)
                except ValueError:
                    checks[case] = "refused"
                else:
                    raise RuntimeError("unsafe admission")
            if db.execute("SELECT highest FROM trusted WHERE id=1").fetchone() != (accepted,):
                raise RuntimeError("trusted state changed")
    return dict(scope="fixture", algorithm="Ed25519", release="BLOCKED", installed=False,
                manifest=json.loads(raw), signature_hex=signature.hex(),
                ephemeral_public_key_hex=public.public_bytes_raw().hex(), checks=checks)


if __name__ == "__main__":
    print(json.dumps(rehearsal(), sort_keys=True))
