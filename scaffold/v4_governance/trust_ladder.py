"""Signed Store-write verifier + unified Revocation & Trust-Ladder registry.

Charter enforcement (Charter §12 / v4 §4 items 1.0, 1.3, B5, B19, D10):
- Store writes are Ed25519-signed envelopes. The private key is loaded only from an external host
  key path; paths inside configured worker/temp staging roots are refused. Unsigned, malformed or
  bad-signature writes raise ``StoreWriteRejected`` before anything touches SQLite.
- Revocations live in SQLite with the ``*`` sentinel instead of NULL so
  ``UNIQUE(store_scope, capability_id, artifact_digest, admission_id)`` really is unique.
  Execution-time matching checks active (``state='revoked'``) rows in order: artifact_digest first,
  then capability_id, then admission_id, so an unrevoked row never shadows a narrower or broader
  active revocation. Revoke and un-revoke are signed tombstones.
- Trust ladder per capability per store: observe -> propose -> act_with_undo -> act. Promotion is
  only ever *proposed*; it lands only with a recorded Ed25519-signed user grant (B19, D10).
  A rejected or undone outcome demotes one level automatically, with no user action (B5).
- Domain-separated signatures: a store-write signature can never be replayed as a user grant.
- No network, no paid spend.
"""
from __future__ import annotations

import errno
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

try:
    from .sqlite_ledger import assert_local_sqlite_path
except ImportError:  # imported as a top-level module
    from sqlite_ledger import assert_local_sqlite_path  # type: ignore

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

WILDCARD = "*"
LEVELS = ("observe", "propose", "act_with_undo", "act")
DOMAIN_STORE_WRITE = b"hive.v4.store-write\x00"
DOMAIN_USER_GRANT = b"hive.v4.user-grant\x00"
DOMAIN_EPISODE = b"hive.v4.episode\x00"
DEMOTING_OUTCOMES = ("reject", "rejected", "undo", "undone")
NON_DEMOTING_OUTCOMES = ("accept", "accepted", "edit", "edited")
VALID_OUTCOMES = DEMOTING_OUTCOMES + NON_DEMOTING_OUTCOMES


class StoreWriteRejected(Exception):
    """A write was unsigned, malformed or carried a bad signature."""


class UnsignedWriteError(StoreWriteRejected):
    pass


class BadSignatureError(StoreWriteRejected):
    pass


class KeyPathRefused(Exception):
    """The host key path is inside a worker/temp staging root (workers could read it)."""


class StaleWriteError(Exception):
    """A signed tombstone older than the current row (replay) was refused."""


def canonical_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


# -- Ed25519 primitives -----------------------------------------------------------------------
def _inside(path: Path, roots: Iterable[str | Path]) -> bool:
    candidates = (Path(os.path.abspath(str(path))), path.resolve(strict=False))
    for root in roots:
        r_path = Path(root)
        root_forms = (Path(os.path.abspath(str(r_path))), r_path.resolve(strict=False))
        for cand in candidates:
            for rf in root_forms:
                try:
                    cand.relative_to(rf)
                    return True
                except ValueError:
                    continue
    return False


def _is_link(p: Path) -> bool:
    try:
        if p.is_symlink():
            return True
        # Windows junctions/mount points are reparse points (Path.is_junction needs 3.12).
        return bool(getattr(os.lstat(p), "st_file_attributes", 0) & 0x400)
    except OSError:
        return True


def _check_key_path(path: str | Path, forbidden_roots: Iterable[str | Path]) -> Path:
    p = Path(path)
    for q in (p, *p.parents):
        if q.is_symlink() or (q.exists() and _is_link(q)):
            raise KeyPathRefused(f"refusing symlink/junction host key path: {q}")
    if _inside(p, forbidden_roots):
        raise KeyPathRefused(f"host key path {p} is inside a worker/temp staging root")
    return p


class Ed25519Verifier:
    def __init__(self, public_key: Ed25519PublicKey | bytes):
        if isinstance(public_key, (bytes, bytearray)):
            public_key = Ed25519PublicKey.from_public_bytes(bytes(public_key))
        self._pub = public_key

    @property
    def public_bytes(self) -> bytes:
        return self._pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    def verify(self, domain: bytes, message: dict, sig_hex: str) -> None:
        try:
            self._pub.verify(bytes.fromhex(sig_hex), domain + canonical_bytes(message))
        except (InvalidSignature, ValueError, TypeError) as exc:
            raise BadSignatureError("signature does not verify") from exc

    def verify_envelope(self, domain: bytes, env: Any) -> dict:
        """Check an {payload, ts, sig} envelope; returns the payload or raises."""
        if not isinstance(env, dict):
            raise StoreWriteRejected("write is not an object")
        sig = env.get("sig")
        if not sig:
            raise UnsignedWriteError("write is unsigned")
        if "payload" not in env or "ts" not in env:
            raise StoreWriteRejected("write missing payload/ts")
        self.verify(domain, {"payload": env["payload"], "ts": env["ts"]}, sig)
        return env["payload"]


class Ed25519Signer:
    def __init__(self, private_key: Ed25519PrivateKey):
        self._priv = private_key

    @property
    def verifier(self) -> Ed25519Verifier:
        return Ed25519Verifier(self._priv.public_key())

    def sign(self, domain: bytes, message: dict) -> str:
        return self._priv.sign(domain + canonical_bytes(message)).hex()

    def envelope(self, domain: bytes, payload: dict, ts: float | None = None) -> dict:
        ts = time.time() if ts is None else float(ts)
        return {"payload": payload, "ts": ts,
                "sig": self.sign(domain, {"payload": payload, "ts": ts})}

    def sign_write(self, payload: dict, ts: float | None = None) -> dict:
        return self.envelope(DOMAIN_STORE_WRITE, payload, ts)

    def sign_grant(self, payload: dict, ts: float | None = None) -> dict:
        return self.envelope(DOMAIN_USER_GRANT, payload, ts)


def load_host_key(path: str | Path, forbidden_roots: Iterable[str | Path] = ()) -> Ed25519Signer:
    """Load the PEM private key from an external host path (never from a worker-readable root)."""
    p = _check_key_path(path, forbidden_roots)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(p), flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise KeyPathRefused(f"refusing symlink host key path: {p}") from exc
        raise
    with os.fdopen(fd, "rb") as fh:
        raw = fh.read()
    key = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise StoreWriteRejected("host key is not Ed25519")
    return Ed25519Signer(key)


def generate_host_key(path: str | Path, forbidden_roots: Iterable[str | Path] = ()) -> Ed25519Signer:
    p = _check_key_path(path, forbidden_roots)
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    p.parent.mkdir(parents=True, exist_ok=True)
    p = _check_key_path(p, forbidden_roots)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    fd = os.open(str(p), flags, 0o600)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
    except BaseException:
        os.close(fd)
        raise
    with os.fdopen(fd, "wb") as fh:
        fh.write(pem)
    return Ed25519Signer(key)


def verify_store_write(write: Any, verifier: Ed25519Verifier) -> dict:
    """Return the signed payload or raise StoreWriteRejected (unsigned / bad signature)."""
    return verifier.verify_envelope(DOMAIN_STORE_WRITE, write)


# -- registry ---------------------------------------------------------------------------------
_SCHEMA = """
CREATE TABLE IF NOT EXISTS revocations (
    store_scope     TEXT NOT NULL DEFAULT '*',
    capability_id   TEXT NOT NULL DEFAULT '*',
    artifact_digest TEXT NOT NULL DEFAULT '*',
    admission_id    TEXT NOT NULL DEFAULT '*',
    state           TEXT NOT NULL CHECK (state IN ('revoked','unrevoked')),
    reason          TEXT NOT NULL DEFAULT '',
    ts_utc          REAL NOT NULL,
    signature       TEXT NOT NULL,
    UNIQUE (store_scope, capability_id, artifact_digest, admission_id),
    CHECK (NOT (capability_id='*' AND artifact_digest='*' AND admission_id='*'))
);
CREATE TABLE IF NOT EXISTS tombstones (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    envelope  TEXT NOT NULL,
    ts_utc    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS trust (
    store_scope   TEXT NOT NULL,
    capability_id TEXT NOT NULL,
    level         TEXT NOT NULL CHECK (level IN ('observe','propose','act_with_undo','act')),
    updated_utc   REAL NOT NULL,
    PRIMARY KEY (store_scope, capability_id)
);
CREATE TABLE IF NOT EXISTS trust_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_scope TEXT NOT NULL, capability_id TEXT NOT NULL, kind TEXT NOT NULL,
    from_level TEXT, to_level TEXT, detail TEXT, ts_utc REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS promotions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_scope TEXT NOT NULL, capability_id TEXT NOT NULL,
    from_level TEXT NOT NULL, to_level TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('proposed','granted','void')),
    proposed_utc REAL NOT NULL, grant_envelope TEXT, decided_utc REAL
);
"""


def _norm(v: str | None) -> str:
    return WILDCARD if v in (None, "") else str(v)


class TrustRegistry:
    def __init__(self, db_path: str | Path, store_verifier: Ed25519Verifier,
                 user_verifier: Ed25519Verifier,
                 clock: Callable[[], float] = time.time, busy_timeout_ms: int = 30_000,
                 *, forbid_container_paths: bool = True):
        if store_verifier is None or user_verifier is None:
            raise ValueError("both store_verifier and user_verifier are required")
        if not isinstance(store_verifier, Ed25519Verifier) or not isinstance(user_verifier, Ed25519Verifier):
            raise TypeError("store_verifier and user_verifier must be Ed25519Verifier instances")
        if store_verifier.public_bytes == user_verifier.public_bytes:
            raise ValueError("user_verifier must use a distinct key from store_verifier")
        if forbid_container_paths:
            assert_local_sqlite_path(db_path)
        self.path = str(db_path)
        self.store_verifier = store_verifier
        self.user_verifier = user_verifier
        self._clock = clock
        self._busy = busy_timeout_ms
        c = self._conn()
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(_SCHEMA)
        finally:
            c.close()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=self._busy / 1000.0, isolation_level=None)
        c.execute(f"PRAGMA busy_timeout={self._busy}")
        c.execute("PRAGMA synchronous=FULL")
        return c

    # ---- revocation ---------------------------------------------------------------------
    def apply_signed(self, write: Any) -> dict:
        """Apply a signed revoke / unrevoke tombstone. Rejects unsigned, bad or stale writes."""
        p = verify_store_write(write, self.store_verifier)
        op = p.get("op")
        if op not in ("revoke", "unrevoke"):
            raise StoreWriteRejected(f"unknown op {op!r}")
        key = tuple(_norm(p.get(k)) for k in
                    ("store_scope", "capability_id", "artifact_digest", "admission_id"))
        if key[1:] == (WILDCARD,) * 3:
            raise StoreWriteRejected("revocation needs a capability, artifact or admission id")
        ts = float(write["ts"])
        state = "revoked" if op == "revoke" else "unrevoked"
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                row = c.execute("SELECT ts_utc, signature FROM revocations WHERE store_scope=? AND "
                                "capability_id=? AND artifact_digest=? AND admission_id=?", key).fetchone()
                if row and row[1] == write["sig"]:
                    c.execute("COMMIT")
                    return {"state": state, "key": key, "replayed": True}
                if row and ts <= row[0]:
                    raise StaleWriteError(f"tombstone ts {ts} not newer than {row[0]}")
                c.execute(
                    "INSERT INTO revocations(store_scope, capability_id, artifact_digest, admission_id,"
                    " state, reason, ts_utc, signature) VALUES (?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(store_scope, capability_id, artifact_digest, admission_id) DO UPDATE SET "
                    "state=excluded.state, reason=excluded.reason, ts_utc=excluded.ts_utc, "
                    "signature=excluded.signature",
                    (*key, state, str(p.get("reason", "")), ts, write["sig"]))
                c.execute("INSERT INTO tombstones(envelope, ts_utc) VALUES (?,?)",
                          (json.dumps(write, sort_keys=True), ts))
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
        finally:
            c.close()
        return {"state": state, "key": key, "replayed": False}

    def check_revocation(self, store_scope: str, capability_id: str | None = None,
                         artifact_digest: str | None = None, admission_id: str | None = None) -> dict:
        """Execution-time check: artifact_digest tier, then capability_id tier, then admission_id."""
        store, cap, dig, adm = (_norm(store_scope), _norm(capability_id),
                                _norm(artifact_digest), _norm(admission_id))
        order = "ORDER BY (store_scope='*') ASC, ((capability_id='*')+(admission_id='*')) ASC LIMIT 1"
        cols = "store_scope, capability_id, artifact_digest, admission_id, state, reason, ts_utc"
        tiers = []
        if dig != WILDCARD:
            tiers.append(("artifact_digest",
                          f"SELECT {cols} FROM revocations WHERE state='revoked' AND artifact_digest=?"
                          f" AND capability_id IN ('*',?) AND admission_id IN ('*',?)"
                          f" AND store_scope IN ('*',?) {order}",
                          (dig, cap, adm, store)))
        if cap != WILDCARD:
            tiers.append(("capability_id",
                          f"SELECT {cols} FROM revocations WHERE state='revoked' AND artifact_digest='*'"
                          f" AND capability_id=? AND admission_id IN ('*',?)"
                          f" AND store_scope IN ('*',?) {order}",
                          (cap, adm, store)))
        if adm != WILDCARD:
            tiers.append(("admission_id",
                          f"SELECT {cols} FROM revocations WHERE state='revoked' AND artifact_digest='*'"
                          f" AND capability_id='*' AND admission_id=?"
                          f" AND store_scope IN ('*',?) {order}",
                          (adm, store)))
        c = self._conn()
        try:
            for name, sql, args in tiers:
                row = c.execute(sql, args).fetchone()
                if row:
                    return {"revoked": row[4] == "revoked", "matched_by": name,
                            "state": row[4], "scope": row[0], "reason": row[5]}
        finally:
            c.close()
        return {"revoked": False, "matched_by": None, "state": None, "scope": None, "reason": ""}

    def is_revoked(self, *args, **kwargs) -> bool:
        return self.check_revocation(*args, **kwargs)["revoked"]

    # ---- trust ladder -------------------------------------------------------------------
    def level(self, store_scope: str, capability_id: str) -> str:
        c = self._conn()
        try:
            row = c.execute("SELECT level FROM trust WHERE store_scope=? AND capability_id=?",
                            (store_scope, capability_id)).fetchone()
        finally:
            c.close()
        return row[0] if row else LEVELS[0]

    def _set_level(self, c, store, cap, level, kind, detail=""):
        old = c.execute("SELECT level FROM trust WHERE store_scope=? AND capability_id=?",
                        (store, cap)).fetchone()
        old = old[0] if old else LEVELS[0]
        now = self._clock()
        c.execute("INSERT INTO trust(store_scope, capability_id, level, updated_utc) VALUES (?,?,?,?) "
                  "ON CONFLICT(store_scope, capability_id) DO UPDATE SET level=excluded.level, "
                  "updated_utc=excluded.updated_utc", (store, cap, level, now))
        c.execute("INSERT INTO trust_events(store_scope, capability_id, kind, from_level, to_level,"
                  " detail, ts_utc) VALUES (?,?,?,?,?,?,?)", (store, cap, kind, old, level, detail, now))
        return old

    def propose_promotion(self, store_scope: str, capability_id: str) -> dict:
        """Record a *proposal* only. Nothing is promoted until a signed user grant is applied."""
        if store_scope == WILDCARD:
            raise ValueError("trust is per concrete store")
        cur = self.level(store_scope, capability_id)
        i = LEVELS.index(cur)
        if i == len(LEVELS) - 1:
            raise ValueError(f"{capability_id} already at top level")
        to = LEVELS[i + 1]
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT id FROM promotions WHERE store_scope=? AND capability_id=? AND "
                            "from_level=? AND status='proposed'", (store_scope, capability_id, cur)).fetchone()
            if row:
                pid = row[0]
            else:
                pid = c.execute("INSERT INTO promotions(store_scope, capability_id, from_level, to_level,"
                                " status, proposed_utc) VALUES (?,?,?,?, 'proposed', ?)",
                                (store_scope, capability_id, cur, to, self._clock())).lastrowid
            c.execute("COMMIT")
        finally:
            c.close()
        return {"proposal_id": pid, "store_scope": store_scope, "capability_id": capability_id,
                "from_level": cur, "to_level": to, "status": "proposed"}

    def grant_promotion(self, proposal_id: int, grant: Any) -> dict:
        """Apply a recorded Ed25519-signed USER grant bound to this exact proposal (B19/D10)."""
        p = self.user_verifier.verify_envelope(DOMAIN_USER_GRANT, grant)
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                row = c.execute("SELECT store_scope, capability_id, from_level, to_level, status "
                                "FROM promotions WHERE id=?", (proposal_id,)).fetchone()
                if row is None:
                    raise StoreWriteRejected("unknown proposal")
                store, cap, frm, to, status = row
                bound = {"op": "grant_promotion", "proposal_id": proposal_id, "store_scope": store,
                         "capability_id": cap, "to_level": to}
                if {k: p.get(k) for k in bound} != bound:
                    raise StoreWriteRejected("grant does not match proposal")
                if status != "proposed":
                    raise StoreWriteRejected(f"proposal is {status}")
                lvl = c.execute("SELECT level FROM trust WHERE store_scope=? AND capability_id=?",
                                (store, cap)).fetchone()
                lvl = lvl[0] if lvl else LEVELS[0]
                now = self._clock()
                if lvl != frm:  # demoted/changed since proposal: grant is void
                    c.execute("UPDATE promotions SET status='void', decided_utc=? WHERE id=?", (now, proposal_id))
                    c.execute("COMMIT")
                    raise StoreWriteRejected("proposal void: level changed since proposal")
                self._set_level(c, store, cap, to, "promote", f"grant:{grant['sig'][:16]}")
                c.execute("UPDATE promotions SET status='granted', grant_envelope=?, decided_utc=? "
                          "WHERE id=?", (json.dumps(grant, sort_keys=True), now, proposal_id))
                c.execute("COMMIT")
            except BaseException:
                try:
                    c.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
        finally:
            c.close()
        return {"store_scope": store, "capability_id": cap, "level": to}

    def record_outcome(self, store_scope: str, capability_id: str, outcome: str) -> str:
        """B5: reject/rejected/undo/undone demotes one level, zero user action. Returns the resulting level."""
        if outcome not in VALID_OUTCOMES:
            raise ValueError(f"unknown outcome {outcome!r}; expected one of {VALID_OUTCOMES}")
        if outcome not in DEMOTING_OUTCOMES:
            return self.level(store_scope, capability_id)
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT level FROM trust WHERE store_scope=? AND capability_id=?",
                            (store_scope, capability_id)).fetchone()
            cur = row[0] if row else LEVELS[0]
            new = LEVELS[max(0, LEVELS.index(cur) - 1)]
            if new != cur:
                self._set_level(c, store_scope, capability_id, new, "demote", outcome)
            c.execute("COMMIT")
        finally:
            c.close()
        return new

    def trust_events(self, store_scope: str, capability_id: str) -> list[dict]:
        c = self._conn()
        try:
            rows = c.execute("SELECT kind, from_level, to_level, detail FROM trust_events WHERE "
                             "store_scope=? AND capability_id=? ORDER BY id",
                             (store_scope, capability_id)).fetchall()
        finally:
            c.close()
        return [dict(zip(("kind", "from_level", "to_level", "detail"), r)) for r in rows]

    def authorize(self, store_scope: str, capability_id: str, needed_level: str,
                  artifact_digest: str, admission_id: str) -> dict:
        for field_name, val in (
            ("store_scope", store_scope),
            ("capability_id", capability_id),
            ("artifact_digest", artifact_digest),
            ("admission_id", admission_id),
        ):
            if not isinstance(val, str) or not val.strip() or val.strip() == WILDCARD:
                raise ValueError(f"{field_name} must be a non-empty concrete identifier")
        if needed_level not in LEVELS:
            raise ValueError(f"unknown level {needed_level!r}")
        rev = self.check_revocation(store_scope, capability_id, artifact_digest, admission_id)
        have = self.level(store_scope, capability_id)
        ok = (not rev["revoked"]) and LEVELS.index(have) >= LEVELS.index(needed_level)
        return {"allowed": ok, "level": have, "revocation": rev}


__all__ = [
    "BadSignatureError", "DATA_CLASS_MAX", "DEMOTING_OUTCOMES", "DOMAIN_EPISODE",
    "DOMAIN_STORE_WRITE", "DOMAIN_USER_GRANT", "Ed25519Signer", "Ed25519Verifier",
    "HANDSFREE_LEVEL", "KeyPathRefused", "LEVELS", "NON_DEMOTING_OUTCOMES",
    "StaleWriteError", "StoreWriteRejected", "TrustRegistry", "UnsignedWriteError", "WILDCARD",
    "canonical_bytes", "generate_host_key", "load_host_key", "verify_store_write",
]
