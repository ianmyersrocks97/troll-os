"""V4 plain-file preference store for `scaffold/config/preferences.yaml` (B10, B11, X31).

Charter §12 annotations:
- User origin: every edit, undo, guest->owner unlock, and hand-edited reload carries an Ed25519
  signature checked against the user's public key (passed in explicitly). No key, no edit.
- Anti-replay: signatures bind a persisted monotonic `seq` + domain prefix (`hive-pref-edit-v1\\0`,
  `hive-pref-undo-v1\\0`, `hive-pref-unlock-v1\\0`) so edit-then-undo cannot replay old signatures.
- B11: an edit applies only if the whole resulting file validates; otherwise nothing changes.
- DataClass cap: only P0/P1/P2 exist (no P3); preferences may only tighten `max_cloud_data_class`,
  never raise it above the baseline cap.
- Guest isolation: the guest profile never sees the default profile or learned weights, guest edits
  live in memory only (discarded on switching away), and leaving guest back to an owner profile
  requires an explicit signed owner-unlock token.
- Read-only root support: optional writable `state_dir` writes edits, temp files, and `.seq` state
  outside read-only `/usr/lib/hexgenie` on Debian 13.
- CAPABILITY_LEDGER Rank 1: `effective_setting` returns a user-set value over any learned value, always.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Callable, Literal

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator

from .tools_registry import (
    CONFIG_DIR,
    DATA_CLASS_RANK,
    VALID_DATA_CLASSES,
    ConfigError,
    DataClass,
    PolicyGate,
    StopLatch,
    check_policy,
    load_yaml_strict,
    plain_errors,
    sha256,
)

HANDSFREE_LEVEL = "H0"  # settings file; voice surfaces read it, never write it
DATA_CLASS_MAX = "P1"   # personal preferences stay on this machine

DEFAULT_PREFS = CONFIG_DIR / "preferences.yaml"
GUEST = "guest"
DEFAULTS: dict[str, Any] = {
    "formatting": "markdown",
    "brevity": "normal",
    "transcript_visible": True,
    "reduced_motion": False,
    "quiet_hours": None,
    "routing.prefer_local": True,
    "routing.max_cloud_data_class": "P0",
    "routing.model_preference": None,
}
Hook = Callable[[dict, dict], "str | None"]

_EDIT_DOMAIN = b"hive-pref-edit-v1\x00"
_UNDO_DOMAIN = b"hive-pref-undo-v1\x00"
_UNLOCK_DOMAIN = b"hive-pref-unlock-v1\x00"
_FILE_DOMAIN = b"hive-pref-file-v1\x00"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuietHours(_Strict):
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Routing(_Strict):
    prefer_local: StrictBool | None = None
    max_cloud_data_class: DataClass | None = None
    model_preference: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:/-]{1,64}$")


class Profile(_Strict):
    formatting: Literal["markdown", "plain"] | None = None
    brevity: Literal["short", "normal", "detailed"] | None = None
    transcript_visible: StrictBool | None = None
    reduced_motion: StrictBool | None = None
    quiet_hours: QuietHours | None = None
    routing: Routing | None = None


class PrefsFile(_Strict):
    version: Literal[1]
    metadata: dict[str, str] = Field(default_factory=dict)
    active_profile: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    profiles: dict[str, Profile]

    @model_validator(mode="after")
    def _profiles(self) -> "PrefsFile":
        if "default" not in self.profiles or GUEST not in self.profiles:
            raise ValueError("profiles must include 'default' and 'guest'")
        if self.active_profile not in self.profiles:
            raise ValueError(f"active_profile '{self.active_profile}' is not one of the profiles")
        if self.active_profile == GUEST:
            raise ValueError("the guest profile can't be the start-up profile")
        return self


def parse_prefs(raw: bytes, label: str = "preferences.yaml") -> tuple[PrefsFile, dict]:
    data = load_yaml_strict(raw, label)
    try:
        return PrefsFile.model_validate(data), data
    except ValidationError as e:
        raise ConfigError(plain_errors(label, e)) from None


# ---- signing helpers (the private key stays with the user, outside this store) --------------------
def _edit_payload(profile: str, changes: dict, base: str, seq: int) -> bytes:
    return _EDIT_DOMAIN + json.dumps(
        {"op": "edit", "profile": profile, "changes": changes, "base": base, "seq": seq},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def _undo_payload(base: str, seq: int) -> bytes:
    return _UNDO_DOMAIN + json.dumps(
        {"op": "undo", "base": base, "seq": seq},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def _unlock_payload(target_profile: str, base: str, seq: int) -> bytes:
    return _UNLOCK_DOMAIN + json.dumps(
        {"op": "unlock", "to": target_profile, "base": base, "seq": seq},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def sign_edit(key: Ed25519PrivateKey, profile: str, changes: dict, base_revision: str, seq: int = 0) -> bytes:
    return key.sign(_edit_payload(profile, changes, base_revision, seq))


def sign_undo(key: Ed25519PrivateKey, base_revision: str, seq: int = 0) -> bytes:
    return key.sign(_undo_payload(base_revision, seq))


def sign_unlock(key: Ed25519PrivateKey, target_profile: str, base_revision: str, seq: int = 0) -> bytes:
    """Sign an owner unlock token allowing a switch out of the guest profile."""
    return key.sign(_unlock_payload(target_profile, base_revision, seq))


def sign_file(key: Ed25519PrivateKey, raw: bytes) -> bytes:
    """For hand edits: write the hex of this next to the file as preferences.yaml.sig."""
    return key.sign(_FILE_DOMAIN + raw)


def _merge(base: dict, changes: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in changes.items():
        if v is None:
            out.pop(k, None)              # None = "unset": the learned value or default applies again
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _lookup(d: dict | None, key: str) -> tuple[bool, Any]:
    cur: Any = d or {}
    for part in key.split("."):
        if not isinstance(cur, dict) or cur.get(part) is None:
            return False, None
        cur = cur[part]
    return True, cur


class PreferencesStore:
    def __init__(
        self,
        path: str | Path = DEFAULT_PREFS,
        *,
        public_key: Ed25519PublicKey | None,
        hooks: list[Hook] | None = None,
        state_dir: str | Path | None = None,
        baseline_max_cloud_data_class: DataClass | None = None,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
    ):
        if not isinstance(public_key, Ed25519PublicKey):
            raise ConfigError("a user Ed25519 public key is required; edits are never accepted unsigned")
        if baseline_max_cloud_data_class is not None and baseline_max_cloud_data_class not in VALID_DATA_CLASSES:
            raise ConfigError(f"baseline_max_cloud_data_class must be one of {VALID_DATA_CLASSES}")

        self.path = Path(path)
        if state_dir is not None:
            self.state_dir = Path(state_dir)
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self.write_path = self.state_dir / self.path.name
            self._seq_path = self.state_dir / (self.path.name + ".seq")
        else:
            self.state_dir = self.path.parent
            self.write_path = self.path
            self._seq_path = self.path.with_name(self.path.name + ".seq")

        self.public_key = public_key
        self.hooks = list(hooks or [])
        self.policy_gate = policy_gate
        self.is_stopped = is_stopped

        # Always read baseline caps from the seed/baseline file so writable state can never raise them.
        baseline_raw = self.path.read_bytes()
        baseline_file, baseline_doc = parse_prefs(baseline_raw, self.path.name)
        self._explicit_baseline_cap = baseline_max_cloud_data_class
        self._baseline_caps: dict[str, str] = {}
        for pname, prof in baseline_file.profiles.items():
            file_cap = (prof.routing.max_cloud_data_class if prof.routing else None) or DEFAULTS["routing.max_cloud_data_class"]
            if baseline_max_cloud_data_class is not None:
                self._baseline_caps[pname] = baseline_max_cloud_data_class
            else:
                self._baseline_caps[pname] = file_cap

        if self.write_path != self.path and self.write_path.exists():
            raw = self.write_path.read_bytes()
            self._file, self._doc = parse_prefs(raw, self.write_path.name)
            self._enforce_file_caps(self._file, self.write_path.name)
        else:
            raw = baseline_raw
            self._file, self._doc = baseline_file, baseline_doc
            self._enforce_file_caps(self._file, self.path.name)

        self._raw, self.revision = raw, sha256(raw)
        self._snapshot: bytes | None = None
        self.seq = self._load_seq()
        self.profile = self._file.active_profile
        self._guest_overlay: dict = {}
        self.warnings: list[str] = []

    # ---- monotonic seq persistence -------------------------------------------------------------
    def _load_seq(self) -> int:
        if not self._seq_path.exists():
            return 0
        try:
            val = int(self._seq_path.read_text("ascii").strip())
        except (OSError, ValueError):
            raise ConfigError(f"{self._seq_path.name} is corrupted") from None
        if val < 0:
            raise ConfigError(f"{self._seq_path.name} has a negative sequence number")
        return val

    def _persist_seq(self) -> None:
        tmp = self._seq_path.with_name(self._seq_path.name + ".tmp")
        tmp.write_text(f"{self.seq}\n", encoding="ascii")
        os.replace(tmp, self._seq_path)

    def _advance_seq(self, *, persist: bool = True) -> None:
        self.seq += 1
        if persist:
            self._persist_seq()

    # ---- baseline data-class cap ---------------------------------------------------------------
    def _baseline_cap(self, profile: str) -> str:
        if profile in self._baseline_caps:
            return self._baseline_caps[profile]
        return self._explicit_baseline_cap or DEFAULTS["routing.max_cloud_data_class"]

    def _check_cloud_cap(self, profile: str, value: str | None, label: str) -> None:
        if value is None:
            return
        cap = self._baseline_cap(profile)
        if DATA_CLASS_RANK[value] > DATA_CLASS_RANK[cap]:
            raise ConfigError(
                f"{label} was not applied, the previous settings are still active. "
                f"routing.max_cloud_data_class can only tighten, never raise above the baseline cap '{cap}'"
            )

    def _enforce_file_caps(self, prefs_file: PrefsFile, label: str) -> None:
        for pname, prof in prefs_file.profiles.items():
            val = prof.routing.max_cloud_data_class if prof.routing else None
            self._check_cloud_cap(pname, val, label)

    # ---- profiles ------------------------------------------------------------------------------
    def switch(self, profile: str, *, unlock_signature: bytes | None = None) -> str:
        allowed, policy_why = check_policy(
            "prefs.switch",
            {
                "from_profile": self.profile,
                "to_profile": profile,
                "risk_tier": 1,
                "data_class_max": "P1",
                "reversible": True,
                "targets": [profile],
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            raise ConfigError(policy_why)
        if profile not in self._file.profiles:
            raise ConfigError(f"there is no profile called '{profile}'")
        if self.profile == GUEST and profile != GUEST:
            if not isinstance(unlock_signature, bytes):
                raise ConfigError("leaving the guest profile requires a signed owner unlock token")
            try:
                self.public_key.verify(unlock_signature, _unlock_payload(profile, self.revision, self.seq))
            except InvalidSignature:
                raise ConfigError("the owner unlock token is invalid, so the guest profile remains active") from None
            self._advance_seq(persist=True)
        self._guest_overlay = {}          # entering or leaving guest always starts clean
        self.profile = profile
        return profile

    def _profile_doc(self, profile: str) -> dict:
        base = self._doc["profiles"].get(profile) or {}
        return _merge(base, self._guest_overlay) if profile == GUEST else base

    def effective_setting(self, key: str, learned_value: Any = None, *, with_source: bool = False) -> Any:
        """User value > learned value > default. Guests never receive learned values."""
        if key not in DEFAULTS:
            raise ConfigError(f"'{key}' is not a known setting")
        found, value = _lookup(self._profile_doc(self.profile), key)
        if found:
            src = "user"
        elif learned_value is not None and self.profile != GUEST:
            src, value = "learned", learned_value
        else:
            src, value = "default", DEFAULTS[key]
        if key == "routing.max_cloud_data_class":
            cap = self._baseline_cap(self.profile)
            if value not in DATA_CLASS_RANK or DATA_CLASS_RANK[value] > DATA_CLASS_RANK[cap]:
                value = cap
        return (value, src) if with_source else value

    def effective(self) -> dict:
        return {k: self.effective_setting(k) for k in DEFAULTS}

    # ---- edits ---------------------------------------------------------------------------------
    def _verify(self, payload: bytes, signature: bytes | None) -> None:
        if not isinstance(signature, bytes):
            raise ConfigError("this change is not signed by you, so it was not applied")
        try:
            self.public_key.verify(signature, payload)
        except InvalidSignature:
            raise ConfigError("this change's signature is not yours, so it was not applied") from None

    def _write(self, raw: bytes) -> None:
        tmp = self.write_path.with_name(self.write_path.name + ".tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, self.write_path)

    def _run_hooks(self, before: dict) -> list[str]:
        after, found = self.effective(), []
        for hook in self.hooks:
            try:
                msg = hook(before, after)
            except Exception as e:  # noqa: BLE001 - a broken check must never block the user
                msg = f"a regression check could not run ({type(e).__name__})"
            if msg:
                found.append(str(msg))
        self.warnings.extend(found)
        return found

    def edit(self, profile: str, changes: dict, signature: bytes | None) -> dict:
        """Apply a signed change to one profile. Returns {'applied', 'revision', 'seq', 'warnings', 'saved'}."""
        allowed, policy_why = check_policy(
            "prefs.edit",
            {
                "profile": profile,
                "risk_tier": 1,
                "data_class_max": "P1",
                "reversible": True,
                "targets": [str(self.write_path)],
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            raise ConfigError(policy_why)
        self._verify(_edit_payload(profile, changes, self.revision, self.seq), signature)
        if profile not in self._file.profiles:
            raise ConfigError(f"there is no profile called '{profile}'")
        before = self.effective()
        if profile == GUEST:
            overlay = _merge(self._guest_overlay, changes)
            try:
                validated = Profile.model_validate(_merge(self._doc["profiles"].get(GUEST) or {}, overlay))
            except ValidationError as e:
                raise ConfigError(plain_errors("guest settings", e)) from None
            val = validated.routing.max_cloud_data_class if validated.routing else None
            self._check_cloud_cap(GUEST, val, "guest settings")
            self._guest_overlay = overlay   # memory only: a guest leaves no trace on disk
            self._advance_seq(persist=False)
            return {"applied": True, "revision": self.revision, "seq": self.seq,
                    "warnings": self._run_hooks(before), "saved": False}

        doc = copy.deepcopy(self._doc)
        doc["profiles"][profile] = _merge(doc["profiles"].get(profile) or {}, changes)

        raw = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode()
        new_file, new_doc = parse_prefs(raw, self.write_path.name)   # raises; nothing changed yet
        self._enforce_file_caps(new_file, self.write_path.name)
        self._write(raw)
        self._snapshot = self._raw
        self._file, self._doc, self._raw, self.revision = new_file, new_doc, raw, sha256(raw)
        self._advance_seq(persist=True)
        return {"applied": True, "revision": self.revision, "seq": self.seq,
                "warnings": self._run_hooks(before), "saved": True}

    def undo(self, signature: bytes | None) -> str:
        allowed, policy_why = check_policy(
            "prefs.undo",
            {
                "risk_tier": 1,
                "data_class_max": "P1",
                "reversible": True,
                "targets": [str(self.write_path)],
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            raise ConfigError(policy_why)
        self._verify(_undo_payload(self.revision, self.seq), signature)
        if self._snapshot is None:
            raise ConfigError("there is nothing to undo")
        raw = self._snapshot
        new_file, new_doc = parse_prefs(raw, self.write_path.name)
        self._enforce_file_caps(new_file, self.write_path.name)
        self._write(raw)
        self._file, self._doc = new_file, new_doc
        self._raw, self.revision, self._snapshot = raw, sha256(raw), None
        self._advance_seq(persist=True)
        if self.profile not in self._file.profiles:
            self.profile = self._file.active_profile
        return self.revision

    def reload(self) -> tuple[bool, str]:
        """Pick up a hand edit. It needs preferences.yaml.sig (hex of sign_file); otherwise it is refused."""
        active_path = self.write_path if self.write_path.exists() else self.path
        allowed, policy_why = check_policy(
            "prefs.reload",
            {
                "risk_tier": 1,
                "data_class_max": "P1",
                "reversible": True,
                "targets": [str(active_path)],
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            return False, policy_why
        try:
            raw = active_path.read_bytes()
        except OSError:
            return False, f"{active_path.name} could not be read"
        if sha256(raw) == self.revision:
            return True, "no change"
        sig_path = active_path.with_name(active_path.name + ".sig")
        try:
            sig = bytes.fromhex(sig_path.read_text("ascii").strip())
            self._verify(_FILE_DOMAIN + raw, sig)
            new_file, new_doc = parse_prefs(raw, active_path.name)
            self._enforce_file_caps(new_file, active_path.name)
        except (OSError, ValueError) as e:
            msg = str(e) if isinstance(e, ConfigError) else f"the hand edit has no valid {sig_path.name}, so it was not applied"
            return False, msg
        before = self.effective()
        self._snapshot = self._raw
        self._file, self._doc, self._raw, self.revision = new_file, new_doc, raw, sha256(raw)
        self._advance_seq(persist=True)
        if self.profile not in self._file.profiles:
            self.profile = self._file.active_profile
        warnings = self._run_hooks(before)
        return True, f"applied revision {self.revision[:12]}" + (f" with {len(warnings)} warning(s)" if warnings else "")
