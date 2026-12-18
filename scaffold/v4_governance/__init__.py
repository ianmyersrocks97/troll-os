"""V4 governance delta (Delegate B): ledger, trust ladder, VRAM broker, episodes/reports, doctor.

Charter §12 module header. Exports resolve lazily so a spawn worker importing only the ledger
does not pay for cryptography.
"""
from __future__ import annotations

import importlib

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

_EXPORTS = {
    "sqlite_ledger": ("SqliteUsageLedger", "LedgerUnavailableError", "BudgetExceededError",
                      "ReservationStateError", "DRIVE_REMOTE", "assert_local_sqlite_path",
                      "is_container_mounted_path"),
    "trust_ladder": ("Ed25519Signer", "Ed25519Verifier", "TrustRegistry", "StoreWriteRejected",
                     "UnsignedWriteError", "BadSignatureError", "KeyPathRefused", "StaleWriteError",
                     "LEVELS", "DEMOTING_OUTCOMES", "NON_DEMOTING_OUTCOMES",
                     "load_host_key", "generate_host_key", "verify_store_write"),
    "vram_broker": ("VramBroker", "WATERMARK_MIB", "baseline_schema", "probe_gpu_consumers"),
    "episodes_and_reports": ("EpisodeLogger", "GateReporter", "WeeklyReportBuilder"),
    "doctor_inventory": ("run_inventory", "redact"),
}
_LOOKUP = {name: mod for mod, names in _EXPORTS.items() for name in names}

__all__ = sorted(_LOOKUP)


def __getattr__(name: str):
    mod = _LOOKUP.get(name)
    if mod is None:
        raise AttributeError(name)
    return getattr(importlib.import_module(f"{__name__}.{mod}"), name)
