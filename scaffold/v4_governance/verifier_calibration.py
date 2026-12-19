"""W04b: exact Clopper-Pearson verifier calibration (Spec v4 sec 6.4 / DEC-15). Pure stdlib."""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import stat
import time
from pathlib import Path

from .sqlite_ledger import assert_local_sqlite_path

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
STAGE_5PCT_FLOOR = 59
STAGE_1PCT_FLOOR = 299
CONFIDENCE_DEFAULT = 0.95


def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks or Windows junctions/reparse points and directories."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for p in (path, *path.parents):
        st = None
        try:
            st = os.lstat(p)
        except OSError:
            st = None
        is_reparse = bool(st is not None and (stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr)))
        if is_reparse or os.path.islink(p):
            raise PermissionError(f"symlink/junction refused: {p}")
    if path.exists() and path.is_dir():
        raise ValueError(f"db_path points to a directory: {path}")


def _log_cdf(k: int, n: int, p: float) -> float:
    """log P(X <= k | n, p) via log-sum-exp; 0 < p < 1."""
    lp, lq = math.log(p), math.log1p(-p)
    base = math.lgamma(n + 1)
    terms = [base - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
             for i in range(k + 1)]
    m = max(terms)
    return m + math.log(sum(math.exp(t - m) for t in terms))


def clopper_pearson_upper(errors: int, n: int, *, confidence: float = CONFIDENCE_DEFAULT) -> float:
    """Exact one-sided upper bound on the binomial error probability."""
    if not _is_int(errors) or not _is_int(n):
        raise ValueError("errors and n must be ints")
    if errors < 0 or n < 0 or errors > n:
        raise ValueError("require 0 <= errors <= n")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be in (0, 1)")
    alpha = 1.0 - confidence
    if n == 0 or errors == n:
        return 1.0
    if errors == 0:
        return 1.0 - alpha ** (1.0 / n)
    target = math.log(alpha)
    lo, hi = 0.0, 1.0  # CDF is decreasing in p; find p where CDF == alpha
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if _log_cdf(errors, n, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return hi


_SCHEMA = """
CREATE TABLE IF NOT EXISTS verifiers(
  verifier_id TEXT PRIMARY KEY, kind TEXT NOT NULL, model_family TEXT NOT NULL, exact INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS adjudications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  verifier_id TEXT NOT NULL REFERENCES verifiers(verifier_id),
  case_id TEXT NOT NULL, builder_family TEXT NOT NULL,
  verifier_verdict INTEGER NOT NULL, ground_truth INTEGER NOT NULL, ts_utc REAL NOT NULL,
  UNIQUE(verifier_id, case_id));
"""


class VerifierCalibrationStore:
    def __init__(self, db_path: str | Path, *, busy_timeout_ms: int = 30000):
        assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        _reject_links(self.path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        conn = self._connect()
        try:
            if str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path}")
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=self.busy_timeout_ms / 1000.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _write(self, fn):
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                out = fn(conn)
                conn.execute("COMMIT")
                return out
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def _read(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        conn = self._connect()
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    def register_verifier(self, verifier_id: str, *, kind: str, model_family: str, exact: bool = True) -> dict:
        def tx(c):
            c.execute("INSERT OR REPLACE INTO verifiers VALUES(?,?,?,?)",
                      (verifier_id, kind, model_family, int(bool(exact))))
        self._write(tx)
        return {"verifier_id": verifier_id, "kind": kind, "model_family": model_family, "exact": bool(exact)}

    def record_adjudication(self, verifier_id: str, *, case_id: str, builder_family: str,
                            verifier_verdict: bool, ground_truth: bool, ts_utc: float | None = None) -> dict:
        if not isinstance(verifier_verdict, bool) or not isinstance(ground_truth, bool):
            raise ValueError("verifier_verdict and ground_truth must be bool")
        ts = time.time() if ts_utc is None else float(ts_utc)

        def tx(c):
            v = c.execute("SELECT * FROM verifiers WHERE verifier_id=?", (verifier_id,)).fetchone()
            if v is None:
                raise KeyError(verifier_id)
            if not v["exact"]:
                b, m = builder_family.strip().lower(), v["model_family"].strip().lower()
                if not b or not m or b == m:
                    raise PermissionError("verifier_not_independent")
            try:
                c.execute("INSERT INTO adjudications(verifier_id,case_id,builder_family,verifier_verdict,"
                          "ground_truth,ts_utc) VALUES(?,?,?,?,?,?)",
                          (verifier_id, case_id, builder_family, int(verifier_verdict), int(ground_truth), ts))
            except sqlite3.IntegrityError:
                raise ValueError("duplicate_case_adjudication") from None
        self._write(tx)
        return {"verifier_id": verifier_id, "case_id": case_id, "builder_family": builder_family,
                "verifier_verdict": verifier_verdict, "ground_truth": ground_truth, "ts_utc": ts,
                "false_accept": verifier_verdict and not ground_truth}

    def calibration_report(self, verifier_id: str, *, confidence: float = CONFIDENCE_DEFAULT) -> dict:
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            try:
                vr = conn.execute("SELECT * FROM verifiers WHERE verifier_id=?", (verifier_id,)).fetchone()
                if vr is None:
                    raise KeyError(verifier_id)
                rows = conn.execute("SELECT * FROM adjudications WHERE verifier_id=? ORDER BY case_id", (verifier_id,)).fetchall()
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        vfam = vr["model_family"].strip().lower()
        is_exact = bool(vr["exact"])
        n_acc = sum(1 for r in rows if r["verifier_verdict"] == 1)
        n_fa = sum(1 for r in rows if r["verifier_verdict"] == 1 and r["ground_truth"] == 0)
        ub = clopper_pearson_upper(n_fa, n_acc, confidence=confidence)
        independent_ok = True if is_exact else all(
            (b := r["builder_family"].strip().lower()) and vfam and b != vfam for r in rows)
        rep = {
            "verifier_id": verifier_id, "confidence": confidence, "n_total": len(rows),
            "n_accepts": n_acc, "n_false_accepts": n_fa, "upper_error_bound": ub,
            "stage_5pct_passed": bool(independent_ok and n_acc >= STAGE_5PCT_FLOOR and ub <= 0.05),
            "stage_1pct_passed": bool(independent_ok and n_acc >= STAGE_1PCT_FLOOR and ub <= 0.01),
            "independent_family_ok": independent_ok,
        }
        canon = json.dumps(rep, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        rep["receipt_sha256"] = hashlib.sha256(canon.encode("utf-8")).hexdigest()
        return rep

    def list_verifiers(self) -> list[dict]:
        return [{"verifier_id": r["verifier_id"], "kind": r["kind"], "model_family": r["model_family"],
                 "exact": bool(r["exact"])}
                for r in self._read("SELECT * FROM verifiers ORDER BY verifier_id")]
