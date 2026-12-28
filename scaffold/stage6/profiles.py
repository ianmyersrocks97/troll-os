"""Rank 1: household profiles, editable preferences/boundaries, fail-closed Guest sandbox."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import check_actor, confine

KINDS = ("adult", "child", "guest")
DATA_CLASSES = ("P0", "P1", "P2", "P3", "P4")  # Coordinator routes clamp to P0..P2 (Harmonia: P0 local-only, never leaves host)
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")

# Structured preference/boundary keys and their validators.
_STRUCT = {
    "reading_level": lambda v: isinstance(v, str) and v in ("easy", "standard", "advanced"),
    "motion_reduced": lambda v: isinstance(v, bool),
    "high_contrast": lambda v: isinstance(v, bool),
    "quiet_hours": lambda v: isinstance(v, str) and bool(_HHMM.match(v)),
    "data_class_max": lambda v: v in DATA_CLASSES,
    "work_start": lambda v: isinstance(v, str) and bool(re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v)),
    "work_end": lambda v: isinstance(v, str) and bool(re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v)),
    "accounts_enabled": lambda v: isinstance(v, bool),
    "allow_remote": lambda v: isinstance(v, bool),
}
_MAX_NOTE = 280
_MAX_NOTES = 50


def _validate_settings(d: dict) -> dict:
    if not isinstance(d, dict):
        raise ValueError("settings must be a dict")
    out = {}
    for k, v in d.items():
        if k == "notes":  # natural-language rules, e.g. "short answers at work"
            if not isinstance(v, list) or len(v) > _MAX_NOTES or not all(
                isinstance(n, str) and 0 < len(n) <= _MAX_NOTE for n in v
            ):
                raise ValueError("notes must be a list of short strings")
            out[k] = list(v)
        elif k in _STRUCT:
            if not _STRUCT[k](v):
                raise ValueError(f"invalid value for {k}: {v!r}")
            out[k] = v
        else:
            raise ValueError(f"unknown setting {k!r}")
    return out


_ENC_PREFIX = "enc:v1:"
_KDF_ITERATIONS = 200_000
_KEY_CHECK_PLAINTEXT = b"hexgenie:profile:keycheck:v1"
_KEY_CHECK_AAD = b"meta:key_check"


def _has_encrypted_rows(db: sqlite3.Connection) -> bool:
    for tbl, col in (("memories", "text"), ("tasks", "title")):
        row = db.execute(f"SELECT 1 FROM {tbl} WHERE {col} LIKE ? LIMIT 1", (_ENC_PREFIX + "%",)).fetchone()
        if row is not None:
            return True
    return False


def _make_key_check(aead: AESGCM) -> str:
    nonce = secrets.token_bytes(12)
    return _ENC_PREFIX + base64.b64encode(nonce + aead.encrypt(nonce, _KEY_CHECK_PLAINTEXT, _KEY_CHECK_AAD)).decode("ascii")


def _verify_key_against_db(db: sqlite3.Connection, aead: AESGCM) -> None:
    row = db.execute("SELECT v FROM meta WHERE k='key_check'").fetchone()
    if row is not None:
        raw = base64.b64decode(row[0][len(_ENC_PREFIX):].encode("ascii"), validate=True)
        try:
            pt = aead.decrypt(raw[:12], raw[12:], _KEY_CHECK_AAD)
        except InvalidTag as exc:
            raise PermissionError("wrong profile passphrase or key") from exc
        if pt != _KEY_CHECK_PLAINTEXT:
            raise PermissionError("wrong profile passphrase or key")
        return
    # Legacy DB without key_check: verify by decrypting one existing enc:v1: row if present.
    for tbl, col, aad_fn in (
        ("memories", "text", lambda pid: pid.encode("utf-8")),
        ("tasks", "title", lambda pid: f"{pid}:task".encode("utf-8")),
    ):
        sample = db.execute(
            f"SELECT profile_id, {col} FROM {tbl} WHERE {col} LIKE ? LIMIT 1",
            (_ENC_PREFIX + "%",),
        ).fetchone()
        if sample is not None:
            raw = base64.b64decode(sample[1][len(_ENC_PREFIX):].encode("ascii"), validate=True)
            try:
                aead.decrypt(raw[:12], raw[12:], aad_fn(sample[0]))
            except InvalidTag as exc:
                raise PermissionError("wrong profile passphrase or key") from exc
            return


def _reencrypt_with_new_key(db: sqlite3.Connection, old_aead: AESGCM, new_aead: AESGCM) -> None:
    def _reenc(aad: bytes, stored: str) -> str:
        if isinstance(stored, str) and stored.startswith(_ENC_PREFIX):
            raw = base64.b64decode(stored[len(_ENC_PREFIX):].encode("ascii"), validate=True)
            pt = old_aead.decrypt(raw[:12], raw[12:], aad)
        else:
            pt = stored.encode("utf-8")
        nonce = secrets.token_bytes(12)
        return _ENC_PREFIX + base64.b64encode(nonce + new_aead.encrypt(nonce, pt, aad)).decode("ascii")

    mem_rows = db.execute("SELECT rowid, profile_id, text FROM memories").fetchall()
    task_rows = db.execute("SELECT rowid, profile_id, title FROM tasks").fetchall()
    with db:
        for rowid, pid, val in mem_rows:
            db.execute("UPDATE memories SET text=? WHERE rowid=?", (_reenc(pid.encode("utf-8"), val), rowid))
        for rowid, pid, val in task_rows:
            db.execute("UPDATE tasks SET title=? WHERE rowid=?", (_reenc(f"{pid}:task".encode("utf-8"), val), rowid))
        db.execute("INSERT OR REPLACE INTO meta VALUES('key_check', ?)", (_make_key_check(new_aead),))


def _derive_passphrase_key(db: sqlite3.Connection, passphrase: str) -> bytes:
    row = db.execute("SELECT v FROM meta WHERE k='kdf_salt'").fetchone()
    if row is not None:
        salt = base64.b64decode(row[0].encode("ascii"), validate=True)
    else:
        salt = secrets.token_bytes(16)
        db.execute("INSERT OR IGNORE INTO meta VALUES('kdf_salt', ?)", (base64.b64encode(salt).decode("ascii"),))
        db.commit()
        salt = base64.b64decode(
            db.execute("SELECT v FROM meta WHERE k='kdf_salt'").fetchone()[0].encode("ascii"),
            validate=True,
        )
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, _KDF_ITERATIONS, dklen=32)


def _save_new_key(key_path, key: bytes) -> None:
    """The key is on the drive, whole, before the database may depend on it. A power cut leaves this file complete or absent,
    never empty: an empty one stopped the whole AI core at every later start. FileExistsError if another process was first."""
    tmp = key_path.with_name(f"profiles.{secrets.token_hex(8)}.keymat")   # still a .keymat, so exports leave it out
    try:
        with open(tmp, "xb") as fh:
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            fh.write(key)
            fh.flush()
            os.fsync(fh.fileno())
        (os.rename if os.name == "nt" else os.link)(tmp, key_path)   # both refuse to replace a key that is already there
    finally:
        tmp.unlink(missing_ok=True)
    if os.name != "nt":
        folder = os.open(key_path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def _load_or_create_key(
    state_dir,
    db: sqlite3.Connection,
    supplied: bytes | None,
    passphrase: str | None,
) -> bytes:
    if supplied is not None:
        if not isinstance(supplied, (bytes, bytearray)) or len(supplied) != 32:
            raise ValueError("encryption_key must be exactly 32 bytes")
        key = bytes(supplied)
        _verify_key_against_db(db, AESGCM(key))
        if db.execute("SELECT 1 FROM meta WHERE k='key_check'").fetchone() is None:
            db.execute("INSERT OR REPLACE INTO meta VALUES('key_check', ?)", (_make_key_check(AESGCM(key)),))
            db.commit()
        return key
    key_path = confine(state_dir, "profiles.keymat")
    if passphrase is not None:
        if not isinstance(passphrase, str) or not passphrase:
            raise ValueError("passphrase must be a non-empty string")
        new_key = _derive_passphrase_key(db, passphrase)
        new_aead = AESGCM(new_key)
        if key_path.exists():
            old_key = key_path.read_bytes()
            if len(old_key) != 32:
                raise ValueError("profiles.keymat must contain exactly 32 bytes")
            old_aead = AESGCM(old_key)
            _verify_key_against_db(db, old_aead)
            _reencrypt_with_new_key(db, old_aead, new_aead)
            key_path.unlink(missing_ok=True)
            return new_key
        _verify_key_against_db(db, new_aead)
        if db.execute("SELECT 1 FROM meta WHERE k='key_check'").fetchone() is None:
            db.execute("INSERT OR REPLACE INTO meta VALUES('key_check', ?)", (_make_key_check(new_aead),))
            db.commit()
        return new_key
    if key_path.exists():
        raw = key_path.read_bytes()
        if len(raw) != 32:
            raise ValueError("profiles.keymat must contain exactly 32 bytes")
        _verify_key_against_db(db, AESGCM(raw))
        if db.execute("SELECT 1 FROM meta WHERE k='key_check'").fetchone() is None:
            db.execute("INSERT OR REPLACE INTO meta VALUES('key_check', ?)", (_make_key_check(AESGCM(raw)),))
            db.commit()
        return raw
    if _has_encrypted_rows(db):
        raise PermissionError("profiles.keymat missing while encrypted rows exist; refusing to generate a new key")
    key = secrets.token_bytes(32)
    try:
        _save_new_key(key_path, key)
    except FileExistsError:
        key = key_path.read_bytes()
        if len(key) != 32:
            raise ValueError("profiles.keymat must contain exactly 32 bytes")
    _verify_key_against_db(db, AESGCM(key))
    if db.execute("SELECT 1 FROM meta WHERE k='key_check'").fetchone() is None:
        db.execute("INSERT OR REPLACE INTO meta VALUES('key_check', ?)", (_make_key_check(AESGCM(key)),))
        db.commit()
    return key


class ProfileManager:
    def __init__(self, state_dir, *, encryption_key: bytes | None = None, passphrase: str | None = None):
        self.db_path = confine(state_dir, "profiles.sqlite")
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS profiles(
              id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
              prefs TEXT NOT NULL, boundaries TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS memories(profile_id TEXT NOT NULL, text TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tasks(profile_id TEXT NOT NULL, title TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            """
        )
        self._db.commit()
        try:
            self._mem_key = _load_or_create_key(state_dir, self._db, encryption_key, passphrase)
            self._aead = AESGCM(self._mem_key)
            self._migrate_plaintext_rows()
        except Exception:
            self._db.close()
            raise
        self._guest = None  # ephemeral, in-memory only; never written to disk

    def close(self):
        self._db.close()

    # ---- guards -------------------------------------------------------
    def _household_guard(self):
        if self._guest is not None:
            raise PermissionError("guest session active: household data is sealed")

    # ---- CRUD ---------------------------------------------------------
    def create_profile(self, name: str, kind: str = "adult", prefs=None, boundaries=None, actor="user",
                       *, bootstrap_legacy_comms: bool = False) -> str:
        check_actor(actor)
        self._household_guard()
        if kind not in ("adult", "child"):
            raise ValueError("household profiles are adult or child; use enter_guest() for guests")
        if not isinstance(name, str) or not 0 < len(name) <= 64:
            raise ValueError("name must be 1..64 chars")
        prefs = _validate_settings(prefs or {})
        boundaries = _validate_settings(boundaries or {})
        if kind == "child":
            boundaries.setdefault("data_class_max", "P1")
            boundaries.setdefault("allow_remote", False)
            prefs.setdefault("reading_level", "easy")
        if bootstrap_legacy_comms and (self.list_profiles() or self._meta("legacy_comms_owner")):
            raise ValueError("legacy communications can only be bound on initial setup")
        pid = "p_" + secrets.token_hex(6)
        self._db.execute(
            "INSERT INTO profiles VALUES(?,?,?,?,?,?)",
            (pid, name, kind, json.dumps(prefs), json.dumps(boundaries), time.time()),
        )
        if bootstrap_legacy_comms:
            # Only the original pre-profiles household can address this vault. Its key, AAD and
            # passphrase remain unchanged. Never infer ownership from a display name or list order.
            self._db.execute("INSERT INTO meta VALUES('legacy_comms_owner',?)", (pid,))
        self._db.commit()
        return pid

    def comms_identity(self, pid: str) -> str:
        self._household_guard()
        return "default" if pid == self._meta("legacy_comms_owner") else pid

    def get_profile(self, profile_id: str) -> dict:
        self._household_guard()
        row = self._db.execute(
            "SELECT id,name,kind,prefs,boundaries FROM profiles WHERE id=?", (profile_id,)
        ).fetchone()
        if not row:
            raise KeyError(profile_id)
        bounds = json.loads(row[4])
        if row[2] == "child":
            bounds.setdefault("data_class_max", "P1")
            bounds.setdefault("allow_remote", False)
        return {"id": row[0], "name": row[1], "kind": row[2],
                "prefs": json.loads(row[3]), "boundaries": bounds}

    def list_profiles(self) -> list:
        self._household_guard()
        return [{"id": r[0], "name": r[1], "kind": r[2]}
                for r in self._db.execute("SELECT id,name,kind FROM profiles ORDER BY created")]

    def _update(self, profile_id, column, changes, actor, remove=()):
        check_actor(actor)
        cur = self.get_profile(profile_id)[column]
        cur.update(_validate_settings(changes or {}))
        for k in remove:
            cur.pop(k, None)
        self._db.execute(f"UPDATE profiles SET {column}=? WHERE id=?", (json.dumps(cur), profile_id))
        self._db.commit()
        return cur

    def update_preferences(self, profile_id, changes=None, actor="user", remove=()):
        return self._update(profile_id, "prefs", changes, actor, remove)

    def update_boundaries(self, profile_id, changes=None, actor="user", remove=()):
        return self._update(profile_id, "boundaries", changes, actor, remove)

    def delete_profile(self, profile_id, actor="user"):
        check_actor(actor)
        self._household_guard()
        for t in ("profiles", "memories", "tasks"):
            col = "id" if t == "profiles" else "profile_id"
            self._db.execute(f"DELETE FROM {t} WHERE {col}=?", (profile_id,))
        if self._meta("active") == profile_id:
            self._db.execute("DELETE FROM meta WHERE k='active'")
        self._db.commit()

    # ---- memories / tasks (owned per profile) -------------------------
    def _encrypt_field(self, aad: str, text: str) -> str:
        nonce = secrets.token_bytes(12)
        ct = self._aead.encrypt(nonce, text.encode("utf-8"), aad.encode("utf-8"))
        return _ENC_PREFIX + base64.b64encode(nonce + ct).decode("ascii")

    def _decrypt_field(self, aad: str, stored: str) -> str:
        if not isinstance(stored, str) or not stored.startswith(_ENC_PREFIX):
            return stored  # legacy plaintext row compatibility
        raw = base64.b64decode(stored[len(_ENC_PREFIX):].encode("ascii"), validate=True)
        if len(raw) < 12 + 16:
            raise ValueError("encrypted profile value is truncated")
        try:
            return self._aead.decrypt(raw[:12], raw[12:], aad.encode("utf-8")).decode("utf-8")
        except InvalidTag as exc:
            raise PermissionError("profile value authentication failed") from exc

    def _encrypt_memory(self, profile_id: str, text: str) -> str:
        return self._encrypt_field(profile_id, text)

    def _decrypt_memory(self, profile_id: str, stored: str) -> str:
        return self._decrypt_field(profile_id, stored)

    def _encrypt_task(self, profile_id: str, title: str) -> str:
        return self._encrypt_field(f"{profile_id}:task", title)

    def _decrypt_task(self, profile_id: str, stored: str) -> str:
        return self._decrypt_field(f"{profile_id}:task", stored)

    def _migrate_plaintext_rows(self) -> None:
        mem_rows = self._db.execute(
            "SELECT rowid, profile_id, text FROM memories WHERE text NOT LIKE ?",
            (_ENC_PREFIX + "%",),
        ).fetchall()
        task_rows = self._db.execute(
            "SELECT rowid, profile_id, title FROM tasks WHERE title NOT LIKE ?",
            (_ENC_PREFIX + "%",),
        ).fetchall()
        if not mem_rows and not task_rows:
            return
        with self._db:
            for rowid, pid, text in mem_rows:
                self._db.execute(
                    "UPDATE memories SET text=? WHERE rowid=?",
                    (self._encrypt_memory(pid, text), rowid),
                )
            for rowid, pid, title in task_rows:
                self._db.execute(
                    "UPDATE tasks SET title=? WHERE rowid=?",
                    (self._encrypt_task(pid, title), rowid),
                )

    def add_memory(self, profile_id, text):
        if self._guest is not None and profile_id == self._guest["id"]:
            self._guest["memories"].append(text)
            return
        self.get_profile(profile_id)
        self._db.execute("INSERT INTO memories VALUES(?,?)", (profile_id, self._encrypt_memory(profile_id, text)))
        self._db.commit()

    def add_task(self, profile_id, title):
        if self._guest is not None and profile_id == self._guest["id"]:
            self._guest["tasks"].append(title)
            return
        self.get_profile(profile_id)
        self._db.execute("INSERT INTO tasks VALUES(?,?)", (profile_id, self._encrypt_task(profile_id, title)))
        self._db.commit()

    def memories(self, profile_id):
        if self._guest is not None and profile_id == self._guest["id"]:
            return list(self._guest["memories"])
        self.get_profile(profile_id)
        return [
            self._decrypt_memory(profile_id, r[0])
            for r in self._db.execute("SELECT text FROM memories WHERE profile_id=?", (profile_id,))
        ]

    def tasks(self, profile_id):
        if self._guest is not None and profile_id == self._guest["id"]:
            return list(self._guest["tasks"])
        self.get_profile(profile_id)
        return [
            self._decrypt_task(profile_id, r[0])
            for r in self._db.execute("SELECT title FROM tasks WHERE profile_id=?", (profile_id,))
        ]

    # ---- active profile -----------------------------------------------
    def _meta(self, k):
        r = self._db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else None

    def switch_active(self, profile_id, actor="user"):
        check_actor(actor)
        self.get_profile(profile_id)  # also refuses while guest is active
        self._db.execute("INSERT OR REPLACE INTO meta VALUES('active',?)", (profile_id,))
        self._db.commit()

    def active_profile(self):
        if self._guest is not None:
            return self.active_context()
        pid = self._meta("active")
        return self.get_profile(pid) if pid else None

    def active_context(self) -> dict:
        """What the assistant may see right now. In guest mode: guest data only."""
        if self._guest is not None:
            g = self._guest
            return {"id": g["id"], "kind": "guest", "prefs": dict(g["prefs"]),
                    "boundaries": dict(g["boundaries"]), "memories": list(g["memories"]),
                    "tasks": list(g["tasks"]), "scratch": dict(g["scratch"])}
        p = self.active_profile()
        if p is None:
            return {}
        return {**p, "memories": self.memories(p["id"]), "tasks": self.tasks(p["id"])}

    # ---- guest sandbox ------------------------------------------------
    @property
    def guest_active(self) -> bool:
        return self._guest is not None

    def enter_guest(self, actor="user") -> str:
        check_actor(actor)
        if self._guest is not None:
            raise RuntimeError("guest session already active")
        gid = "guest_" + secrets.token_hex(6)
        self._guest = {"id": gid, "prefs": {}, "boundaries": {"data_class_max": "P2"},
                       "memories": [], "tasks": [], "scratch": {}}
        return gid

    def guest_scratch_put(self, key: str, value):
        if self._guest is None:
            raise RuntimeError("no guest session")
        self._guest["scratch"][key] = value

    def guest_update_preferences(self, changes, actor="user"):
        check_actor(actor)
        if self._guest is None:
            raise RuntimeError("no guest session")
        changes = _validate_settings(changes)
        if "data_class_max" in changes:
            raise PermissionError("guest data_class_max is fixed at P2")
        if "allow_remote" in changes:
            raise PermissionError("guest allow_remote cannot be changed")
        if changes.get("accounts_enabled") is True:
            raise PermissionError("guest accounts_enabled is fixed at False")
        self._guest["prefs"].update(changes)

    def exit_guest(self, actor="user") -> dict:
        check_actor(actor)
        if self._guest is None:
            raise RuntimeError("no guest session")
        gid = self._guest["id"]
        for v in self._guest.values():
            if isinstance(v, (list, dict)):
                v.clear()
        self._guest = None
        return {"wiped": gid, "guest_active": False}
