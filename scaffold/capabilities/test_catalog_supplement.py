"""The 621-720 supplement: listed, honestly not ready, and the pinned master untouched."""
import hashlib

import pytest

from scaffold.adapters_factory import catalog_registry as registry
from scaffold.capabilities import catalog_files
from scaffold.capabilities.operations import OPERATIONS
from scaffold.creative.design import ActionError


def test_master_bytes_are_unchanged():
    raw = catalog_files.BASE_CSV.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"


def test_supplement_joins_and_only_built_rows_are_ready():
    rows = registry.load_catalog_rows()
    assert [row["id"] for row in rows] == [f"HIVE-{n:03d}" for n in range(1, 721)]
    assert catalog_files.size() == 720
    # A row is ready exactly when it has an operation and no longer says NOT READY.
    assert set(OPERATIONS) == {row["id"] for row in rows if not row["review_flag"].startswith("NOT READY")}
    for row in rows[620:]:
        entry = registry.get_catalog_entry(row["id"])
        if row["id"] in OPERATIONS:
            assert entry["operation"] and entry["live_backed"]
        else:
            assert not entry["operation"] and not entry["live_backed"] and entry["availability"] == "blocked"
            assert entry["blocked_reason"].startswith("NOT READY: ")
    report = registry.verify_catalog_bindings()
    assert report["gate_passed"] and report["total_catalog_rows"] == 720
    assert report["verified_count"] == len(OPERATIONS)


def test_asking_for_a_missing_model_gives_the_reason():
    from scaffold.coordinator.operation_intent import _operation
    with pytest.raises(ActionError, match="HIVE-718 is unavailable. .*AI model"):
        _operation("HIVE-718", True, None, [])
