"""Spawn-process worker for the concurrent hash-chain test (imports only the ledger, stays light).

Charter §12 module header values below. No network, no paid spend.
"""
from __future__ import annotations

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

try:
    from .sqlite_ledger import SqliteUsageLedger
except ImportError:  # spawned child imported us as a top-level module
    from sqlite_ledger import SqliteUsageLedger  # type: ignore


def worker_main(db_path: str, idx: int, rounds: int, gate, results) -> None:
    """Wait on the shared start gate, then reserve+settle ``rounds`` times (2 entries each)."""
    ledger = SqliteUsageLedger(db_path, busy_timeout_ms=60_000)
    gate.wait(60)
    committed = 0
    try:
        for i in range(rounds):
            key = f"w{idx}-r{i}"
            ledger.reserve(key, 0.01, purpose="spawn-test")
            ledger.settle(key, 0.005)
            committed += 2
        results.put((idx, committed, None))
    except Exception as exc:  # noqa: BLE001 - report to parent instead of dying silently
        results.put((idx, committed, repr(exc)))
