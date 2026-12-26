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


def _has_encrypted_rows(db: sqlite3.Connection) -> bool:
    for tbl, col in (("memories", "text"), ("tasks", "title")):
        row = db.execute(f"SELECT 1 FROM {tbl} WHERE {col} LIKE ? LIMIT 1", (_ENC_PREFIX + "%",)).fetchone()
        if row is not None:
            return True
    return False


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


def _load_or_create_key(
    state_dir,
    db: sqlite3.Connection,
    supplied: bytes | None,
    passphrase: str | None,
) -> bytes:
    if supplied is not None:
        if not isinstance(supplied, (bytes, bytearray)) or len(supplied) != 32:
            raise ValueError("encryption_key must be exactly 32 bytes")
        return bytes(supplied)
    if passphrase is not None:
        if not isinstance(passphrase, str) or not passphrase:
            raise ValueError("passphrase must be a non-empty string")
        return _derive_passphrase_key(db, passphrase)
    key_path = confine(state_dir, "profiles.keymat")
    if key_path.exists():
        raw = key_path.read_bytes()
        if len(raw) != 32:
            raise ValueError("profiles.keymat must contain exactly 32 bytes")
        return raw
    if _has_encrypted_rows(db):
        raise PermissionError("profiles.keymat missing while encrypted rows exist; refusing to generate a new key")
    key = secrets.token_bytes(32)
    try:
        with open(key_path, "xb") as fh:
            fh.write(key)
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        return key
    except FileExistsError:
        raw = key_path.read_bytes()
        if len(raw) != 32:
            raise ValueError("profiles.keymat must contain exactly 32 bytes")
        return raw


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
