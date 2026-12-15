"""W08 local data operations. Trusted host binds, producer supplies only plain data."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType

from scaffold.runner import file_primitives as files, stage_receipt as stage
from scaffold.runner.file_primitives import _require

OPERATIONS = MappingProxyType({
    "data_csv": "HIVE-070", "data_json": "HIVE-070", "data_active": "HIVE-141",
    "data_shop": "HIVE-143", "data_validate": "HIVE-145", "data_join": "HIVE-146",
    "data_summary": "HIVE-147",
})
SQL_ROOT = Path(__file__).resolve().parents[2] / "evals/hive_sql"
SHOP = SQL_ROOT / "data/shop.sqlite"
SHOP_SHA = "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
CHECKER_SHA = "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac"
FIELDS = ("customer_id", "order_count", "tier")
MAX_ROWS, MAX_BYTES = 256, 65536
Rows = tuple[tuple[int, int, str | None], ...]
Pairs = tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class Summary:
    customers: int
    orders: int
    zero: int
    minimum: int
    maximum: int
    mean: Fraction
    median: Fraction


@dataclass(frozen=True, slots=True)
class Result:
    capability: str
    operation: str
    value: Rows | Pairs | Summary | bytes


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def input_digest(directory: Path, request: dict, payload: bytes = b"") -> str:
    """Trusted driver only. Approve the operation and exact input bytes independently."""
    fixture = SHOP_SHA if request["operation"] == "data_shop" else None
    return _sha(_encode(dict(scope=directory.name, request=request, fixture=fixture, payload_sha256=_sha(payload))))


def _integer(text):
    _require(re.fullmatch(r"0|[1-9][0-9]{0,5}", text))
    return int(text)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _parse(raw):
    # The finite schema needs no escapes, signed values, floats or deep nesting.
    _require(re.fullmatch(rb'[a-z0-9_{}\[\],:" \t\n\r]+', raw))
    depth, quoted = 0, False
    for char in raw:
        if char == ord('"'):
            quoted = not quoted
        elif not quoted:
            depth += (char in b"[{") - (char in b"]}")
            _require(0 <= depth <= 3)
    return json.loads(raw.decode("ascii"), object_pairs_hook=_unique, parse_int=_integer,
                      parse_float=_integer, parse_constant=_integer)


def _id(key):
    _require(type(key) is int and 1 <= key <= 999999)


def _tier(value):
    _require(value in (None, "basic", "plus"))


def _validate(rows):
    _require(1 <= len(rows) <= MAX_ROWS)
    seen = set()
    for key, count, tier in rows:
        _id(key)
        _tier(tier)
        _require(key not in seen and type(count) is int and 0 <= count <= MAX_ROWS)
        seen.add(key)
    return tuple(rows)


def _json_rows(raw):
    items = _parse(raw)
    _require(type(items) is list and len(items) <= MAX_ROWS)
    rows = []
    for item in items:
        _require(type(item) is dict and item.keys() == set(FIELDS))
        rows.append(tuple(item[field] for field in FIELDS))
    return _validate(rows)


def _to_csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def _csv_rows(raw):
    reader = csv.reader(io.StringIO(raw.decode("ascii"), newline=""), strict=True)
    _require(next(reader) == list(FIELDS))
    rows = []
    for key, count, tier in reader:
        _require(len(rows) < MAX_ROWS)
        rows.append((_integer(key), _integer(count), tier or None))
    result = _validate(rows)
    _require(raw == _to_csv(result))
    return result


def _join(raw):
    obj = _parse(raw)
    _require(type(obj) is dict and obj.keys() == {"customers", "orders"})

    def index(name, fields, check):
        items = obj[name]
        _require(type(items) is list and len(items) <= MAX_ROWS)
        found = {}
        for item in items:
            _require(type(item) is dict and item.keys() == set(fields))
            key, value = (item[k] for k in fields)
            _id(key)
            check(value)
            _require(found.setdefault(key, value) == value)
        return found

    customers = index("customers", ("customer_id", "tier"), _tier)
    orders = index("orders", ("order_id", "customer_id"), _id)
    counts = Counter(orders.values())
    _require(counts.keys() <= customers.keys())
    rows = _validate([(key, counts[key], customers[key]) for key in sorted(customers)])
    _require(len(rows) == len(customers) and sum(n for _, n, _ in rows) == len(orders))
    return rows


def _transform(op, raw):
    if op == "data_join":
        return _join(raw)
    if op == "data_json":
        rows = _csv_rows(raw)
        result = _encode([dict(zip(FIELDS, row)) for row in rows])
        _require(len(result) <= MAX_BYTES and _encode(_json_rows(result)) == _encode(rows))
        return result
    rows = _json_rows(raw)
    if op == "data_validate":
        return rows
    if op == "data_csv":
        result = _to_csv(rows)
        _require(len(result) <= MAX_BYTES and _encode(_csv_rows(result)) == _encode(rows))
        return result
    if op == "data_active":
        return tuple(sorted((r for r in rows if r[1]), key=lambda r: (-r[1], r[0])))
    _require(op == "data_summary")
    counts = sorted(n for _, n, _ in rows)
    size, total = len(counts), sum(counts)
    median = Fraction(counts[(size - 1) // 2] + counts[size // 2], 2)
    return Summary(size, total, counts.count(0), counts[0], counts[-1], Fraction(total, size), median)


def _fixture():
    stage._directory(SHOP.parent)
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            SHOP.with_name(SHOP.name + suffix).lstat()
        except FileNotFoundError:
            continue
        raise ValueError
    identity = files._regular(SHOP, MAX_BYTES)
    _require(_sha(files._read(SHOP, identity)) == SHOP_SHA)
    return identity


def _shop(check):
    # Only this fixed, reviewed operation reaches the existing read-only SQL owner.
    checker = SQL_ROOT / "sqlcheck.py"
    stage._directory(SQL_ROOT)
    _require(_sha(files._read(checker, files._regular(checker, MAX_BYTES))) == CHECKER_SHA)
    from evals.hive_sql import sqlcheck
    _require(Path(sqlcheck.__file__).resolve() == checker)
    check()
    original = _fixture()

    def query(statement, width):
        check()
        _require(_fixture() == original)
        check()
        result = sqlcheck.run_readonly(SHOP, statement)
        check()
        _require(_fixture() == original and type(result) is list and len(result) <= MAX_ROWS)
        for row in result:
            _require(type(row) is list and len(row) == width and all(type(v) is int for v in row))
        return result

    actual = query("SELECT c.id, COUNT(o.id) FROM customers c LEFT JOIN orders o "
                   "ON c.id = o.customer_id GROUP BY c.id ORDER BY COUNT(o.id) DESC, c.id ASC LIMIT 257", 2)
    customers = query("SELECT id FROM customers LIMIT 257", 1)
    orders = query("SELECT id, customer_id FROM orders LIMIT 257", 2)
    for table in (customers, orders):
        for row in table:
            for key in row:
                _id(key)
        _require(len({row[0] for row in table}) == len(table))
    counts = dict.fromkeys((key for key, in customers), 0)
    for _, key in orders:
        _require(key in counts)
        counts[key] += 1
    expected = sorted(counts.items(), key=lambda row: (-row[1], row[0]))
    result = tuple(map(tuple, actual))
    _require(counts and result == tuple(expected) and sum(n for _, n in result) == len(orders))
    return result


def _scope(directory):
    info = files._identity(stage._directory(directory))
    _require(str(directory.resolve(strict=True)) == str(directory) and not any(directory.iterdir()))
    return info


class DataHost(files.FileHost):
    """Single trusted driver, stable checkout and exclusive empty private child."""

    def bind_data(self, *, directory: Path, grant: stage.Grant):
        try:
            _require(type(grant) is stage.Grant and grant.vault_ref is None
                     and type(directory) is type(self._root) and str(directory.parent) == str(self._root)
                     and re.fullmatch(r"data-[a-f0-9]{16}", directory.name)
                     and type(grant.destination) is type(directory) and str(grant.destination) == str(directory / "result")
                     and type(grant.operation) is str and grant.operation in OPERATIONS
                     and type(grant.work_id) is str and re.fullmatch(r"HX-[A-Z0-9][A-Z0-9_-]{0,70}", grant.work_id)
                     and type(grant.input_digest) is str and re.fullmatch("[a-f0-9]{64}", grant.input_digest))
            approved = dict(operation=grant.operation, work_id=grant.work_id, capability=OPERATIONS[grant.operation])
            self._check(grant)
            original = _scope(directory)
        except Exception:
            raise ValueError("invalid data binding") from None

        def submit(request, payload=b""):
            deadline = time.monotonic_ns() + 10_000_000_000

            def check():
                _require(_scope(directory) == original)
                self._check(grant)
                _require(time.monotonic_ns() < deadline)

            try:
                _require(files._matches(request, approved) and type(payload) is bytes and len(payload) <= MAX_BYTES)
                shop = grant.operation == "data_shop"
                _require(shop == (payload == b"") and grant.input_digest == input_digest(directory, approved, payload))
                check()
                self._permit(grant)
                check()
                value = _shop(check) if shop else _transform(grant.operation, payload)
                check()
                return Result(approved["capability"], grant.operation, value)
            except Exception:
                return "denied"

        return submit
