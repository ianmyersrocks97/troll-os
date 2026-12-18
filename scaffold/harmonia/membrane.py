"""Harmonia Membrane: Proposal validation, somatic interruption gating, provenance, and overrides.

Enforces Charter M1 (one door: Proposals only), M3 (hive cannot edit membrane),
M4 (stop always works with zero model in path), M5 (manual lock is absolute),
M7 (no pull-back mechanics: streaks, countdowns, scarcity, loss framing),
1A (finite containers & intent anchors), 2B (somatic interruption budgets),
3A (local SQLite & Markdown state), 5A (inspectable provenance), and 5B
(immediate recalibration via spoken/typed overrides).
"""
from __future__ import annotations

import json
import math
import re
import secrets
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .egress import VALID_DATA_CLASSES
from .schema import init_vault_db, local_now_iso

HANDSFREE_LEVEL = "H0"  # Spine + closed-grammar override methods; H2 voice bus wired in Focus 4

VALID_MODES = frozenset({"deep_focus", "light_work", "transition", "fatigued", "wind_down", "rest", "away"})
VALID_SOLAR_PHASES = frozenset({"morning", "day", "evening", "night"})
VALID_KINDS = frozenset({"speak", "show", "act_env", "ask_approval", "nudge", "digest_item"})
VALID_INTERRUPTIONS = frozenset({"critical", "timely", "batch", "digest"})
VALID_RISK_TIERS = frozenset({0, 1, 2, 3})
VALID_OVERRIDES = frozenset({"stop", "not_now", "too_much", "manual_mode", "auto_mode", "undo"})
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
        self.critical_rules: frozenset[str] = critical_rules if critical_rules is not None else OWNER_CRITICAL_RULES
        # HV4-01: with a passphrase/recovery code (or an existing vault) the DB is SQLCipher-encrypted
        # and Markdown notes are AES-GCM `.md.enc` files; otherwise legacy plaintext behaviour.
        self.conn, self._notes_key = init_vault_db(self.db_path, passphrase, recovery_code)
        self.encrypted: bool = self._notes_key is not None

    def close(self) -> None:
        self.conn.close()

    # --- HV4-01 encrypted notes -------------------------------------------------------------
    def _write_note(self, path: Path, text: str) -> None:
        if self._notes_key is None:
            path.write_text(text, encoding="utf-8")
            return
        nonce = secrets.token_bytes(12)
        path.write_bytes(nonce + AESGCM(self._notes_key).encrypt(nonce, text.encode("utf-8"), path.name.encode()))

    def read_note(self, path: str | Path) -> str:
        p = Path(path)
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
        for p in sorted(self.notes_dir.iterdir()):
            if p.suffix == ".enc" or p.suffix == ".md":
                out[p.name[:-4] if p.suffix == ".enc" else p.name] = self.read_note(p)
        return out

    # --- HV4-04/11 control state ------------------------------------------------------------
    def control_state(self) -> dict[str, Any]:
        row = dict(self.conn.execute("SELECT * FROM control_state ORDER BY id DESC LIMIT 1").fetchone())
        return {
            "rotation": row["rotation"],
            "manual_lock": bool(self.biological_state().get("manual_lock", row["manual_lock"])),
            "stop_latched": bool(row["stop_latched"]),
            "offline_switch": bool(row["offline_switch"]),
            "generation": int(row["generation"]),
        }

    def _write_control(self, **changes: Any) -> dict[str, Any]:
        cur = self.control_state()
        cur.update(changes)
        with self.conn:
            self.conn.execute(
                "INSERT INTO control_state (ts, rotation, manual_lock, stop_latched, offline_switch, generation) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    local_now_iso(),
                    cur["rotation"],
                    int(cur["manual_lock"]),
                    int(cur["stop_latched"]),
                    int(cur["offline_switch"]),
                    cur["generation"],
                ),
            )
        return self.control_state()

    def set_offline_switch(self, enabled: bool, actor: str = "user") -> dict[str, Any]:
        """HV4-11: when on, every remote route is refused (see egress.check_egress)."""
        self._require_non_hive_actor(actor)
        return self._write_control(offline_switch=bool(enabled))

    def clear_stop(self, actor: str = "user") -> dict[str, Any]:
        self._require_non_hive_actor(actor)
        return self._write_control(stop_latched=False)

    def rank(self) -> dict[str, str]:
        return derive_rank(self.conn.execute("SELECT level FROM scaffolding_level").fetchall())

    def _require_non_hive_actor(self, actor: str) -> None:
        if not isinstance(actor, str) or actor not in _ALLOWED_MEMBRANE_ACTORS:
            raise PermissionError("M3: HIVE and unprivileged callers may not modify membrane state, budgets, or overrides")

    def biological_state(self) -> dict[str, Any]:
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
        elif not is_owner_critical and bio["manual_lock"]:
            decision = "batched" if eff_class in ("timely", "batch") else "dropped"
            reason = "manual_lock active (M5)"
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
        return {"delivered": delivered, "count": len(delivered), "end_of_batch": True, "ts": now}

    def list_proposals(self, decision: str | None = None) -> list[dict[str, Any]]:
        if decision is None:
            rows = self.conn.execute("SELECT * FROM proposal ORDER BY ts DESC").fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM proposal WHERE decision = ? ORDER BY ts ASC", (decision,)).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload_json"])} for r in rows]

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
            # Latch + generation bump are one INSERT (atomic); stale work compares generation.
            cs = self._write_control(stop_latched=True, generation=self.control_state()["generation"] + 1)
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
            lock = 1 if kind == "manual_mode" else 0
            bio = self.set_biological_state(manual_lock=lock, actor=actor)
            return {"ok": True, "override": kind, "manual_lock": bio["manual_lock"], "ts": now}

        target = self.why(provenance_id)
        target_rule = rule_id or (target["rule_id"] if target else None)
        target_prov_id = target["id"] if target else None

        if kind in ("not_now", "too_much", "undo") and target_prov_id is not None:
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
        if self.encrypted:
            note_file = self.notes_dir / f"intent-{stamp}-{secrets.token_hex(6)}.md.enc"
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", clean_intent.lower()).strip("-")[:32] or "session"
            note_file = self.notes_dir / f"intent-{stamp}-{slug}.md"
        with self.conn:
            cur = self.conn.execute(
                """
                INSERT INTO intent_anchor (started_ts, intent, done_when, ended_ts, outcome, note_path)
                VALUES (?, ?, ?, NULL, NULL, ?)
                """,
                (now, clean_intent, clean_done or None, str(note_file)),
            )
            intent_id = int(cur.lastrowid)
        self._write_note(
            note_file,
            f"# Session Intent #{intent_id}\n\n"
            f"- Started: {now}\n"
            f"- Intent: {clean_intent}\n"
            f"- Done when: {clean_done or 'User marks complete'}\n"
            f"- Status: active\n",
        )
        return self.active_intent()  # type: ignore[return-value]

    def active_intent(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM intent_anchor WHERE ended_ts IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def close_intent(self, intent_id: int, outcome: str = "done", *, actor: str = "user") -> dict[str, Any]:
        self._require_non_hive_actor(actor)
        if outcome not in VALID_OUTCOMES:
            raise ValueError(f"1A: invalid outcome {outcome!r}")
        now = local_now_iso()
        with self.conn:
            self.conn.execute(
                "UPDATE intent_anchor SET ended_ts = ?, outcome = ? WHERE id = ?",
                (now, outcome, intent_id),
            )
        row = self.conn.execute("SELECT * FROM intent_anchor WHERE id = ?", (intent_id,)).fetchone()
        if not row:
            raise KeyError(f"unknown intent_anchor {intent_id}")
        rec = dict(row)
        note_path = Path(rec["note_path"]) if rec.get("note_path") else None
        if note_path and note_path.exists():
            self._write_note(note_path, self.read_note(note_path) + f"- Ended: {now}\n- Outcome: {outcome}\n")
        return rec
