"""Local P0 personal finance core: integer-cents envelopes, atomic CSV import, reconciliation.

Wave 4 (W4-6):
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P0" (strictly local SQLite WAL; never leaves this device)
- NETWORK_ALLOWED = False (zero network imports, zero bank feeds)
- POSTING_ALLOWED = False (read/plan/reconcile only; never moves money or posts externally)
- Never touches Q6 stubs (RewardPolicy / LedgerSplit).
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
NETWORK_ALLOWED = False
POSTING_ALLOWED = False

MAX_ABS_CENTS = 10**11  # $1,000,000,000.00
DEFAULT_CSV_MAX_BYTES = 524_288
DEFAULT_CSV_MAX_ROWS = 5_000
_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_DECIMAL_STR_RE = re.compile(r"^[+-]?\d{1,12}(?:\.\d{1,2})?$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_REQUIRED_CSV_HEADERS = ("date", "description", "amount")
_ALLOWED_CSV_HEADERS = frozenset(
    {"date", "description", "amount", "envelope_id", "external_id", "account_name"}
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS envelopes (
    profile           TEXT NOT NULL,
    envelope_id       TEXT NOT NULL,
    name              TEXT NOT NULL,
    monthly_cap_cents INTEGER NOT NULL,
    created_at        REAL NOT NULL,
    PRIMARY KEY (profile, envelope_id)
);

CREATE TABLE IF NOT EXISTS transactions (
    profile           TEXT NOT NULL,
    tx_id             TEXT NOT NULL,
    account_name      TEXT NOT NULL DEFAULT 'default',
    tx_date           TEXT NOT NULL,
    description       TEXT NOT NULL,
    amount_cents      INTEGER NOT NULL,
    envelope_id       TEXT,
    external_id       TEXT NOT NULL DEFAULT '',
    dedup_hash        TEXT NOT NULL,
    source_csv_sha256 TEXT NOT NULL,
    imported_at       REAL NOT NULL,
    PRIMARY KEY (profile, tx_id),
    UNIQUE (profile, dedup_hash)
);

CREATE TABLE IF NOT EXISTS reconciliations (
    profile                TEXT NOT NULL,
    rec_id                 TEXT NOT NULL,
    account_name           TEXT NOT NULL,
    opening_cents          INTEGER NOT NULL,
    closing_cents          INTEGER NOT NULL,
    computed_closing_cents INTEGER NOT NULL,
    difference_cents       INTEGER NOT NULL,
    balanced               INTEGER NOT NULL CHECK (balanced IN (0, 1)),
    tx_count               INTEGER NOT NULL,
    created_at             REAL NOT NULL,
    PRIMARY KEY (profile, rec_id)
);
"""


def _check_safe_sqlite_path(path: Path) -> None:
    from scaffold.v4_governance.sqlite_ledger import assert_local_sqlite_path
    from scaffold.v4_governance.trust_ladder import _is_link

    for ancestor in (path, *path.parents):
        if ancestor.is_symlink() or (ancestor.exists() and _is_link(ancestor)):
            raise ValueError(f"refusing symlink or junction path: {ancestor}")
    assert_local_sqlite_path(path)
    for suffix in ("-wal", "-shm"):
        side = Path(f"{path}{suffix}")
        if side.is_symlink() or (side.exists() and _is_link(side)):
            raise ValueError(f"refusing symlink or junction sidecar: {side}")


def _clean_text(value: Any, field: str, *, max_len: int = 200, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{field} contains invalid UTF-8") from exc
    if _CTRL_RE.search(value):
        raise ValueError(f"{field} must not contain control characters")
    cleaned = value.strip()
    if not allow_empty and not cleaned:
        raise ValueError(f"{field} must not be empty")
    if len(cleaned) > max_len:
        raise ValueError(f"{field} exceeds {max_len} characters")
    return cleaned


def _clean_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ValueError(f"{field} must be 1-96 safe ASCII characters")
    return value


def _clean_date(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ISO_DATE_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be YYYY-MM-DD")
    cleaned = value.strip()
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid calendar date: {cleaned}") from exc
    return cleaned


def _clean_month(value: Any, field: str = "month") -> str:
    if not isinstance(value, str) or not _MONTH_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be YYYY-MM (01..12)")
    return value.strip()


def parse_exact_cents(raw: Any, field: str = "cents") -> int:
    """Parse strict integer cents only (rejects strings, floats, booleans, and out-of-range values)."""
    if type(raw) is not int:
        raise ValueError(f"{field} must be an exact integer count of cents")
    if abs(raw) > MAX_ABS_CENTS:
        raise ValueError(f"{field} exceeds supported cent range")
    return raw


def parse_dollar_amount_to_cents(raw: Any, field: str = "amount") -> int:
    """Parse a CSV decimal dollar string (<= 2 decimal places) into exact integer cents.

    Rejects booleans, floats, ints, scientific notation, currency symbols, > 2 dp,
    and values outside [-MAX_ABS_CENTS, MAX_ABS_CENTS].
    """
    if not isinstance(raw, str):
        raise ValueError(f"{field} must be a decimal dollar string with at most 2 decimal places")
    text = raw.strip()
    if not _DECIMAL_STR_RE.fullmatch(text):
        raise ValueError(f"{field} must be a plain decimal string with at most 2 decimal places")
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"{field} is not a valid decimal") from exc
    if not dec.is_finite():
        raise ValueError(f"{field} must be finite")
    scaled = dec * Decimal(100)
    if scaled != scaled.to_integral_value():
        raise ValueError(f"{field} has more than 2 decimal places")
    cents = int(scaled)
    if abs(cents) > MAX_ABS_CENTS:
        raise ValueError(f"{field} exceeds supported cent range")
    return cents


# Backwards-compatible alias for dollar-string parsing.
parse_cents = parse_dollar_amount_to_cents


class LocalFinanceStore:
    """Strictly local P0 SQLite WAL store for envelopes, CSV transactions, and reconciliations."""

    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time):
        raw_path = Path(path)
        _check_safe_sqlite_path(raw_path)
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        _check_safe_sqlite_path(raw_path)
        self.path = raw_path
        self._clock = clock
        init_conn = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        try:
            mode = init_conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError(f"WAL mode unavailable on {self.path} (got {mode!r})")
            init_conn.executescript(_SCHEMA)
            cols = {str(r[1]) for r in init_conn.execute("PRAGMA table_info(transactions)").fetchall()}
            if "account_name" not in cols:
                init_conn.execute("ALTER TABLE transactions ADD COLUMN account_name TEXT NOT NULL DEFAULT 'default'")
        finally:
            init_conn.close()

    def current_month(self) -> str:
        return datetime.fromtimestamp(self._clock(), tz=timezone.utc).strftime("%Y-%m")

    @contextmanager
    def _tx(self, guard, *, write: bool = True):
        """PlayStore lock discipline: readers release DB before taking server-wide profile guard."""
        _check_safe_sqlite_path(self.path)
        conn = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.create_function(
            "uni_fold",
            1,
            lambda s: " ".join(s.casefold().split()) if isinstance(s, str) else "",
        )
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
                if not write:
                    conn.execute("COMMIT")
                with guard:
                    if write:
                        conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def upsert_envelope(
        self,
        profile: str,
        *,
        envelope_id: Any,
        name: Any,
        monthly_cap_cents: Any,
        guard=nullcontext(),
    ) -> dict[str, Any]:
        eid = _clean_id(envelope_id, "envelope_id")
        ename = _clean_text(name, "name", max_len=80)
        cap = parse_exact_cents(monthly_cap_cents, "monthly_cap_cents")
        if cap < 0:
            raise ValueError("monthly_cap_cents must be non-negative")
        now = self._clock()
        with self._tx(guard) as conn:
            conn.execute(
                "INSERT INTO envelopes (profile, envelope_id, name, monthly_cap_cents, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(profile, envelope_id) DO UPDATE SET name=excluded.name, "
                "monthly_cap_cents=excluded.monthly_cap_cents",
                (profile, eid, ename, cap, now),
            )
        return {
            "data_class": DATA_CLASS_MAX,
            "envelope_id": eid,
            "name": ename,
            "monthly_cap_cents": cap,
            "created_at": now,
        }

    def import_csv(
        self,
        profile: str,
        csv_text: Any,
        *,
        account_name: Any = "default",
        max_bytes: int = DEFAULT_CSV_MAX_BYTES,
        max_rows: int = DEFAULT_CSV_MAX_ROWS,
        guard=nullcontext(),
    ) -> dict[str, Any]:
        default_acct = " ".join(_clean_text(account_name, "account_name", max_len=80).split())
        if not isinstance(csv_text, str):
            raise ValueError("csv_text must be a string")
        try:
            raw_bytes = csv_text.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("csv_text contains invalid UTF-8") from exc
        if len(raw_bytes) > max_bytes:
            raise ValueError(f"csv_text exceeds {max_bytes} bytes")
        if not raw_bytes.strip():
            raise ValueError("csv_text must not be empty")
        csv_sha256 = hashlib.sha256(raw_bytes).hexdigest()

        parsed_rows: list[tuple[str, str, str, int, str | None, str, str]] = []
        occ_counts: dict[tuple[str, str, str, int], int] = {}
        try:
            reader = csv.reader(io.StringIO(csv_text, newline=""))
            try:
                header_row = next(reader)
            except StopIteration as exc:
                raise ValueError("csv_text is missing a header row") from exc
            headers = [_clean_text(h, "header", max_len=40).lower() for h in header_row]
            if len(set(headers)) != len(headers):
                raise ValueError("csv_text contains duplicate header columns")
            extra = set(headers) - _ALLOWED_CSV_HEADERS
            if extra:
                raise ValueError(f"unsupported CSV columns: {sorted(extra)}")
            missing = [h for h in _REQUIRED_CSV_HEADERS if h not in headers]
            if missing:
                raise ValueError(f"missing required CSV columns: {missing}")

            for idx, row in enumerate(reader, start=2):
                if not row or (len(row) == 1 and not row[0].strip()):
                    continue
                if len(parsed_rows) >= max_rows:
                    raise ValueError(f"csv_text exceeds {max_rows} rows")
                if len(row) != len(headers):
                    raise ValueError(f"CSV row {idx} has {len(row)} columns, expected {len(headers)}")
                mapping = dict(zip(headers, row))
                raw_acct = mapping.get("account_name", "").strip()
                row_acct = " ".join(_clean_text(raw_acct, f"row {idx}.account_name", max_len=80).split()) if raw_acct else default_acct
                row_acct_norm = row_acct.casefold()
                tx_date = _clean_date(mapping["date"], f"row {idx}.date")
                desc = _clean_text(mapping["description"], f"row {idx}.description", max_len=240)
                amount_cents = parse_dollar_amount_to_cents(mapping["amount"], f"row {idx}.amount")
                env_raw = mapping.get("envelope_id", "").strip()
                env_id = _clean_id(env_raw, f"row {idx}.envelope_id") if env_raw else None
                ext_raw = mapping.get("external_id", "").strip()
                ext_id = _clean_id(ext_raw, f"row {idx}.external_id") if ext_raw else ""
                if ext_id:
                    # Minor 9: amended bank rows sharing an external_id on the same account do not import twice.
                    dedup_hash = hashlib.sha256(
                        f"ext:{row_acct_norm}|{ext_id}".encode("utf-8")
                    ).hexdigest()
                else:
                    # B1: preserve genuine identical repeat purchases within one CSV via per-file occurrence index;
                    # re-importing the same file yields the same hashes and skips every row.
                    desc_norm = " ".join(desc.casefold().split())
                    occ_key = (row_acct_norm, tx_date, desc_norm, amount_cents)
                    occ = occ_counts.get(occ_key, 0)
                    occ_counts[occ_key] = occ + 1
                    dedup_hash = hashlib.sha256(
                        f"row:{row_acct_norm}|{tx_date}|{desc_norm}|{amount_cents}|occ:{occ}".encode("utf-8")
                    ).hexdigest()
                parsed_rows.append((row_acct, tx_date, desc, amount_cents, env_id, ext_id, dedup_hash))
        except csv.Error as exc:
            raise ValueError(f"malformed CSV: {exc}") from exc

        now = self._clock()
        imported = 0
        skipped = 0
        imported_total_cents = 0
        with self._tx(guard) as conn:
            known_envs = {
                str(r["envelope_id"])
                for r in conn.execute("SELECT envelope_id FROM envelopes WHERE profile=?", (profile,))
            }
            for _row_acct, tx_date, desc, amount_cents, env_id, ext_id, dedup_hash in parsed_rows:
                if env_id is not None and env_id not in known_envs:
                    raise ValueError(f"unknown envelope_id: {env_id}")
            for row_acct, tx_date, desc, amount_cents, env_id, ext_id, dedup_hash in parsed_rows:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO transactions ("
                    "profile, tx_id, account_name, tx_date, description, amount_cents, envelope_id, "
                    "external_id, dedup_hash, source_csv_sha256, imported_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        profile,
                        f"tx_{uuid.uuid4().hex[:16]}",
                        row_acct,
                        tx_date,
                        desc,
                        amount_cents,
                        env_id,
                        ext_id,
                        dedup_hash,
                        csv_sha256,
                        now,
                    ),
                )
                if cur.rowcount == 1:
                    imported += 1
                    imported_total_cents += amount_cents
                else:
                    skipped += 1

        return {
            "data_class": DATA_CLASS_MAX,
            "posted": False,
            "account_name": default_acct,
            "imported": imported,
            "skipped_duplicates": skipped,
            "total_amount_cents": imported_total_cents,
            "csv_sha256": csv_sha256,
        }

    def envelope_summary(
        self,
        profile: str,
        *,
        month: str | None = None,
        guard=nullcontext(),
    ) -> list[dict[str, Any]]:
        period = self.current_month() if month is None else _clean_month(month, "month")
        with self._tx(guard, write=False) as conn:
            envs = conn.execute(
                "SELECT envelope_id, name, monthly_cap_cents, created_at "
                "FROM envelopes WHERE profile=? ORDER BY envelope_id ASC",
                (profile,),
            ).fetchall()
            tx_rows = conn.execute(
                "SELECT envelope_id, amount_cents FROM transactions "
                "WHERE profile=? AND substr(tx_date, 1, 7)=?",
                (profile, period),
            ).fetchall()
        by_env: dict[str, list[int]] = {}
        for row in tx_rows:
            eid = row["envelope_id"]
            if eid is not None:
                by_env.setdefault(str(eid), []).append(int(row["amount_cents"]))
        out: list[dict[str, Any]] = []
        for e in envs:
            eid = str(e["envelope_id"])
            cap = int(e["monthly_cap_cents"])
            amounts = by_env.get(eid, [])
            net = sum(amounts)
            spent = sum(-a for a in amounts if a < 0)
            inflow = sum(a for a in amounts if a > 0)
            out.append(
                {
                    "envelope_id": eid,
                    "name": str(e["name"]),
                    "month": period,
                    "monthly_cap_cents": cap,
                    "net_cents": net,
                    "spent_cents": spent,
                    "inflow_cents": inflow,
                    "remaining_cents": cap + net,
                    "tx_count": len(amounts),
                }
            )
        return out

    def reconcile(
        self,
        profile: str,
        *,
        account_name: Any,
        opening_cents: Any,
        closing_cents: Any,
        date_from: str | None = None,
        date_to: str | None = None,
        guard=nullcontext(),
    ) -> dict[str, Any]:
        acct = " ".join(_clean_text(account_name, "account_name", max_len=80).split())
        acct_norm = acct.casefold()
        opening = parse_exact_cents(opening_cents, "opening_cents")
        closing = parse_exact_cents(closing_cents, "closing_cents")
        d_from = _clean_date(date_from, "date_from") if date_from is not None else None
        d_to = _clean_date(date_to, "date_to") if date_to is not None else None
        if d_from and d_to and d_from > d_to:
            raise ValueError("date_from must not be after date_to")

        clauses = ["profile=?", "uni_fold(account_name)=?"]
        params: list[Any] = [profile, acct_norm]
        if d_from is not None:
            clauses.append("tx_date>=?")
            params.append(d_from)
        if d_to is not None:
            clauses.append("tx_date<=?")
            params.append(d_to)
        where_sql = " AND ".join(clauses)
        rec_id = f"rec_{uuid.uuid4().hex[:16]}"
        now = self._clock()
        with self._tx(guard) as conn:
            rows = conn.execute(f"SELECT amount_cents FROM transactions WHERE {where_sql}", params).fetchall()
            net = sum(int(r["amount_cents"]) for r in rows)
            computed = opening + net
            diff = closing - computed
            balanced = diff == 0
            conn.execute(
                "INSERT INTO reconciliations ("
                "profile, rec_id, account_name, opening_cents, closing_cents, "
                "computed_closing_cents, difference_cents, balanced, tx_count, created_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (profile, rec_id, acct, opening, closing, computed, diff, 1 if balanced else 0, len(rows), now),
            )
        return {
            "data_class": DATA_CLASS_MAX,
            "posted": False,
            "rec_id": rec_id,
            "account_name": acct,
            "opening_cents": opening,
            "closing_cents": closing,
            "computed_closing_cents": computed,
            "difference_cents": diff,
            "balanced": balanced,
            "tx_count": len(rows),
            "created_at": now,
        }

    def export_profile(self, profile: str, *, guard=nullcontext()) -> dict[str, Any]:
        with self._tx(guard, write=False) as conn:
            envelopes = [
                dict(r)
                for r in conn.execute(
                    "SELECT envelope_id, name, monthly_cap_cents, created_at "
                    "FROM envelopes WHERE profile=? ORDER BY envelope_id ASC",
                    (profile,),
                )
            ]
            transactions = [
                dict(r)
                for r in conn.execute(
                    "SELECT tx_id, account_name, tx_date, description, amount_cents, envelope_id, external_id, "
                    "dedup_hash, source_csv_sha256, imported_at "
                    "FROM transactions WHERE profile=? ORDER BY tx_date ASC, tx_id ASC",
                    (profile,),
                )
            ]
            reconciliations = [
                {**dict(r), "balanced": bool(r["balanced"])}
                for r in conn.execute(
                    "SELECT rec_id, account_name, opening_cents, closing_cents, "
                    "computed_closing_cents, difference_cents, balanced, tx_count, created_at "
                    "FROM reconciliations WHERE profile=? ORDER BY created_at ASC, rec_id ASC",
                    (profile,),
                )
            ]
        return {
            "data_class": DATA_CLASS_MAX,
            "posted": False,
            "envelopes": envelopes,
            "transactions": transactions,
            "reconciliations": reconciliations,
        }

    def forget_profile(self, profile: str, *, guard=nullcontext()) -> None:
        with self._tx(guard) as conn:
            for table in ("transactions", "envelopes", "reconciliations"):
                conn.execute(f"DELETE FROM {table} WHERE profile=?", (profile,))
