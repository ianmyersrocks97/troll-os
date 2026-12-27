"""Harmonia Membrane: Proposal validation, somatic interruption gating, provenance, and overrides.

Enforces Charter M1 (one door: Proposals only), M3 (hive cannot edit membrane),
M4 (stop always works with zero model in path), M5 (manual lock is absolute),
M7 (no pull-back mechanics: streaks, countdowns, scarcity, loss framing),
1A (finite containers & intent anchors), 2B (somatic interruption budgets),
3A (local SQLite & Markdown state), 5A (inspectable provenance), and 5B
(immediate recalibration via spoken/typed overrides).

Focus 4 Lane 1 (Charter Steps H3/H4/H5, HV4-05) adds: rotation sync into control_state and
rotation-gated delivery (HV4-05: CONSOLIDATING/DORMANT/OVERRIDE deliver critical only, the rest
batched; hive background work always allowed, Charter §2.1), quiet mode / later / wind down
closed-grammar overrides (Charter §3.3, 2B, 1B), a bounded morning digest (2B, 1A), "What was I
doing?" readback (1A, Step H3) and bounded proposal listing (1A). Pure deterministic Python; no
model, network or cloud SDK imports.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .egress import VALID_DATA_CLASSES
from .schema import init_vault_db_with_key, local_now_iso, open_isolated_db_connection
from .state_engine import rotation_for_state

# H3: every core-loop method here (stop, why, overrides, intent readback, digest, wind down) needs zero
# device contact and no network; the Wyoming voice bus that speaks them is the separate H2 voice lane.
HANDSFREE_LEVEL = "H3"

VALID_MODES = frozenset({"deep_focus", "light_work", "transition", "fatigued", "wind_down", "rest", "away"})
VALID_SOLAR_PHASES = frozenset({"morning", "day", "evening", "night"})
VALID_KINDS = frozenset({"speak", "show", "act_env", "ask_approval", "nudge", "digest_item"})
VALID_INTERRUPTIONS = frozenset({"critical", "timely", "batch", "digest"})
VALID_RISK_TIERS = frozenset({0, 1, 2, 3})
VALID_OVERRIDES = frozenset({
    "stop", "not_now", "too_much", "manual_mode", "auto_mode", "undo",
    "go_quiet", "speak_again", "later", "wind_down",  # Charter §3.3 (2B, 1B)
})
VALID_OUTCOMES = frozenset({"done", "paused", "abandoned"})

# M7: Pull-back mechanics are permanently prohibited.
_PULLBACK_RE = re.compile(
    r"\b("
    r"streak|keep your streak|don't lose|dont lose|countdown|expires? in|"
    r"last chance|limited time|hurry|you'?re missing out|missing out|"
    r"scarcity|only \d+ left|come back now"
    r")\b",
    re.IGNORECASE,
)

_HIGH_STRESS_THRESHOLD = 0.75
_TOO_MUCH_STEP = 0.5
_DEFAULT_RULE_THRESHOLD = 0.5
_ALLOWED_MEMBRANE_ACTORS = frozenset({"user", "harmonia"})
OWNER_CRITICAL_RULES: frozenset[str] = frozenset({"safety.emergency", "safety.stop", "system.emergency"})
# Settings live as reserved rule_weight rows so encrypted SQLCipher vaults need no schema migration.
SETTING_PREFIX = "__setting__."
QUIET_MODE_RULE = SETTING_PREFIX + "quiet_mode"  # threshold 1.0 = quiet, 0.0 = speak
_LIST_LIMIT_MAX = 200


def derive_rank(scaffolding_rows: Any) -> dict[str, str]:
    """HV4-08: rank label from scaffolding_level rows. Returns the label only, never a counter or streak.

    Rows are mappings with a `level` (0 guide | 1 remind | 2 check in | 3 graduated).
    """
    levels = [int(r["level"]) for r in scaffolding_rows]
    graduated = sum(1 for lv in levels if lv >= 3)
    if not levels:
        rank = "Initiate"
    elif graduated == len(levels):
        rank = "Master"
    elif graduated * 2 >= len(levels):
        rank = "Journeyman"
    elif graduated or any(lv >= 1 for lv in levels):
        rank = "Apprentice"
    else:
        rank = "Initiate"
    return {"rank": rank}


def _word_count(text: str) -> int:
    return len([w for w in text.strip().split() if w])


def _scan_pullback(obj: Any) -> str | None:
    if isinstance(obj, str):
        m = _PULLBACK_RE.search(obj)
        return m.group(0) if m else None
    if isinstance(obj, dict):
        for v in obj.values():
            hit = _scan_pullback(v)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _scan_pullback(v)
            if hit:
                return hit
    return None


def validate_proposal(raw: Any) -> dict[str, Any]:
    """Validate Charter §5.3 Proposal contract and reject M7 pull-back patterns."""
    if not isinstance(raw, dict):
        raise ValueError("M1: Proposal must be a JSON object")

    required = ("id", "source", "kind", "interruption_class", "risk_tier", "data_class", "payload", "provenance", "overrides")
    for field in required:
        if field not in raw:
            raise ValueError(f"M1: Proposal missing required field {field!r}")

    pid = raw["id"]
    if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,96}", pid):
        raise ValueError("M1: Proposal id must be 1-96 safe characters")

    source = raw["source"]
    if not isinstance(source, str) or not (source in ("hive", "harmonia") or re.fullmatch(r"tool:[A-Za-z0-9._-]{1,64}", source)):
        raise ValueError("M1: Proposal source must be 'hive', 'harmonia', or 'tool:<id>'")

    kind = raw["kind"]
    if kind not in VALID_KINDS:
        raise ValueError(f"M1: invalid Proposal kind {kind!r}")

    interruption_class = raw["interruption_class"]
    if interruption_class not in VALID_INTERRUPTIONS:
        raise ValueError(f"2B: invalid interruption_class {interruption_class!r}")

    risk_tier = raw["risk_tier"]
    if type(risk_tier) is not int or risk_tier not in VALID_RISK_TIERS:
        raise ValueError(f"3.4: invalid risk_tier {risk_tier!r}")

    data_class = raw["data_class"]
    if data_class not in VALID_DATA_CLASSES:
        raise ValueError(f"5.1: invalid data_class {data_class!r}")

    payload = raw["payload"]
    if not isinstance(payload, dict) or not payload:
        raise ValueError("M1: Proposal payload must be a non-empty object")

    provenance = raw["provenance"]
    if not isinstance(provenance, dict):
        raise ValueError("5A: Proposal provenance must be an object")
    rule_id = provenance.get("rule_id")
    why_plain = provenance.get("why_plain")
    signals = provenance.get("signals")
    if not isinstance(rule_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", rule_id):
        raise ValueError("5A: provenance.rule_id is required")
    if rule_id.startswith(SETTING_PREFIX):
        raise ValueError("M3: reserved settings rule_id may not appear in a Proposal")
    if not isinstance(why_plain, str) or not why_plain.strip():
        raise ValueError("5A: provenance.why_plain is required")
    if _word_count(why_plain) > 25:
        raise ValueError("5A: provenance.why_plain must be 25 words or fewer")
    if not isinstance(signals, list):
        raise ValueError("5A: provenance.signals must be a list")

    overrides = raw["overrides"]
    if not isinstance(overrides, list) or not all(isinstance(o, str) and o for o in overrides):
        raise ValueError("5B: Proposal overrides must be a list of strings")

    pullback_hit = _scan_pullback({"payload": payload, "why_plain": why_plain})
    if pullback_hit:
        raise ValueError(f"M7: pull-back mechanic {pullback_hit!r} is forbidden")

    out = {
        "id": pid,
        "source": source,
        "kind": kind,
        "interruption_class": interruption_class,
        "risk_tier": risk_tier,
        "data_class": data_class,
        "payload": payload,
        "provenance": {
            "rule_id": rule_id,
            "why_plain": why_plain.strip(),
            "signals": signals,
        },
        "overrides": list(overrides),
    }
    if "signal_score" in raw:
        score = raw["signal_score"]
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise ValueError("5B: signal_score must be numeric")
        val = float(score)
        if not math.isfinite(val) or not (0.0 <= val <= 1.0):
            raise ValueError("5B: signal_score must be finite and within [0.0, 1.0]")
        out["signal_score"] = val
    return out


class Membrane:
    """Interface gate separating HIVE proposals from human modalities (M1-M7, 1A-5B)."""

    def __init__(
        self,
        db_path: str | Path,
        notes_dir: str | Path | None = None,
        *,
        critical_rules: frozenset[str] | None = None,
        passphrase: str | None = None,
        recovery_code: str | None = None,
    ):
        self.db_path = Path(db_path)
        self.notes_dir = Path(notes_dir) if notes_dir is not None else self.db_path.parent / "notes"
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        self._intent_scope: str | None = None
        self._check_intent: Callable[[], None] = lambda: None
        self.critical_rules: frozenset[str] = critical_rules if critical_rules is not None else OWNER_CRITICAL_RULES
        # HV4-01: with a passphrase/recovery code (or an existing vault) the DB is SQLCipher-encrypted
        # and Markdown notes are AES-GCM `.md.enc` files; otherwise legacy plaintext behaviour.
        self._conn_lock = threading.RLock()
        self._stop_writer = threading.local()
        self.conn, self._notes_key, self._db_key_hex = init_vault_db_with_key(
            self.db_path, passphrase, recovery_code
        )
        self.encrypted: bool = self._notes_key is not None

    def close(self) -> None:
        self.conn.close()

    def for_intents(self, profile: str, check: Callable[[], None] | None = None) -> None:
        """Bind this connection once. A bare connection sees only unassigned legacy anchors."""
        if self._intent_scope is not None or not isinstance(profile, str) or not profile.strip() or profile in (
                "__guest__", "default"):
            raise PermissionError("An active local profile is required.")
        scope = hashlib.sha256(("harmonia-intent-v1\0" + profile).encode()).hexdigest()
        self._intent_scope = scope
        if check is not None:
            self._check_intent = check
        self.notes_dir = self.notes_dir / ("session-" + scope[:32])

    @staticmethod
    def _real_folder(folder: Path):
        if folder.resolve() != folder.absolute() or folder.is_symlink():
            raise PermissionError("A private note folder is unavailable.")

    def _private_note(self, path: Path, *, create: bool = False):
        if self._intent_scope is None:
            return
        self._real_folder(self.notes_dir)
        if path.parent != self.notes_dir or path.is_symlink() or path.exists() and (
                not path.is_file() or path.stat().st_nlink != 1):
            raise PermissionError("A private note is unavailable.")
        if create:
            self.notes_dir.mkdir(mode=0o700, exist_ok=True)
            self._real_folder(self.notes_dir)

    # --- HV4-01 encrypted notes -------------------------------------------------------------
    def _write_note(self, path: Path, text: str) -> None:
        self._private_note(path, create=True)
        if self._notes_key is None:
            path.write_text(text, encoding="utf-8")
            return
        nonce = secrets.token_bytes(12)
        path.write_bytes(nonce + AESGCM(self._notes_key).encrypt(nonce, text.encode("utf-8"), path.name.encode()))

    def read_note(self, path: str | Path) -> str:
        p = Path(path)
        self._private_note(p)
        if p.suffix != ".enc":
            return p.read_text(encoding="utf-8")
        if self._notes_key is None:
            raise PermissionError("HV4-01: encrypted note requires an unlocked vault")
        raw = p.read_bytes()
        if len(raw) < 12 + 16:
            raise PermissionError("HV4-01: encrypted note is truncated or invalid")
        try:
            return AESGCM(self._notes_key).decrypt(raw[:12], raw[12:], p.name.encode()).decode("utf-8")
        except InvalidTag as exc:
            raise PermissionError("HV4-01: encrypted note authentication failed") from exc

    def export_notes(self) -> dict[str, str]:
        """Return {plain_filename: text} for every note on disk (decrypted when encrypted)."""
        out: dict[str, str] = {}
        if not self.notes_dir.exists():
            return out
        self._real_folder(self.notes_dir)
        folders = [self.notes_dir]
        if self._intent_scope is None:
            # Graceful Exit is an explicit whole-vault operation. Only these
            # namespaced note folders belong to it, never arbitrary subtrees.
            folders += sorted(p for p in self.notes_dir.iterdir() if re.fullmatch(r"session-[a-f0-9]{32}", p.name))
        for folder in folders:
            self._real_folder(folder)
            for p in sorted(folder.iterdir()):
                if p.suffix not in (".enc", ".md"):
                    continue
                name = p.name[:-4] if p.suffix == ".enc" else p.name
                if name in out or p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1:
                    raise PermissionError("Cannot export a linked or ambiguous note.")
                out[name] = self.read_note(p)
        return out

    # --- HV4-04/11 control state ------------------------------------------------------------
    def control_state(self) -> dict[str, Any]:
        with self._conn_lock:
            row = dict(self.conn.execute("SELECT * FROM control_state ORDER BY id DESC LIMIT 1").fetchone())
            return {
                "rotation": row["rotation"],
                "manual_lock": bool(self.biological_state().get("manual_lock", row["manual_lock"])),
                "stop_latched": bool(row["stop_latched"]),
                "offline_switch": bool(row["offline_switch"]),
                "generation": int(row["generation"]),
            }

    def _write_control(self, *, bump_generation: bool = False,
                       validate_release: Callable[[bool, int], None] | None = None, **changes: Any) -> dict[str, Any]:
        """Atomically read-modify-write control_state inside BEGIN IMMEDIATE (prevents lost STOP updates, B3-1)."""
        with self._conn_lock:
            prev_iso = self.conn.isolation_level
            managed_tx = not self.conn.in_transaction
            if validate_release is not None and not managed_tx:
                raise RuntimeError("Offline release requires its own control transaction")
            if managed_tx:
                self.conn.isolation_level = None
                self.conn.execute("BEGIN IMMEDIATE")
            try:
                row = dict(self.conn.execute("SELECT * FROM control_state ORDER BY id DESC LIMIT 1").fetchone())
                bio_row = self.conn.execute("SELECT manual_lock FROM biological_state ORDER BY id DESC LIMIT 1").fetchone()
                read_gen = int(row["generation"])
                cur: dict[str, Any] = {
                    "rotation": row["rotation"],
                    "manual_lock": bool(bio_row["manual_lock"]) if bio_row is not None else bool(row["manual_lock"]),
                    "stop_latched": bool(row["stop_latched"]),
                    "offline_switch": bool(row["offline_switch"]),
                    "generation": read_gen,
                }
                # Carry forward in-transaction stop_latched unless explicitly changed by caller (never clobber STOP).
                for k, v in changes.items():
                    if k != "generation":
                        cur[k] = v
                if bump_generation:
                    cur["generation"] = read_gen + 1
                elif "generation" in changes:
                    cur["generation"] = max(read_gen, int(changes["generation"]))

                self.conn.execute(
                    "INSERT INTO control_state (ts, rotation, manual_lock, stop_latched, offline_switch, generation) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        local_now_iso(),
                        cur["rotation"],
                        int(cur["manual_lock"]),
                        int(cur["stop_latched"]),
                        int(cur["offline_switch"]),
                        int(cur["generation"]),
                    ),
                )
                if validate_release is not None:
                    # The row is private until COMMIT. Reject a stale user action while
                    # the same writer transaction still serializes the isolated Stop latch.
                    validate_release(cur["stop_latched"], read_gen)
                if managed_tx:
                    self.conn.execute("COMMIT")
            except BaseException:
                if managed_tx:
                    try:
                        self.conn.execute("ROLLBACK")
                    except Exception:
                        pass
                raise
            finally:
                if managed_tx:
                    self.conn.isolation_level = prev_iso
            return self.control_state()

    def set_offline_switch(self, enabled: bool, actor: str = "user", *,
                           validate_release: Callable[[bool, int], None] | None = None) -> dict[str, Any]:
        """HV4-11. A coordinator release can be vetoed at commit by a no-I/O latch check."""
        self._require_non_hive_actor(actor)
        return self._write_control(offline_switch=bool(enabled),
                                   validate_release=None if enabled else validate_release)

    def clear_stop(self, actor: str = "user", *,
                   validate_release: Callable[[bool, int], None] | None = None) -> dict[str, Any]:
        self._require_non_hive_actor(actor)
        return self._write_control(stop_latched=False, validate_release=validate_release)

    @contextmanager
    def prepare_isolated_stop(self, *, busy_timeout_ms: int):
        """Open and unlock a one-use WAL writer on the watcher thread before it is armed.

        Hold no transaction or cached control state. The latch consumes this connection
        once, even on failure. Retries and callers on other threads open their own.
        """
        if hasattr(self._stop_writer, "ready"):
            raise RuntimeError("STOP writer already prepared")
        conn = open_isolated_db_connection(self.db_path, self._db_key_hex, busy_timeout_ms=busy_timeout_ms)
        try:
            conn.execute("SELECT 1 FROM control_state LIMIT 1").fetchone()
        except BaseException:
            conn.close()
            raise
        self._stop_writer.ready = (busy_timeout_ms, conn)
        try:
            yield
        finally:
            if hasattr(self._stop_writer, "ready"):
                del self._stop_writer.ready
                conn.close()

    def latch_stop_isolated(self, *, actor: str = "user", busy_timeout_ms: int = 150) -> dict[str, Any]:
        """Atomically latch global STOP on a dedicated WAL connection (never sharing ``self.conn``'s transaction).

        Safe to call from an isolated watcher thread (e.g. ``PilotAbortWatcher``) for both plaintext
        SQLite and encrypted SQLCipher vaults: concurrent uncommitted main-thread transactions cannot
        be accidentally committed by STOP, nor can a main-thread rollback revert STOP (BR2-1 / B3-1).
        Uses a short ``busy_timeout_ms`` (default 150 ms) so local fallback halts are never delayed (I3-1).
        """
        self._require_non_hive_actor(actor)
        prepared = getattr(self._stop_writer, "ready", None)
        if prepared is not None and prepared[0] == busy_timeout_ms:
            del self._stop_writer.ready
            conn = prepared[1]
        else:
            conn = open_isolated_db_connection(self.db_path, self._db_key_hex, busy_timeout_ms=busy_timeout_ms)
        try:
            conn.isolation_level = None  # explicit BEGIN IMMEDIATE / COMMIT / ROLLBACK
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = dict(conn.execute("SELECT * FROM control_state ORDER BY id DESC LIMIT 1").fetchone())
                bio_row = conn.execute("SELECT manual_lock FROM biological_state ORDER BY id DESC LIMIT 1").fetchone()
                manual_lock = int(bio_row["manual_lock"]) if bio_row is not None else int(row["manual_lock"])
                prev_gen = int(row["generation"])
                next_gen = prev_gen + 1
                now = local_now_iso()
                conn.execute(
                    "INSERT INTO control_state (ts, rotation, manual_lock, stop_latched, offline_switch, generation) "
                    "VALUES (?, ?, ?, 1, ?, ?)",
                    (now, row["rotation"], manual_lock, int(row["offline_switch"]), next_gen),
                )
                conn.execute("COMMIT")
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise

            # Post-commit read-back verification (BR2-1): confirm STOP is durably latched and generation advanced.
            verify = dict(conn.execute("SELECT * FROM control_state ORDER BY id DESC LIMIT 1").fetchone())
            if not bool(verify["stop_latched"]) or int(verify["generation"]) < next_gen:
                raise RuntimeError("STOP latch post-commit verification failed")
            return {
                "ok": True,
                "override": "stop",
                "stopped": True,
                "ts": str(verify["ts"]),
                "model_calls": 0,
                "previous_generation": prev_gen,
                "generation": int(verify["generation"]),
                "stop_latched": True,
            }
        finally:
            conn.close()

    def rank(self) -> dict[str, str]:
        return derive_rank(self.conn.execute("SELECT level FROM scaffolding_level").fetchall())

    def _require_non_hive_actor(self, actor: str) -> None:
        if not isinstance(actor, str) or actor not in _ALLOWED_MEMBRANE_ACTORS:
            raise PermissionError("M3: HIVE and unprivileged callers may not modify membrane state, budgets, or overrides")

    def biological_state(self) -> dict[str, Any]:
        with self._conn_lock:
            row = self.conn.execute("SELECT * FROM biological_state ORDER BY id DESC LIMIT 1").fetchone()
            return dict(row) if row else {}

    def set_biological_state(
        self,
        *,
        mode: str | None = None,
        solar_phase: str | None = None,
        cycle_minute: int | None = None,
        fatigue_score: float | None = None,
        stress_score: float | None = None,
        manual_lock: bool | int | None = None,
        actor: str = "harmonia",
    ) -> dict[str, Any]:
        self._require_non_hive_actor(actor)
        cur = self.biological_state()
        next_mode = mode if mode is not None else cur["mode"]
        next_solar = solar_phase if solar_phase is not None else cur["solar_phase"]
        if next_mode not in VALID_MODES:
            raise ValueError(f"invalid biological mode {next_mode!r}")
        if next_solar not in VALID_SOLAR_PHASES:
            raise ValueError(f"invalid solar_phase {next_solar!r}")
        next_cycle = cycle_minute if cycle_minute is not None else cur["cycle_minute"]
        next_fatigue = fatigue_score if fatigue_score is not None else cur["fatigue_score"]
        next_stress = stress_score if stress_score is not None else cur["stress_score"]
        next_lock = int(bool(manual_lock)) if manual_lock is not None else int(cur["manual_lock"])
        now = local_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO biological_state (
                  ts, mode, solar_phase, cycle_minute, fatigue_score, stress_score, manual_lock
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (now, next_mode, next_solar, next_cycle, next_fatigue, next_stress, next_lock),
            )
            # HV4-05: rotation is a derived view over mode + manual_lock; keep Stop/Offline/generation.
            ctl = self.conn.execute("SELECT * FROM control_state ORDER BY id DESC LIMIT 1").fetchone()
            self.conn.execute(
                "INSERT INTO control_state (ts, rotation, manual_lock, stop_latched, offline_switch, generation) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    now,
                    rotation_for_state(next_mode, next_lock),
                    next_lock,
                    int(ctl["stop_latched"]) if ctl else 0,
                    int(ctl["offline_switch"]) if ctl else 0,
                    int(ctl["generation"]) if ctl else 0,
                ),
            )
            if next_mode == "transition" and cur.get("mode") != "transition":
                # New cycle transition resets interruption budget (Section 6: 2 per cycle) and expires not_now deferrals.
                self.conn.execute(
                    "INSERT OR REPLACE INTO interruption_budget (cycle_start_ts, allowed, used) VALUES (?, 2, 0)",
                    (now,),
                )
                self.conn.execute("DELETE FROM deferred_rule")
        return self.biological_state()

    def _upsert_rule_weight(self, rule_id: str, threshold: float, updated_by: str) -> dict[str, Any]:
        now = local_now_iso()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO rule_weight (rule_id, threshold, updated_ts, updated_by)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(rule_id) DO UPDATE SET
                  threshold = excluded.threshold,
                  updated_ts = excluded.updated_ts,
                  updated_by = excluded.updated_by
                """,
                (rule_id, float(threshold), now, updated_by),
            )
        return self.rule_weight(rule_id)  # type: ignore[return-value]

    def set_rule_weight(self, rule_id: str, threshold: float, *, actor: str = "user") -> dict[str, Any]:
        self._require_non_hive_actor(actor)
        return self._upsert_rule_weight(rule_id, threshold, actor)

    def rule_weight(self, rule_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM rule_weight WHERE rule_id = ?", (rule_id,)).fetchone()
        return dict(row) if row else None

    # --- Charter §3.3 "Go quiet" / "Speak again" (2B) ----------------------------------------
    def is_quiet_mode(self) -> bool:
        rw = self.rule_weight(QUIET_MODE_RULE)
        return bool(rw) and float(rw["threshold"]) >= 1.0

    def set_quiet_mode(self, enabled: bool, actor: str = "user") -> bool:
        """Speech output off (True) or on (False). M3: HIVE may not change it."""
        self._require_non_hive_actor(actor)
        self._upsert_rule_weight(QUIET_MODE_RULE, 1.0 if enabled else 0.0, actor)
        return self.is_quiet_mode()

    def hive_background_allowed(self) -> bool:
        """Charter §2.1 / HV4-05: rotation gates the human-facing membrane only, never hive background work."""
        return True

    def _current_budget(self) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM interruption_budget ORDER BY cycle_start_ts DESC LIMIT 1").fetchone()
        return dict(row)

    def _record_provenance(self, proposal: dict[str, Any], action: str, now: str) -> int:
        prov = proposal["provenance"]
        cur = self.conn.execute(
            """
            INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts)
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                now,
                proposal["id"],
                action,
                prov["why_plain"],
                prov["rule_id"],
                json.dumps(prov["signals"], ensure_ascii=False),
            ),
        )
        return int(cur.lastrowid)

    def _is_rule_deferred(self, rule_id: str, cycle_start_ts: str) -> bool:
        row = self.conn.execute(
            "SELECT cycle_start_ts FROM deferred_rule WHERE rule_id = ?",
            (rule_id,),
        ).fetchone()
        return row is not None and row["cycle_start_ts"] == cycle_start_ts

    def record_egress_provenance(self, route_name: str, data_class: str) -> int:
        """Record a §5.1 plain-language provenance row when opted-in P1 leaves the machine."""
        now = local_now_iso()
        why_plain = f"Allowed opted-in {data_class} egress to route {route_name}."
        signals = json.dumps([{"route": route_name, "data_class": data_class}], ensure_ascii=False)
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts)
                VALUES (?, NULL, ?, ?, ?, ?, NULL, NULL)
                """,
                (now, f"egress:{data_class}", why_plain, "egress.p1_opt_in", signals),
            )
            return int(cur.lastrowid)

    def submit(self, raw_proposal: dict[str, Any], *, actor: str = "hive") -> dict[str, Any]:
        """Accept a Proposal through the membrane and decide deliver/batch/await/drop."""
        prop = validate_proposal(raw_proposal)
        now = local_now_iso()
        bio = self.biological_state()
        budget = self._current_budget()
        rule_id = prop["provenance"]["rule_id"]
        rw = self.rule_weight(rule_id)
        threshold = float(rw["threshold"]) if rw else _DEFAULT_RULE_THRESHOLD
        score = prop.get("signal_score")
        if score is None:
            # Without explicit score, default non-overridden threshold is 0.5 and signal is 0.8.
            # After "too_much" raises threshold >= 1.01, all signals in [0.0, 1.0] drop.
            score = 0.8

        # Bind proposal source to authenticated caller: HIVE cannot spoof harmonia/owner-critical rules.
        if not isinstance(actor, str) or actor not in _ALLOWED_MEMBRANE_ACTORS:
            if prop["source"] != "hive":
                raise PermissionError("M3: HIVE caller may only submit proposals with source='hive'")
            is_owner_critical = False
        else:
            is_owner_critical = (
                prop["interruption_class"] == "critical"
                and prop["source"] != "hive"
                and rule_id in self.critical_rules
            )
        eff_class = "critical" if is_owner_critical else (
            "timely" if prop["interruption_class"] == "critical" else prop["interruption_class"]
        )

        decision: str
        reason: str
        requires_second_factor = False

        if not is_owner_critical and score < threshold:
            decision = "dropped"
            reason = f"suppressed by rule_weight ({score:.2f} < {threshold:.2f})"
        elif not is_owner_critical and rotation_for_state(bio["mode"], bio["manual_lock"]) != "ACTIVE":
            # HV4-05 + M5: CONSOLIDATING / DORMANT / OVERRIDE deliver critical only; the rest waits for
            # the next transition or the morning digest. Never delivered directly.
            rotation = rotation_for_state(bio["mode"], bio["manual_lock"])
            decision = "batched"
            reason = "manual_lock active (M5)" if rotation == "OVERRIDE" else f"{rotation} rotation holds non-critical items (HV4-05)"
        elif is_owner_critical:
            if prop["risk_tier"] >= 2:
                decision = "awaiting_confirm"
                reason = "T3 requires second factor" if prop["risk_tier"] == 3 else "T2 requires read-back yes"
                requires_second_factor = prop["risk_tier"] == 3
            else:
                decision = "delivered"
                reason = "owner-allowlisted critical class bypasses focus budget"
        elif eff_class == "digest":
            decision = "batched"
            reason = "digest waits for transition or session start"
        elif bio["mode"] == "deep_focus" or (bio["stress_score"] is not None and bio["stress_score"] >= _HIGH_STRESS_THRESHOLD):
            decision = "batched"
            reason = f"deferred during {bio['mode']} (2B)"
        elif self._is_rule_deferred(rule_id, budget["cycle_start_ts"]):
            decision = "batched"
            reason = "deferred for current cycle by not_now (5B)"
        elif prop["risk_tier"] >= 2:
            decision = "awaiting_confirm"
            reason = "T3 requires second factor" if prop["risk_tier"] == 3 else "T2 requires read-back yes"
            requires_second_factor = prop["risk_tier"] == 3
        elif budget["used"] >= budget["allowed"]:
            decision = "batched"
            reason = "cycle interruption budget exhausted (2B)"
        else:
            decision = "delivered"
            reason = "within cycle interruption budget"

        prov_id: int | None = None
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO proposal (
                  id, ts, source, kind, interruption_class, risk_tier, data_class,
                  payload_json, decision, decided_ts
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    prop["id"],
                    now,
                    prop["source"],
                    prop["kind"],
                    prop["interruption_class"],
                    prop["risk_tier"],
                    prop["data_class"],
                    json.dumps(prop["payload"], ensure_ascii=False),
                    decision,
                    now,
                ),
            )
            self.conn.execute(
                """
                INSERT OR REPLACE INTO proposal_provenance (proposal_id, provenance_json)
                VALUES (?, ?)
                """,
                (prop["id"], json.dumps(prop["provenance"], ensure_ascii=False)),
            )
            if decision == "delivered" and not is_owner_critical:
                self.conn.execute(
                    "UPDATE interruption_budget SET used = used + 1 WHERE cycle_start_ts = ?",
                    (budget["cycle_start_ts"],),
                )
            if decision in ("delivered", "awaiting_confirm", "dropped"):
                prov_id = self._record_provenance(prop, f"{prop['kind']}:{decision}", now)

        return {
            "id": prop["id"],
            "decision": decision,
            "reason": reason,
            "provenance_id": prov_id,
            "requires_second_factor": requires_second_factor,
            "proposal": prop,
        }

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        """Fetch a persisted Proposal row by ID from harmonia.sqlite."""
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            return None
        row = self.conn.execute(
            """
            SELECT id, ts, source, kind, interruption_class, risk_tier, data_class,
                   payload_json, decision, decided_ts
            FROM proposal WHERE id = ?
            """,
            (proposal_id,),
        ).fetchone()
        if row is None:
            return None
        d = dict(row)
        try:
            d["payload"] = json.loads(d.pop("payload_json"))
        except Exception:
            d["payload"] = {}
        return d

    def confirm_proposal(
        self,
        proposal_id: str,
        *,
        actor: str = "user",
        read_back_confirmed: bool = False,
        input_modality: str | None = None,
    ) -> dict[str, Any]:
        """M3 user-only T2/T3 confirmation: transitions awaiting_confirm -> delivered with provenance."""
        if actor != "user":
            raise PermissionError("M3: only the human user may confirm an awaiting proposal")
        if read_back_confirmed is not True:
            raise PermissionError("T2/T3 confirmation requires explicit read_back_confirmed=True")
        existing = self.get_proposal(proposal_id)
        if existing is None:
            raise KeyError(f"proposal not found: {proposal_id}")
        if existing.get("decision") != "awaiting_confirm":
            raise PermissionError(
                f"proposal {proposal_id} is in state {existing.get('decision')!r}, not awaiting_confirm"
            )
        payload = existing.get("payload") or {}
        if payload.get("approval_channel") == "keyboard_or_pointer":
            if not isinstance(input_modality, str) or input_modality not in ("keyboard", "pointer"):
                raise PermissionError(
                    "A9: proposal requires explicit keyboard or pointer confirmation; voice or unspecified modality refused"
                )
        signals: dict[str, Any] = {"actor": actor, "read_back_confirmed": True}
        if input_modality is not None:
            signals["input_modality"] = input_modality
        now = local_now_iso()
        with self.conn:
            self.conn.execute(
                "UPDATE proposal SET decision = 'delivered', decided_ts = ? WHERE id = ? AND decision = 'awaiting_confirm'",
                (now, proposal_id),
            )
            cur = self.conn.execute(
                """
                INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    proposal_id,
                    "proposal:confirmed_by_user",
                    "User explicitly confirmed awaiting proposal after read-back.",
                    "harmonia.t2_confirm",
                    json.dumps(signals),
                ),
            )
            prov_id = int(cur.lastrowid)
        return {
            "id": proposal_id,
            "decision": "delivered",
            "confirmed_ts": now,
            "provenance_id": prov_id,
            "source": existing["source"],
            "risk_tier": existing["risk_tier"],
        }

    def consume_proposal(
        self,
        proposal_id: str,
        *,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Atomically mark a confirmed ('delivered') T2/T3 proposal as 'consumed' (one-shot replay protection)."""
        if actor != "user":
            raise PermissionError("M3: only user-authorized execution may consume a confirmed proposal")
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise PermissionError("proposal_id is required")
        pid = proposal_id.strip()
        now = local_now_iso()
        with self.conn:
            cur = self.conn.execute(
                "UPDATE proposal SET decision = 'consumed', decided_ts = ? WHERE id = ? AND decision = 'delivered'",
                (now, pid),
            )
            if cur.rowcount != 1:
                raise PermissionError(
                    f"T2 proposal {pid} has already been consumed or is not in confirmed state"
                )
            pcur = self.conn.execute(
                """
                INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    pid,
                    "proposal:consumed",
                    "Confirmed T2 proposal consumed by one-shot local execution.",
                    "harmonia.t2_consume",
                    json.dumps({"actor": actor, "one_shot": True}),
                ),
            )
            prov_id = int(pcur.lastrowid)
        return {
            "id": pid,
            "decision": "consumed",
            "consumed_ts": now,
            "provenance_id": prov_id,
        }

    def confirm_and_consume_proposal(
        self,
        proposal_id: str,
        *,
        actor: str = "user",
        read_back_confirmed: bool = False,
        input_modality: str | None = None,
        expected_tool_id: str | None = None,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        """Atomic single-transaction confirm + consume for one-shot A9/T2 approvals."""
        import hmac as _hmac

        if actor != "user":
            raise PermissionError("M3: only the human user may confirm and consume an awaiting proposal")
        if read_back_confirmed is not True:
            raise PermissionError("T2/T3 confirmation requires explicit read_back_confirmed=True")
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise PermissionError("proposal_id is required")
        pid = proposal_id.strip()
        existing = self.get_proposal(pid)
        if existing is None:
            raise KeyError(f"proposal not found: {pid}")
        if existing.get("decision") != "awaiting_confirm":
            raise PermissionError(
                f"proposal {pid} is in state {existing.get('decision')!r}, not awaiting_confirm"
            )
        if expected_tool_id is not None and existing.get("source") != f"tool:{expected_tool_id}":
            raise PermissionError(f"T2 proposal source mismatch: expected tool:{expected_tool_id}")
        if int(existing.get("risk_tier", 0)) < 2:
            raise PermissionError("T2 proposal must have risk_tier >= 2")
        payload = existing.get("payload") or {}
        if payload.get("approval_channel") == "keyboard_or_pointer":
            if not isinstance(input_modality, str) or input_modality not in ("keyboard", "pointer"):
                raise PermissionError(
                    "A9: proposal requires explicit keyboard or pointer confirmation; voice or unspecified modality refused"
                )
        if expected_digest is not None:
            bound = payload.get("plan_sha256")
            if not bound or not _hmac.compare_digest(str(bound), str(expected_digest)):
                raise PermissionError("T2 proposal digest does not match requested plan")
        confirm_signals: dict[str, Any] = {"actor": actor, "read_back_confirmed": True}
        if input_modality is not None:
            confirm_signals["input_modality"] = input_modality
        now = local_now_iso()
        with self.conn:
            cur = self.conn.execute(
                "UPDATE proposal SET decision = 'consumed', decided_ts = ? WHERE id = ? AND decision = 'awaiting_confirm'",
                (now, pid),
            )
            if cur.rowcount != 1:
                raise PermissionError(
                    f"proposal {pid} is no longer in awaiting_confirm state"
                )
            p1 = self.conn.execute(
                """
                INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    pid,
                    "proposal:confirmed_by_user",
                    "User explicitly confirmed awaiting proposal after read-back.",
                    "harmonia.t2_confirm",
                    json.dumps(confirm_signals),
                ),
            )
            p2 = self.conn.execute(
                """
                INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    pid,
                    "proposal:consumed",
                    "Confirmed T2 proposal consumed by one-shot local execution.",
                    "harmonia.t2_consume",
                    json.dumps({"actor": actor, "one_shot": True}),
                ),
            )
        return {
            "id": pid,
            "decision": "consumed",
            "confirmed_ts": now,
            "consumed_ts": now,
            "confirm_provenance_id": int(p1.lastrowid),
            "consume_provenance_id": int(p2.lastrowid),
            "source": existing["source"],
            "risk_tier": existing["risk_tier"],
            "payload": payload,
        }

    def flush_transition(self, *, actor: str = "harmonia") -> dict[str, Any]:
        """Enter transition window and deliver all batched proposals as one finite batch (1A, 2B, M5)."""
        self._require_non_hive_actor(actor)
        bio = self.biological_state()
        now = local_now_iso()
        if bio.get("manual_lock"):
            return {"delivered": [], "count": 0, "manual_lock": True, "end_of_batch": True, "ts": now}
        self.set_biological_state(mode="transition", actor=actor)
        with self.conn:
            self.conn.execute("DELETE FROM deferred_rule")
        now = local_now_iso()
        rows = self.conn.execute(
            "SELECT * FROM proposal WHERE decision = 'batched' ORDER BY ts ASC, id ASC"
        ).fetchall()
        delivered = self._deliver_rows(rows, now)
        return {"delivered": delivered, "count": len(delivered), "end_of_batch": True, "ts": now}

    def _deliver_rows(self, rows: Any, now: str) -> list[dict[str, Any]]:
        """Deliver batched rows as one finite batch, each with a provenance row (1A, 2B, 5A)."""
        delivered: list[dict[str, Any]] = []
        with self.conn:
            for row in rows:
                payload = json.loads(row["payload_json"])
                decision = "awaiting_confirm" if int(row["risk_tier"]) >= 2 else "delivered"
                self.conn.execute(
                    "UPDATE proposal SET decision = ?, decided_ts = ? WHERE id = ?",
                    (decision, now, row["id"]),
                )
                prov_id: int | None = None
                existing = self.conn.execute(
                    "SELECT id FROM provenance_log WHERE proposal_id = ? ORDER BY id DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                if existing:
                    prov_id = int(existing["id"])
                else:
                    saved_prov_row = self.conn.execute(
                        "SELECT provenance_json FROM proposal_provenance WHERE proposal_id = ?",
                        (row["id"],),
                    ).fetchone()
                    saved_prov = json.loads(saved_prov_row["provenance_json"]) if saved_prov_row else {}
                    why_plain = str(
                        saved_prov.get("why_plain")
                        or payload.get("why_plain")
                        or f"Batched {row['source']} item delivered at transition."
                    )
                    words = why_plain.split()
                    if len(words) > 25:
                        why_plain = " ".join(words[:25])
                    rule_id = str(saved_prov.get("rule_id") or payload.get("rule_id") or f"{row['source']}.{row['kind']}")
                    signals = saved_prov.get("signals") if isinstance(saved_prov.get("signals"), list) else [{"name": "transition_batch", "value": True}]
                    cur = self.conn.execute(
                        """
                        INSERT INTO provenance_log (
                          ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts
                        ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)
                        """,
                        (
                            now,
                            row["id"],
                            f"{row['kind']}:{decision}",
                            why_plain,
                            rule_id,
                            json.dumps(signals, ensure_ascii=False),
                        ),
                    )
                    prov_id = int(cur.lastrowid)
                delivered.append(
                    {
                        "id": row["id"],
                        "source": row["source"],
                        "kind": row["kind"],
                        "decision": decision,
                        "provenance_id": prov_id,
                        "payload": payload,
                    }
                )
        return delivered


    def morning_digest(self, *, max_items: int = 50, actor: str = "user") -> dict[str, Any]:
        """2B + 1A: overnight/away items arrive as one finite, bounded digest that always ends."""
        self._require_non_hive_actor(actor)
        if type(max_items) is not int or max_items < 1:
            raise ValueError("1A: max_items must be a positive int")
        max_items = min(max_items, _LIST_LIMIT_MAX)
        now = local_now_iso()
        empty = {"items": [], "count": 0, "total": 0, "truncated": False, "end_of_digest": True, "ts": now}
        if self.biological_state().get("manual_lock"):
            return {**empty, "manual_lock": True, "spoken_summary": "Manual mode is on, so the digest waits."}
        total = int(self.conn.execute("SELECT COUNT(*) FROM proposal WHERE decision = 'batched'").fetchone()[0])
        rows = self.conn.execute(
            "SELECT * FROM proposal WHERE decision = 'batched' ORDER BY ts ASC, id ASC LIMIT ?", (max_items,)
        ).fetchall()
        items = self._deliver_rows(rows, now)
        count, rest = len(items), total - len(items)
        if count == 0:
            summary = "Nothing waiting. End of digest."
        else:
            summary = f"{count} item{'s' if count != 1 else ''} waiting."
            summary += f" {rest} more held for the next digest." if rest else ""
            summary += " End of digest."
        return {**empty, "items": items, "count": count, "total": total, "truncated": rest > 0, "spoken_summary": summary}

    def list_proposals(self, decision: str | None = None) -> list[dict[str, Any]]:
        if decision is None:
            rows = self.conn.execute("SELECT * FROM proposal ORDER BY ts DESC").fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM proposal WHERE decision = ? ORDER BY ts ASC", (decision,)).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload_json"])} for r in rows]

    def list_proposals_bounded(self, decision: str | None = None, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        """1A: every list has an end. Same ordering as list_proposals, one bounded page at a time."""
        if type(limit) is not int or type(offset) is not int or limit < 1 or offset < 0:
            raise ValueError("1A: limit must be >= 1 and offset >= 0")
        limit = min(limit, _LIST_LIMIT_MAX)
        where, args, order = ("", (), "ts DESC, id DESC") if decision is None else ("WHERE decision = ?", (decision,), "ts ASC, id ASC")
        total = int(self.conn.execute(f"SELECT COUNT(*) FROM proposal {where}", args).fetchone()[0])
        rows = self.conn.execute(
            f"SELECT * FROM proposal {where} ORDER BY {order} LIMIT ? OFFSET ?", (*args, limit, offset)
        ).fetchall()
        items = [{**dict(r), "payload": json.loads(r["payload_json"])} for r in rows]
        return {"items": items, "count": len(items), "total": total, "limit": limit, "offset": offset, "end_of_list": True}

    def _log_action(self, action: str, why_plain: str, rule_id: str, signals: list[Any]) -> int:
        """5A: provenance row for a membrane-side automated action that has no Proposal."""
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts) "
                "VALUES (?, NULL, ?, ?, ?, ?, NULL, NULL)",
                (local_now_iso(), action, why_plain, rule_id, json.dumps(signals, ensure_ascii=False)),
            )
            return int(cur.lastrowid)

    def why(self, provenance_id: int | None = None) -> dict[str, Any] | None:
        """Return plain-language provenance for the latest (or specified) automated action (5A)."""
        if provenance_id is None:
            row = self.conn.execute("SELECT * FROM provenance_log ORDER BY id DESC LIMIT 1").fetchone()
        else:
            row = self.conn.execute("SELECT * FROM provenance_log WHERE id = ?", (provenance_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["signals"] = json.loads(d.pop("signals_json"))
        if d["rule_id"] == "harmonia.wind_down":
            # The public explanation must not reveal another member's local note path.
            d["signals"] = [s for s in d["signals"] if s.get("name") != "snapshot_path"]
        return d

    def override(
        self,
        kind: str,
        provenance_id: int | None = None,
        *,
        rule_id: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Apply immediate spoken/typed override (M3, M4, M5, 5B)."""
        self._require_non_hive_actor(actor)
        if kind not in VALID_OVERRIDES:
            raise ValueError(f"5B: unknown override {kind!r}")
        now = local_now_iso()

        if kind == "stop":
            # M4: Halts speech and current action immediately with zero model in path.
            # Latch + generation bump are atomic inside BEGIN IMMEDIATE (B3-1).
            cs = self._write_control(stop_latched=True, bump_generation=True)
            return {
                "ok": True,
                "override": "stop",
                "stopped": True,
                "ts": now,
                "model_calls": 0,
                "generation": cs["generation"],
                "stop_latched": True,
            }

        if kind in ("manual_mode", "auto_mode"):
            # M5 + HV4-05: set_biological_state also writes the OVERRIDE/derived rotation to control_state.
            lock = 1 if kind == "manual_mode" else 0
            bio = self.set_biological_state(manual_lock=lock, actor=actor)
            return {"ok": True, "override": kind, "manual_lock": bio["manual_lock"],
                    "rotation": self.control_state()["rotation"], "ts": now}

        if kind in ("go_quiet", "speak_again"):
            return {"ok": True, "override": kind, "quiet_mode": self.set_quiet_mode(kind == "go_quiet", actor=actor), "ts": now}

        if kind == "wind_down":
            from .wind_down import run_wind_down  # local import: wind_down imports this module

            return {"ok": True, "override": kind, "snapshot": run_wind_down(self, actor=actor), "ts": now}

        target = self.why(provenance_id)
        target_rule = rule_id or (target["rule_id"] if target else None)
        target_prov_id = target["id"] if target else None

        if kind in ("not_now", "too_much", "undo", "later") and target_prov_id is not None:
            with self.conn:
                self.conn.execute(
                    "UPDATE provenance_log SET override = ?, override_ts = ? WHERE id = ?",
                    (kind, now, target_prov_id),
                )

        if kind == "not_now" and target_rule:
            budget = self._current_budget()
            with self.conn:
                self.conn.execute(
                    "INSERT OR REPLACE INTO deferred_rule (rule_id, cycle_start_ts, ts) VALUES (?, ?, ?)",
                    (target_rule, budget["cycle_start_ts"], now),
                )

        if kind == "later" and target and target.get("proposal_id"):
            # Charter §3.3 "Later": move the item to the next digest.
            with self.conn:
                cur = self.conn.execute(
                    "UPDATE proposal SET decision = 'batched', decided_ts = ? WHERE id = ? "
                    "AND decision IN ('delivered', 'awaiting_confirm')",
                    (now, target["proposal_id"]),
                )
            return {"ok": True, "override": kind, "provenance_id": target_prov_id, "rule_id": target_rule,
                    "moved_to_digest": cur.rowcount > 0, "ts": now}

        new_threshold: float | None = None
        if kind == "too_much" and target_rule:
            cur_rw = self.rule_weight(target_rule)
            cur_thresh = float(cur_rw["threshold"]) if cur_rw else _DEFAULT_RULE_THRESHOLD
            # Raise threshold strictly above maximum signal_score (1.0) so even score=1.0 is suppressed.
            new_threshold = round(max(cur_thresh + _TOO_MUCH_STEP, 1.01), 4)
            self._upsert_rule_weight(target_rule, new_threshold, f"override:{target_prov_id or 'user'}")

        return {
            "ok": True,
            "override": kind,
            "provenance_id": target_prov_id,
            "rule_id": target_rule,
            "threshold": new_threshold,
            "ts": now,
        }

    def start_intent(self, intent: str, done_when: str = "", *, actor: str = "user") -> dict[str, Any]:
        """Record a finite session container intent anchor in SQLite + Markdown (1A, 3A)."""
        self._require_non_hive_actor(actor)
        clean_intent = " ".join(intent.split()).strip()
        if not clean_intent:
            raise ValueError("1A: session intent cannot be empty")
        clean_done = " ".join(done_when.split()).strip()
        now = local_now_iso()
        stamp = now.replace(":", "").replace("+", "_")
        if self._intent_scope is not None:
            suffix = ".md.enc" if self.encrypted else ".md"
            note_file = self.notes_dir / f"intent-{secrets.token_hex(12)}{suffix}"
            self._private_note(note_file, create=True)
        elif self.encrypted:
            note_file = self.notes_dir / f"intent-{stamp}-{secrets.token_hex(6)}.md.enc"
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", clean_intent.lower()).strip("-")[:32] or "session"
            note_file = self.notes_dir / f"intent-{stamp}-{slug}.md"
        self._check_intent()
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT INTO intent_anchor (started_ts, intent, done_when, ended_ts, outcome, note_path, profile_scope)
                VALUES (?, ?, ?, NULL, NULL, ?, ?)
                """,
                (now, clean_intent, clean_done or None, str(note_file), self._intent_scope),
            )
            intent_id = int(cur.lastrowid)
            self._check_intent()
        self._write_note(
            note_file,
            f"# Session Intent #{intent_id}\n\n"
            f"- Started: {now}\n"
            f"- Intent: {clean_intent}\n"
            f"- Done when: {clean_done or 'User marks complete'}\n"
            f"- Status: active\n",
        )
        return self._intent_by_id(intent_id)

    def _intent_by_id(self, intent_id: int) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM intent_anchor WHERE id = ? AND profile_scope IS ?",
            (intent_id, self._intent_scope),
        ).fetchone()
        if not row:
            raise KeyError("Unknown session intent.")
        return {k: row[k] for k in row.keys() if k != "profile_scope"}

    def active_intent(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM intent_anchor WHERE ended_ts IS NULL AND profile_scope IS ? ORDER BY id DESC LIMIT 1",
            (self._intent_scope,),
        ).fetchone()
        return {k: row[k] for k in row.keys() if k != "profile_scope"} if row else None

    def readback_intent(self) -> dict[str, Any]:
        """1A / Step H3: answer "What was I doing?" from the active intent anchor."""
        a = self.active_intent()
        if a is None:
            return {"active": False, "intent": None, "done_when": None, "started_ts": None, "elapsed_minutes": None,
                    "spoken_summary": "No session intent is set. What are we doing?"}
        started = datetime.fromisoformat(a["started_ts"])
        elapsed = max(0, int((datetime.now(started.tzinfo) - started).total_seconds() // 60))
        summary = f"You were working on: {a['intent']}."
        if a.get("done_when"):
            summary += f" Done when {a['done_when']}."
        summary += f" Started {elapsed} minute{'s' if elapsed != 1 else ''} ago."
        return {"active": True, "intent": a["intent"], "done_when": a.get("done_when"), "started_ts": a["started_ts"],
                "elapsed_minutes": elapsed, "spoken_summary": summary}

    def close_intent(self, intent_id: int, outcome: str = "done", *, actor: str = "user") -> dict[str, Any]:
        self._require_non_hive_actor(actor)
        if outcome not in VALID_OUTCOMES:
            raise ValueError(f"1A: invalid outcome {outcome!r}")
        record = self._intent_by_id(intent_id)
        if record.get("note_path"):
            self._private_note(Path(record["note_path"]))
        now = local_now_iso()
        self._check_intent()
        with self.conn:
            self.conn.execute(
                "UPDATE intent_anchor SET ended_ts = ?, outcome = ? WHERE id = ? AND profile_scope IS ?",
                (now, outcome, intent_id, self._intent_scope),
            )
            self._check_intent()
        rec = self._intent_by_id(intent_id)
        note_path = Path(rec["note_path"]) if rec.get("note_path") else None
        if note_path and note_path.exists():
            self._write_note(note_path, self.read_note(note_path) + f"- Ended: {now}\n- Outcome: {outcome}\n")
        return rec
