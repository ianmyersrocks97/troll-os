"""Charter Step H9 (2B, 3A): body signals from a Gadgetbridge export to a Harmonia stress_score.

Charter enforcement (§12 annotations):
- 2B (Somatic interruption budgets): the computed stress_score is written to Harmonia `biological_state`; at or
  above the Membrane's high-stress threshold every non-critical Proposal is batched (suppressed), and only an
  owner-allowlisted critical class still gets through.
- 3A (On-device state) + M2 (P0 never leaves): wearable data is P0. `export_summary()` runs `check_egress` so any
  remote route is refused; an untagged route is P0 by default. Only aggregates ever reach the Harmonia DB:
  raw heart-rate rows are read in memory from a read-only, immutable handle and never copied or stored.
- 3B (Graceful degradation): too little or missing data means NO stress score and NO state change.
- 5A (Inspectable): a provenance row states, in plain words, why non-critical nudges are waiting.
- M7: nothing here produces streaks, goals, scores to chase or loss framing.
- Input path is local-only: URLs and UNC paths are refused; SQL identifiers come from a fixed allow-list.
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX below; smoke tests in test_harmonia_channels.py.

stress_score (0..1), deterministic and documented:
  hr_term  = clamp((median(recent resting HR) - resting baseline) / 35 bpm, 0, 1)   # inactive samples only
  hrv_term = clamp((median(baseline HRV) - median(recent HRV)) / (0.5 * median(baseline HRV)), 0, 1)
  score    = 0.6*hr_term + 0.4*hrv_term when both exist, else whichever exists, else None.
Resting baseline = 10th percentile of inactive HR samples across the baseline window. Samples with steps or
high intensity are excluded so exercise is never read as stress.
"""
from __future__ import annotations

import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from scaffold.harmonia.egress import check_egress
from scaffold.harmonia.membrane import _HIGH_STRESS_THRESHOLD

from . import log_provenance

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "harmonia_channels.body_signals",
    "charter_subsections": ["2B", "3A", "3B", "5A", "M2", "M7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "digest",
    "risk_tier": 0,
}

# (table, timestamp column, heart-rate column, steps column or None, intensity column or None)
HR_SOURCES: tuple[tuple[str, str, str, str | None, str | None], ...] = (
    ("MI_BAND_ACTIVITY_SAMPLE", "TIMESTAMP", "HEART_RATE", "STEPS", "RAW_INTENSITY"),
    ("HUAMI_EXTENDED_ACTIVITY_SAMPLE", "TIMESTAMP", "HEART_RATE", "STEPS", None),
    ("GENERIC_HEART_RATE_SAMPLE", "TIMESTAMP", "HEART_RATE", None, None),
    ("HEART_RATE_SAMPLE", "TIMESTAMP", "HEART_RATE", None, None),
)
# (table, timestamp column, value column in milliseconds)
HRV_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("GENERIC_HRV_VALUE_SAMPLE", "TIMESTAMP", "VALUE"),
    ("HRV_VALUE_SAMPLE", "TIMESTAMP", "VALUE"),
)
HR_MIN, HR_MAX = 30, 220  # Gadgetbridge uses 0, -1 and 255 for "no reading"
ACTIVE_INTENSITY = 30


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _epoch(ts: Any) -> float | None:
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts <= 0:
        return None
    return float(ts) / 1000.0 if ts > 1e11 else float(ts)  # newer exports store milliseconds


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


class GadgetbridgeReader:
    """Read-only reader for an exported Gadgetbridge SQLite file (the Syncthing-delivered copy)."""

    def __init__(self, db_path: str | Path):
        raw = str(db_path)
        if "://" in raw or raw.startswith("\\\\") or raw.startswith("//"):
            raise PermissionError("3A/M2: wearable data is read from a local file only")
        path = Path(raw)
        if not path.is_file():
            raise FileNotFoundError(f"no Gadgetbridge export at {path}")
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        # immutable=1 + mode=ro: the export is never written, no -wal/-shm files are created.
        conn = sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro&immutable=1", uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
        return {r["name"] for r in conn.execute(f'PRAGMA table_info("{table}")')}  # table names come from a constant list

    def read(self) -> dict[str, Any]:
        """Return {"hr": [(epoch, bpm, active)], "hrv": [(epoch, ms)], "tables": [...]} sorted by time."""
        hr: list[tuple[float, int, bool]] = []
        hrv: list[tuple[float, float]] = []
        tables: list[str] = []
        with self._connect() as conn:
            for table, ts_c, hr_c, steps_c, inten_c in HR_SOURCES:
                cols = self._columns(conn, table)
                if not {ts_c, hr_c} <= cols:
                    continue
                tables.append(table)
                sel = [ts_c, hr_c] + [c if c in cols else "NULL" for c in (steps_c, inten_c) if c]
                for row in conn.execute(f'SELECT {", ".join(sel)} FROM "{table}"'):
                    ts, bpm = _epoch(row[0]), row[1]
                    if ts is None or isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not HR_MIN <= bpm <= HR_MAX:
                        continue
                    steps = row[2] if steps_c else None
                    inten = row[3] if inten_c else None
                    active = bool((isinstance(steps, (int, float)) and steps > 0)
                                  or (isinstance(inten, (int, float)) and inten >= ACTIVE_INTENSITY))
                    hr.append((ts, int(bpm), active))
            for table, ts_c, val_c in HRV_SOURCES:
                cols = self._columns(conn, table)
                if not {ts_c, val_c} <= cols:
                    continue
                tables.append(table)
                for row in conn.execute(f'SELECT {ts_c}, {val_c} FROM "{table}"'):
                    ts, v = _epoch(row[0]), row[1]
                    if ts is not None and isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v <= 300:
                        hrv.append((ts, float(v)))
        hr.sort()
        hrv.sort()
        return {"hr": hr, "hrv": hrv, "tables": tables}


def compute_stress(data: Mapping[str, Any], now: float | None = None, *, recent_minutes: float = 15.0,
                   baseline_minutes: float = 24 * 60.0, min_recent_hr: int = 5, min_baseline_hr: int = 10,
                   hr_scale_bpm: float = 35.0) -> dict[str, Any]:
    hr, hrv = data["hr"], data["hrv"]
    stamps = [t for t, *_ in hr] + [t for t, _ in hrv]
    out: dict[str, Any] = {"stress_score": None, "hr_term": None, "hrv_term": None, "reason": "no usable wearable data", "as_of": None}
    if not stamps:
        return out
    now = max(stamps) if now is None else now
    out["as_of"] = datetime.fromtimestamp(now, timezone.utc).isoformat()
    r0, b0 = now - recent_minutes * 60, now - baseline_minutes * 60
    base_hr = [bpm for t, bpm, act in hr if b0 <= t <= now and not act]
    recent_hr = [bpm for t, bpm, act in hr if r0 <= t <= now and not act]
    if len(base_hr) >= min_baseline_hr and len(recent_hr) >= min_recent_hr:
        out["hr_term"] = _clamp((statistics.median(recent_hr) - _percentile([float(b) for b in base_hr], 0.10)) / hr_scale_bpm)
    base_v = [v for t, v in hrv if b0 <= t <= now]
    recent_v = [v for t, v in hrv if r0 <= t <= now]
    if len(base_v) >= 5 and len(recent_v) >= 2:
        base_med = statistics.median(base_v)
        out["hrv_term"] = _clamp((base_med - statistics.median(recent_v)) / (0.5 * base_med))
    terms = [out["hr_term"], out["hrv_term"]]
    if terms[0] is not None and terms[1] is not None:
        out["stress_score"] = round(0.6 * terms[0] + 0.4 * terms[1], 4)
    elif any(t is not None for t in terms):
        out["stress_score"] = round(next(t for t in terms if t is not None), 4)
    out["reason"] = "computed" if out["stress_score"] is not None else "not enough recent samples"
    out["samples"] = {"baseline_hr": len(base_hr), "recent_hr": len(recent_hr), "baseline_hrv": len(base_v), "recent_hrv": len(recent_v)}
    return out


class BodySignals:
    """Wearable adapter: export -> stress_score -> Harmonia biological_state -> non-critical suppression."""

    def __init__(self, membrane: Any, reader: GadgetbridgeReader):
        self.membrane, self.reader = membrane, reader
        self.last: dict[str, Any] | None = None

    def ingest(self, now: float | None = None, *, actor: str = "harmonia") -> dict[str, Any]:
        result = compute_stress(self.reader.read(), now)
        self.last = result
        score = result["stress_score"]
        result["high_stress"] = bool(score is not None and score >= _HIGH_STRESS_THRESHOLD)
        result["suppressing_non_critical"] = result["high_stress"]
        if score is None:  # 3B: no data, no inference, no state change
            return result
        self.membrane.set_biological_state(stress_score=score, actor=actor)
        if result["high_stress"]:
            why = f"Your wearable reads high stress ({score:.2f}), so non-critical nudges are waiting until it eases."
        else:
            why = f"Your wearable reads stress {score:.2f}, so nudges follow your normal budget."
        result["provenance_id"] = log_provenance(self.membrane, "body:stress", why, "body.stress",
                                                 [{"stress_score": score, "high": result["high_stress"]}])
        return result

    def submit(self, raw_proposal: dict[str, Any], *, actor: str = "hive") -> dict[str, Any]:
        """Submit through the Membrane, which batches every non-critical Proposal while stress is high."""
        res = self.membrane.submit(raw_proposal, actor=actor)
        stress = self.membrane.biological_state().get("stress_score")
        res["suppressed_by_stress"] = bool(stress is not None and stress >= _HIGH_STRESS_THRESHOLD and res["decision"] == "batched")
        return res

    def export_summary(self, route_name: str, data_class: str | None = "P0", *, is_local: bool) -> dict[str, Any]:
        """The only way aggregates may leave this module; remote routes are refused by the P0 gate (M2)."""
        check_egress(route_name, data_class, is_local=is_local, membrane=self.membrane)
        if self.last is None:
            raise LookupError("no stress summary yet; call ingest() first")
        return {k: self.last[k] for k in ("stress_score", "as_of", "reason") if k in self.last} | {"data_class": "P0"}
