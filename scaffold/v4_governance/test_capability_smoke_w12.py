"""Focus 12 Wave 1 Lane 1: tests for W12 full 26-capability & 11-system-area smoke suite."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.v4_governance import capability_smoke as cs  # noqa: E402
from scaffold.v4_governance import capability_smoke_w12 as w12  # noqa: E402
from scaffold.v4_governance import pantheon_projection as pp  # noqa: E402
from scaffold.v4_governance.capability_smoke_w12 import (  # noqa: E402
    ALL_CAPABILITY_IDS,
    ALL_SYSTEM_AREA_IDS,
    ALL_TARGET_IDS,
    SMOKE_SCOPE_CONTRACT,
    TamperDetectedError,
    W09C_DELEGATED_CAPABILITY_IDS,
    W12_NEW_CAPABILITY_IDS,
    W12CoverageSmokeStore,
    evaluate_w12_panel_readiness,
)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _sample_cases(*, count: int = 4, kinds=None, fail_index: int | None = None) -> list[dict]:
    base_kinds = kinds or ("positive", "negative", "malformed", "fault")
    out = []
    for i in range(count):
        out.append({
            "case_id": f"SYN-{i + 1:02d}",
            "kind": base_kinds[i % len(base_kinds)],
            "passed": False if fail_index == i else True,
            "detail": "synthetic",
            "duration_ms": 0.1,
        })
    return out


# ---- Charter headers, catalog parity, delegation, and source hygiene ---------------------------
def test_charter_headers_catalog_parity_and_hygiene():
    assert w12.HANDSFREE_LEVEL == "H0"
    assert w12.DATA_CLASS_MAX == "P0"
    assert len(ALL_CAPABILITY_IDS) == 26
    assert len(W09C_DELEGATED_CAPABILITY_IDS) == 6
    assert len(W12_NEW_CAPABILITY_IDS) == 20
    assert len(ALL_SYSTEM_AREA_IDS) == 11
    assert len(ALL_TARGET_IDS) == 37
    assert set(W09C_DELEGATED_CAPABILITY_IDS) | set(W12_NEW_CAPABILITY_IDS) == set(ALL_CAPABILITY_IDS)
    assert set(W09C_DELEGATED_CAPABILITY_IDS).isdisjoint(set(W12_NEW_CAPABILITY_IDS))

    # Exact parity with scaffold/config/pantheon_slots.yaml
    catalog = pp.load_slots_catalog()
    assert tuple(r["id"] for r in catalog["capabilities"]) == ALL_CAPABILITY_IDS
    assert {r["id"]: r["name"] for r in catalog["capabilities"]} == w12.CAPABILITY_NAMES
    assert tuple(r["id"] for r in catalog["system_areas"]) == ALL_SYSTEM_AREA_IDS
    assert {r["id"]: r["name"] for r in catalog["system_areas"]} == w12.SYSTEM_AREA_NAMES

    # Direct delegation of the 6 W09c starter capabilities to capability_smoke.py
    for cid in W09C_DELEGATED_CAPABILITY_IDS:
        assert w12.DEFAULT_PANEL_RUNNERS[cid] is cs.DEFAULT_PANEL_RUNNERS[cid]

    # Source hygiene: zero forbidden tokens, zero network URLs, zero dynamic exec/pickle
    src = Path(w12.__file__).read_text(encoding="utf-8")
    low = src.lower()
    for forbidden in ("litellm", "mellow", "agpl", "http://", "https://", "pickle", "eval(", "exec("):
        assert forbidden not in low, f"forbidden token {forbidden!r} found in capability_smoke_w12.py"

    # Zero theme-pack display strings in source
    lint = pp.lint_pack_strings([Path(w12.__file__).resolve()])
    assert lint["ok"] is True, f"pack string leak: {lint['violations']}"


# ---- All 26 capabilities + 11 system areas pass deterministically with >= 4 cases --------------
@pytest.mark.parametrize("target_id", ALL_TARGET_IDS)
def test_each_target_panel_passes_with_all_four_case_kinds(target_id):
    cases = w12.DEFAULT_PANEL_RUNNERS[target_id]()
    min_expected = 6 if target_id in W09C_DELEGATED_CAPABILITY_IDS else 4
    assert len(cases) >= min_expected
    kinds = {c["kind"] for c in cases}
    assert set(w12.REQUIRED_CASE_KINDS).issubset(kinds)
    for c in cases:
        assert set(c) == {"case_id", "kind", "passed", "detail", "duration_ms"}
        assert c["passed"] is True, f"{target_id} {c['case_id']} failed: {c['detail']}"
        assert isinstance(c["duration_ms"], float) and c["duration_ms"] >= 0.0
    assert evaluate_w12_panel_readiness(cases, model_calls=0) == "SMOKE_PASSED"


def test_total_w12_deterministic_cases_at_least_160():
    total = sum(len(fn()) for fn in w12.DEFAULT_PANEL_RUNNERS.values())
    assert total >= 160


# ---- Spot checks proving real deterministic contract logic (no stub panels) --------------------
def test_real_deterministic_contract_helpers():
    # C01: prompt template sanitization & token budget
    assert w12.validate_generation_contract("Hello {{user}}", variables={"user": "ops"})["ok"] is True
    assert w12.validate_generation_contract("x " * 100, max_tokens=10)["error"] == "token_budget_exceeded"
    assert w12.validate_generation_contract("bad\x00prompt")["error"] == "nul_byte_fault"

    # C04: Tier-0 vs Tier-1 routing & P0 egress refusal
    assert w12.route_prompt_deterministic({"intent": "math_exact", "data_class": "P0"})["topology"] == "RULES"
    assert (
        w12.route_prompt_deterministic(
            {"intent": "speech_transcribe", "data_class": "P0", "egress": "external", "budget_tier": 1}
        )["error"]
        == "p0_egress_refused"
    )

    # C05 & C06: classification margin & L2 / cosine math
    assert w12.classify_deterministic([1.0, 1.0], {"a": [1.0, 0.0], "b": [0.0, 1.0]})["error"] == "ambiguous_tie"
    assert abs(w12.cosine_similarity([3.0, 4.0], [6.0, 8.0])["similarity"] - 1.0) < 1e-9
    assert w12.cosine_similarity([1.0, 2.0], [1.0])["error"] == "dimension_mismatch"
    assert w12.normalize_embedding([float("nan"), 1.0])["error"] == "non_finite_vector"

    # C12 / C15 / C23: NMS, stereo depth, exact WER
    nms = w12.validate_and_nms_detections(
        [
            {"label": "box", "score": 0.9, "bbox": [0, 0, 100, 100]},
            {"label": "box", "score": 0.8, "bbox": [5, 5, 100, 100]},
        ],
        frame_width=200,
        frame_height=200,
    )
    assert nms["ok"] is True and len(nms["kept"]) == 1 and nms["suppressed"] == 1
    assert w12.validate_depth_map([[12.0]], focal_px=500.0, baseline_m=0.12)["min_depth_m"] == 5.0
    assert w12.evaluate_asr_contract("one two three four", "one two three five", max_wer=0.25)["wer"] == 0.25

    # SYS04 & SYS09 & SYS10: retention two-stage, permissions, portable profile
    assert (
        w12.evaluate_retention_policy(
            [{"id": "x", "state": "ACTIVE", "requested_action": "erase"}], now_epoch=1000.0
        )["error"]
        == "direct_erase_bypass_refused"
    )
    assert (
        w12.evaluate_permission_and_privacy(
            "cfg.write", granted_scopes={"cfg.write"}, data_class="P0", destination="local", mutating=True
        )["error"]
        == "recovery_snapshot_required"
    )


# ---- T37 / T39 strict honesty & hardware/weight tagging ----------------------------------------
def test_t37_t39_honesty_scorer_and_hardware_scope_tags():
    good = _sample_cases(count=4)
    assert evaluate_w12_panel_readiness(good, model_calls=0) == "SMOKE_PASSED"
    assert evaluate_w12_panel_readiness(good, model_calls=0) not in ("QUALIFIED_SCOPED", "TRIAL_READY")

    assert evaluate_w12_panel_readiness(_sample_cases(count=4, fail_index=1), model_calls=0) == "INCONCLUSIVE"
    assert evaluate_w12_panel_readiness(_sample_cases(count=3), model_calls=0) == "INCONCLUSIVE"
    assert evaluate_w12_panel_readiness(_sample_cases(count=4, kinds=("positive", "negative", "malformed")), model_calls=0) == "INCONCLUSIVE"
    assert evaluate_w12_panel_readiness(good, model_calls=1) == "INCONCLUSIVE"
    assert evaluate_w12_panel_readiness(good, model_calls=True) == "INCONCLUSIVE"  # type: ignore[arg-type]
    assert evaluate_w12_panel_readiness([], model_calls=0, runner_fault=True) == "BLOCKED"

    # Capabilities inherently requiring live model weights or physical hardware are tagged honestly
    for hw_cap in (
        "hive:cap:C01",
        "hive:cap:C11",
        "hive:cap:C12",
        "hive:cap:C15",
        "hive:cap:C21",
        "hive:cap:C23",
        "hive:cap:C24",
    ):
        assert w12.REQUIRES_LIVE_HARDWARE_OR_WEIGHTS[hw_cap] is True
        assert w12.TARGET_SCOPES[hw_cap] == SMOKE_SCOPE_CONTRACT


def test_t37_failure_inconclusive_and_fault_blocked_in_store(tmp_path):
    store = W12CoverageSmokeStore(
        tmp_path / "t37.db",
        panel_runners={
            "hive:cap:C01": lambda: _sample_cases(count=4, fail_index=2),
            "hive:cap:C04": lambda: _sample_cases(count=3),
            "hive:sys:SYS01": lambda: (_ for _ in ()).throw(RuntimeError("simulated runner crash")),
            "hive:sys:SYS02": lambda: "invalid-non-list",  # type: ignore[return-value]
        },
    )
    out = store.run_smoke(
        ["hive:cap:C01", "hive:cap:C04", "hive:cap:C06", "hive:sys:SYS01", "hive:sys:SYS02", "hive:sys:SYS09"],
        as_of="2026-12-19",
    )
    by_id = {r["target_id"]: r for r in out["runs"]}
    assert by_id["hive:cap:C01"]["readiness"] == "INCONCLUSIVE" and by_id["hive:cap:C01"]["failed"] == 1
    assert by_id["hive:cap:C04"]["readiness"] == "INCONCLUSIVE" and by_id["hive:cap:C04"]["tested"] == 3
    assert by_id["hive:cap:C06"]["readiness"] == "SMOKE_PASSED"
    assert by_id["hive:sys:SYS01"]["readiness"] == "BLOCKED" and by_id["hive:sys:SYS01"]["tested"] == 0
    assert by_id["hive:sys:SYS02"]["readiness"] == "BLOCKED" and by_id["hive:sys:SYS02"]["tested"] == 0
    assert by_id["hive:sys:SYS09"]["readiness"] == "SMOKE_PASSED"

    st = store.latest_status()
    assert st["summary"]["total_capabilities"] == 26
    assert st["summary"]["capabilities_smoke_passed"] == 1
    assert st["summary"]["capabilities_inconclusive"] == 2
    assert st["summary"]["capabilities_unknown"] == 23
    assert st["summary"]["total_system_areas"] == 11
    assert st["summary"]["system_areas_smoke_passed"] == 1
    assert st["summary"]["system_areas_blocked"] == 2
    assert st["summary"]["system_areas_unknown"] == 8
    assert st["model_calls"] == 0

    # Failures preserved verbatim in grouped projection overrides and valid in pantheon_projection
    ov = store.to_projection_overrides()
    assert set(ov) == {"capabilities", "system_areas"}
    assert ov["capabilities"]["hive:cap:C01"]["readiness"] == "INCONCLUSIVE"
    assert ov["capabilities"]["hive:cap:C01"]["scope"] == SMOKE_SCOPE_CONTRACT
    assert ov["system_areas"]["hive:sys:SYS01"]["readiness"] == "BLOCKED"
    assert ov["system_areas"]["hive:sys:SYS09"]["readiness"] == "SMOKE_PASSED"

    doc = store.build_projection(as_of="2026-12-19")
    assert pp.validate_projection(doc, evidence_index=store.evidence_index()) == {"ok": True, "errors": []}


# ---- Input validation --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_targets",
    [
        [],
        "hive:cap:C01",
        ["hive:cap:C00"],
        ["hive:cap:C27"],
        ["hive:sys:SYS00"],
        ["hive:sys:SYS12"],
        ["C01"],
        ["SYS01"],
        [123],
        [None],
        ["hive:cap:C01", "hive:sys:SYS99"],
    ],
)
def test_run_smoke_rejects_unknown_or_invalid_targets(tmp_path, bad_targets):
    store = W12CoverageSmokeStore(tmp_path / "val.db")
    with pytest.raises(ValueError):
        store.run_smoke(bad_targets)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_date", ["12/19/2026", "2026-02-30", "not-a-date", 20261219, "2999-01-01"])
def test_run_smoke_rejects_bad_as_of(tmp_path, bad_date):
    store = W12CoverageSmokeStore(tmp_path / "date.db")
    with pytest.raises(ValueError):
        store.run_smoke(["hive:cap:C01"], as_of=bad_date)  # type: ignore[arg-type]


def test_run_smoke_rejects_future_as_of_beyond_one_day_and_allows_past_current(tmp_path):
    store = W12CoverageSmokeStore(tmp_path / "future_date.db")
    today_utc = _dt.datetime.now(_dt.timezone.utc).date()

    # More than 1 day ahead of UTC date is refused
    with pytest.raises(ValueError, match="future|ahead"):
        store.run_smoke(["hive:cap:C01"], as_of="2999-01-01")
    with pytest.raises(ValueError, match="future|ahead"):
        store.run_smoke(["hive:cap:C01"], as_of=(today_utc + _dt.timedelta(days=2)).isoformat())

    # Past, current, and +1 day tolerance dates are accepted
    for ok_date in (
        (today_utc - _dt.timedelta(days=30)).isoformat(),
        today_utc.isoformat(),
        (today_utc + _dt.timedelta(days=1)).isoformat(),
    ):
        res = store.run_smoke(["hive:cap:C01"], as_of=ok_date)
        assert res["ok"] is True and res["as_of"] == ok_date
    assert store.verify_integrity() == {"ok": True, "rows_checked": 3, "errors": []}


# ---- SQLite WAL durability, full 37-target run, & disk reload ----------------------------------
def test_sqlite_wal_full_37_target_run_and_reload(tmp_path):
    db_path = tmp_path / "w12_smoke.db"
    store = W12CoverageSmokeStore(db_path)

    conn = sqlite3.connect(str(db_path))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"
    finally:
        conn.close()

    # Fresh store: all 26 capabilities and 11 system areas UNKNOWN
    empty = store.latest_status()
    assert empty["ok"] is True
    assert len(empty["capabilities"]) == 26
    assert len(empty["system_areas"]) == 11
    assert empty["model_calls"] == 0
    assert empty["summary"]["total_capabilities"] == 26
    assert empty["summary"]["capabilities_smoke_passed"] == 0
    assert empty["summary"]["total_system_areas"] == 11
    assert empty["summary"]["system_areas_smoke_passed"] == 0
    assert empty["summary"]["total_cases_run"] == 0
    assert empty["summary"]["model_calls"] == 0
    assert store.to_projection_overrides() == {"capabilities": {}, "system_areas": {}}
    assert store.evidence_index() == {}

    # Full W12 run across all 26 capabilities + 11 system areas
    full = store.run_smoke(as_of="2026-12-19")
    assert full["ok"] is True
    assert full["model_calls"] == 0
    assert full["summary"]["requested"] == 37
    assert full["summary"]["smoke_passed"] == 37
    assert full["summary"]["inconclusive"] == 0
    assert full["summary"]["blocked"] == 0
    assert full["summary"]["total_cases_run"] >= 160

    # Reload into a brand-new store instance from disk
    reloaded = W12CoverageSmokeStore(db_path)
    st_orig = store.latest_status()
    st_reload = reloaded.latest_status()
    assert st_reload == st_orig
    assert st_reload["summary"]["total_capabilities"] == 26
    assert st_reload["summary"]["capabilities_smoke_passed"] == 26
    assert st_reload["summary"]["total_system_areas"] == 11
    assert st_reload["summary"]["system_areas_smoke_passed"] == 11
    assert st_reload["summary"]["total_cases_run"] >= 160
    assert st_reload["summary"]["model_calls"] == 0
    assert st_reload["model_calls"] == 0
    assert reloaded.verify_integrity() == {"ok": True, "rows_checked": 37, "errors": []}

    # Verify W09c delegation marker and live-hardware flags in latest_status rows
    caps_by_id = {r["target_id"]: r for r in st_reload["capabilities"]}
    for cid in W09C_DELEGATED_CAPABILITY_IDS:
        assert caps_by_id[cid]["delegated_from"] == "w09c"
        assert caps_by_id[cid]["tested"] >= 6
    assert caps_by_id["hive:cap:C01"]["requires_live_hardware_or_weights"] is True
    assert caps_by_id["hive:cap:C01"]["scope"] == SMOKE_SCOPE_CONTRACT


# ---- Path, UNC, container, and symlink/junction refusals ---------------------------------------
def test_path_refusals_directory_unc_and_container(tmp_path):
    with pytest.raises(ValueError, match="directory"):
        W12CoverageSmokeStore(tmp_path)
    with pytest.raises(Exception):
        W12CoverageSmokeStore("//server/share/w12.db")
    with pytest.raises(Exception):
        W12CoverageSmokeStore("\\\\server\\share\\w12.db")
    with pytest.raises(Exception):
        W12CoverageSmokeStore("/mnt/c/w12.db")


def test_symlink_or_junction_refused(tmp_path):
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    link_dir = tmp_path / "link_dir"
    created = False
    try:
        os.symlink(real_dir, link_dir, target_is_directory=True)
        created = True
    except OSError:
        if sys.platform == "win32":
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link_dir), str(real_dir)],
                capture_output=True,
                text=True,
            )
            created = proc.returncode == 0
    if not created:
        pytest.skip("neither symlink nor Windows junction creation permitted in this environment")

    with pytest.raises(PermissionError, match="symlink/junction"):
        W12CoverageSmokeStore(link_dir / "w12.db")


def test_sidecar_wal_shm_symlink_refused_and_sqlite_pragmas(tmp_path, monkeypatch):
    db_path = tmp_path / "pragmas.db"
    store = W12CoverageSmokeStore(db_path)

    # Confirm synchronous=FULL (2) and busy_timeout=30000 on store connections
    conn = store._connect()
    try:
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30_000
    finally:
        conn.close()

    # Simulate a symlinked -wal sidecar -> _connect() refuses fail-closed
    wal_path = Path(f"{db_path}-wal")
    orig_islink = os.path.islink
    orig_lstat = os.lstat

    def _fake_lstat(p, *args, **kwargs):
        if Path(p) == wal_path:
            return orig_lstat(db_path)
        return orig_lstat(p, *args, **kwargs)

    def _fake_islink(p):
        if Path(p) == wal_path:
            return True
        return orig_islink(p)

    monkeypatch.setattr(os, "lstat", _fake_lstat)
    monkeypatch.setattr(os.path, "islink", _fake_islink)
    with pytest.raises(PermissionError, match="symlink/junction"):
        store.latest_status()


def test_store_init_validates_panel_runners(tmp_path):
    with pytest.raises(ValueError, match="unknown W12 target id"):
        W12CoverageSmokeStore(tmp_path / "bad1.db", panel_runners={"hive:cap:C99": lambda: []})
    with pytest.raises(ValueError, match="callable"):
        W12CoverageSmokeStore(tmp_path / "bad2.db", panel_runners={"hive:cap:C01": "not-callable"})  # type: ignore[dict-item]


# ---- Tamper detection & SQLite CHECK constraints -----------------------------------------------
def test_sqlite_tamper_detection_and_check_constraints(tmp_path):
    db_path = tmp_path / "tamper.db"
    store = W12CoverageSmokeStore(db_path)
    store.run_smoke(["hive:cap:C01", "hive:sys:SYS01"], as_of="2026-12-19")

    conn = sqlite3.connect(str(db_path))
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE w12_smoke_runs SET readiness = 'QUALIFIED_SCOPED'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE w12_smoke_runs SET readiness = 'TRIAL_READY'")

        conn.execute("UPDATE w12_smoke_runs SET receipt_sha256 = ?", ("0" * 64,))
        conn.commit()
    finally:
        conn.close()

    integrity = store.verify_integrity()
    assert integrity["ok"] is False and len(integrity["errors"]) == 2
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store.to_projection_overrides()


def test_sqlite_tamper_readiness_with_recomputed_receipt_still_rejected(tmp_path):
    db_path = tmp_path / "tamper_honesty.db"
    store = W12CoverageSmokeStore(
        db_path,
        panel_runners={"hive:cap:C01": lambda: _sample_cases(count=4, fail_index=0)},
    )
    store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM w12_smoke_runs WHERE target_id='hive:cap:C01'").fetchone()
        forged_sha = w12._compute_run_receipt(
            seq=row["seq"],
            run_id=row["run_id"],
            target_id=row["target_id"],
            target_kind_val=row["target_kind"],
            readiness="SMOKE_PASSED",
            scope=row["scope"],
            requires_live=bool(row["requires_live_hardware_or_weights"]),
            tested=row["tested"],
            passed=row["passed"],
            failed=row["failed"],
            model_calls=row["model_calls"],
            cases_json=row["cases_json"],
            as_of=row["as_of"],
            created_utc=row["created_utc"],
        )
        forged_entry_hash = w12._compute_entry_hash(
            seq=row["seq"],
            prev_entry_hash=row["prev_entry_hash"],
            target_id=row["target_id"],
            target_kind_val=row["target_kind"],
            readiness="SMOKE_PASSED",
            as_of=row["as_of"],
            created_utc=row["created_utc"],
            receipt_sha256=forged_sha,
        )
        forged_tip_digest = w12._compute_tip_digest(
            tip_seq=row["seq"], tip_entry_hash=forged_entry_hash, row_count=1
        )
        conn.execute(
            "UPDATE w12_smoke_runs SET readiness='SMOKE_PASSED', receipt_sha256=?, entry_hash=? WHERE seq=?",
            (forged_sha, forged_entry_hash, row["seq"]),
        )
        conn.execute(
            "UPDATE w12_chain_tip SET tip_entry_hash=?, tip_digest=? WHERE id=1",
            (forged_entry_hash, forged_tip_digest),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(TamperDetectedError, match="readiness mismatch"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="readiness mismatch"):
        store.to_flat_projection_overrides()


def test_hash_chain_catches_deleted_latest_failing_row(tmp_path):
    db_path = tmp_path / "delete_latest_fail.db"
    should_fail = {"flag": False}

    def _toggle_runner():
        return _sample_cases(count=4, fail_index=1 if should_fail["flag"] else None)

    store = W12CoverageSmokeStore(db_path, panel_runners={"hive:cap:C01": _toggle_runner})
    r1 = store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    assert r1["runs"][0]["readiness"] == "SMOKE_PASSED"
    assert r1["runs"][0]["seq"] == 1
    assert r1["runs"][0]["prev_entry_hash"] == w12.GENESIS_HASH

    should_fail["flag"] = True
    r2 = store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    assert r2["runs"][0]["readiness"] == "INCONCLUSIVE"
    assert r2["runs"][0]["seq"] == 2
    assert r2["runs"][0]["prev_entry_hash"] == r1["runs"][0]["entry_hash"]
    assert store.verify_integrity() == {"ok": True, "rows_checked": 2, "errors": []}

    # Attacker deletes the latest failing row to resurrect earlier SMOKE_PASSED
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DELETE FROM w12_smoke_runs WHERE seq = 2")
        conn.commit()
    finally:
        conn.close()

    integrity = store.verify_integrity()
    assert integrity["ok"] is False
    assert integrity["rows_checked"] == 1
    assert any("chain tip" in e for e in integrity["errors"])

    with pytest.raises(TamperDetectedError, match="chain tip"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="chain tip"):
        store.to_flat_projection_overrides()
    with pytest.raises(TamperDetectedError, match="chain tip"):
        store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")


def test_hash_chain_catches_reordered_seq_past_failing_row(tmp_path):
    db_path = tmp_path / "reorder_seq.db"
    should_fail = {"flag": False}

    def _toggle_runner():
        return _sample_cases(count=4, fail_index=0 if should_fail["flag"] else None)

    store = W12CoverageSmokeStore(db_path, panel_runners={"hive:cap:C01": _toggle_runner})
    store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    should_fail["flag"] = True
    store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")

    # Attack 1: move older PASS row seq=1 -> seq=3 past failing row seq=2
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("UPDATE w12_smoke_runs SET seq = 3 WHERE seq = 1")
        conn.commit()
    finally:
        conn.close()

    integrity = store.verify_integrity()
    assert integrity["ok"] is False
    assert any("seq discontinuity" in e or "prev_entry_hash mismatch" in e for e in integrity["errors"])
    with pytest.raises(TamperDetectedError):
        store.latest_status()
    with pytest.raises(TamperDetectedError):
        store.to_flat_projection_overrides()

    # Attack 2: swap seq=1 and seq=2 so seq remains contiguous 1..2 but PASS is after FAIL
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("UPDATE w12_smoke_runs SET seq = 1 WHERE seq = 2")
        conn.execute("UPDATE w12_smoke_runs SET seq = 2 WHERE seq = 3")
        conn.commit()
    finally:
        conn.close()

    integrity_swap = store.verify_integrity()
    assert integrity_swap["ok"] is False
    assert any("prev_entry_hash mismatch" in e for e in integrity_swap["errors"])
    with pytest.raises(TamperDetectedError):
        store.latest_status()
    with pytest.raises(TamperDetectedError):
        store.to_flat_projection_overrides()


def test_hash_chain_catches_mutated_as_of_and_created_utc(tmp_path):
    # Case 1: mutate as_of on a stored row
    db_as_of = tmp_path / "mutate_as_of.db"
    store1 = W12CoverageSmokeStore(db_as_of)
    store1.run_smoke(["hive:cap:C01"], as_of="2026-12-18")

    conn = sqlite3.connect(str(db_as_of))
    try:
        conn.execute("UPDATE w12_smoke_runs SET as_of = '2026-12-19' WHERE seq = 1")
        conn.commit()
    finally:
        conn.close()

    integrity1 = store1.verify_integrity()
    assert integrity1["ok"] is False
    assert any("receipt_sha256 mismatch" in e for e in integrity1["errors"])
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store1.latest_status()
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store1.to_flat_projection_overrides()

    # Case 2: mutate created_utc on a stored row
    db_created = tmp_path / "mutate_created_utc.db"
    store2 = W12CoverageSmokeStore(db_created)
    store2.run_smoke(["hive:cap:C01"], as_of="2026-12-19")

    conn = sqlite3.connect(str(db_created))
    try:
        conn.execute("UPDATE w12_smoke_runs SET created_utc = created_utc + 120.0 WHERE seq = 1")
        conn.commit()
    finally:
        conn.close()

    integrity2 = store2.verify_integrity()
    assert integrity2["ok"] is False
    assert any("receipt_sha256 mismatch" in e for e in integrity2["errors"])
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store2.latest_status()
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store2.to_flat_projection_overrides()


def test_hash_chain_catches_missing_chain_tip_even_after_reload(tmp_path):
    db_path = tmp_path / "missing_tip.db"
    store = W12CoverageSmokeStore(db_path)
    store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DELETE FROM w12_chain_tip")
        conn.commit()
    finally:
        conn.close()

    # Existing handle detects missing chain tip fail-closed
    integrity = store.verify_integrity()
    assert integrity["ok"] is False
    assert any("w12_chain_tip" in e for e in integrity["errors"])
    with pytest.raises(TamperDetectedError, match="w12_chain_tip"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="w12_chain_tip"):
        store.to_flat_projection_overrides()

    # Reloading from disk must NOT auto-heal a missing chain tip; fails closed on open
    with pytest.raises(TamperDetectedError, match="w12_chain_tip"):
        W12CoverageSmokeStore(db_path)


def test_unkeyed_legacy_or_downgraded_db_refused_fail_closed(tmp_path):
    legacy_schema = """
    CREATE TABLE w12_smoke_runs (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL UNIQUE,
        target_id TEXT NOT NULL,
        target_kind TEXT NOT NULL,
        readiness TEXT NOT NULL,
        scope TEXT NOT NULL,
        requires_live_hardware_or_weights INTEGER NOT NULL,
        tested INTEGER NOT NULL,
        passed INTEGER NOT NULL,
        failed INTEGER NOT NULL,
        model_calls INTEGER NOT NULL,
        cases_json TEXT NOT NULL,
        receipt_sha256 TEXT NOT NULL,
        as_of TEXT NOT NULL,
        created_utc REAL NOT NULL
    );
    """
    cases = _sample_cases(count=4)
    cases_json = w12._canonical_json(cases)
    legacy_sha = w12._compute_legacy_run_receipt(
        run_id="w12-c01-legacy000001",
        target_id="hive:cap:C01",
        target_kind_val="capability",
        readiness="SMOKE_PASSED",
        scope=SMOKE_SCOPE_CONTRACT,
        requires_live=True,
        tested=4,
        passed=4,
        failed=0,
        model_calls=0,
        cases_json=cases_json,
        as_of="2026-12-19",
    )

    # Unkeyed pre-chain DB (missing w12_chain_tip, entry_mac, .smoke_key, .tip_anchor) is refused fail-closed
    legacy_db = tmp_path / "legacy_unkeyed.db"
    conn = sqlite3.connect(str(legacy_db))
    try:
        conn.executescript(legacy_schema)
        conn.execute(
            "INSERT INTO w12_smoke_runs("
            "run_id,target_id,target_kind,readiness,scope,requires_live_hardware_or_weights,"
            "tested,passed,failed,model_calls,cases_json,receipt_sha256,as_of,created_utc"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "w12-c01-legacy000001",
                "hive:cap:C01",
                "capability",
                "SMOKE_PASSED",
                SMOKE_SCOPE_CONTRACT,
                1,
                4,
                4,
                0,
                0,
                cases_json,
                legacy_sha,
                "2026-12-19",
                1797665000.0,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(TamperDetectedError, match="missing required tables"):
        W12CoverageSmokeStore(legacy_db)
    assert not Path(f"{legacy_db}.smoke_key").exists()
    assert not Path(f"{legacy_db}.tip_anchor").exists()

    # Unkeyed Round-2 DB (has both tables, but lacks entry_mac / tip_mac columns) is also refused
    downgraded_db = tmp_path / "downgraded_no_mac.db"
    conn = sqlite3.connect(str(downgraded_db))
    try:
        conn.executescript(
            legacy_schema
            + """
            CREATE TABLE w12_chain_tip (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                tip_seq INTEGER NOT NULL,
                tip_entry_hash TEXT NOT NULL,
                row_count INTEGER NOT NULL,
                tip_digest TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(TamperDetectedError, match="missing required"):
        W12CoverageSmokeStore(downgraded_db)
    assert not Path(f"{downgraded_db}.smoke_key").exists()
    assert not Path(f"{downgraded_db}.tip_anchor").exists()


def test_keyed_hmac_blocks_seq2_delete_renumber_and_recompute_plain_sha256(tmp_path):
    db_path = tmp_path / "keyed_hmac_renumber.db"
    mode = {"fail": False}

    def _toggle_runner():
        return _sample_cases(count=4, fail_index=0 if mode["fail"] else None)

    store = W12CoverageSmokeStore(db_path, panel_runners={"hive:cap:C01": _toggle_runner})
    assert store.key_path.exists()
    assert store.anchor_path.exists()

    # Initial anchor is seq=0, row_count=0
    init_anchor = json.loads(store.anchor_path.read_text(encoding="utf-8"))
    assert init_anchor["schema"] == w12.TIP_ANCHOR_SCHEMA
    assert init_anchor["tip_seq"] == 0
    assert init_anchor["row_count"] == 0
    assert init_anchor["tip_entry_hash"] == w12.GENESIS_HASH

    # Append seq=1 (PASS), seq=2 (FAIL), seq=3 (PASS)
    r1 = store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    mode["fail"] = True
    r2 = store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    mode["fail"] = False
    r3 = store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    assert r1["runs"][0]["seq"] == 1 and r1["runs"][0]["readiness"] == "SMOKE_PASSED"
    assert r2["runs"][0]["seq"] == 2 and r2["runs"][0]["readiness"] == "INCONCLUSIVE"
    assert r3["runs"][0]["seq"] == 3 and r3["runs"][0]["readiness"] == "SMOKE_PASSED"
    assert store.verify_integrity() == {"ok": True, "rows_checked": 3, "errors": []}

    # Secret key must never appear inside the SQLite database file
    key_hex = store.key_path.read_text(encoding="utf-8").strip()
    assert key_hex.encode("ascii") not in db_path.read_bytes()

    # Attacker with DB write access deletes failing seq=2, renumbers seq=3 -> seq=2,
    # and recomputes every plain SHA-256 receipt_sha256, entry_hash, and tip_digest.
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        row1 = conn.execute("SELECT * FROM w12_smoke_runs WHERE seq = 1").fetchone()
        row3 = conn.execute("SELECT * FROM w12_smoke_runs WHERE seq = 3").fetchone()
        forged_receipt = w12._compute_run_receipt(
            seq=2,
            run_id=row3["run_id"],
            target_id=row3["target_id"],
            target_kind_val=row3["target_kind"],
            readiness=row3["readiness"],
            scope=row3["scope"],
            requires_live=bool(row3["requires_live_hardware_or_weights"]),
            tested=row3["tested"],
            passed=row3["passed"],
            failed=row3["failed"],
            model_calls=row3["model_calls"],
            cases_json=row3["cases_json"],
            as_of=row3["as_of"],
            created_utc=float(row3["created_utc"]),
        )
        forged_entry_hash = w12._compute_entry_hash(
            seq=2,
            prev_entry_hash=row1["entry_hash"],
            target_id=row3["target_id"],
            target_kind_val=row3["target_kind"],
            readiness=row3["readiness"],
            as_of=row3["as_of"],
            created_utc=float(row3["created_utc"]),
            receipt_sha256=forged_receipt,
        )
        forged_tip_digest = w12._compute_tip_digest(
            tip_seq=2, tip_entry_hash=forged_entry_hash, row_count=2
        )
        conn.execute("DELETE FROM w12_smoke_runs WHERE seq = 2")
        conn.execute(
            "UPDATE w12_smoke_runs "
            "SET seq = 2, prev_entry_hash = ?, receipt_sha256 = ?, entry_hash = ? "
            "WHERE seq = 3",
            (row1["entry_hash"], forged_receipt, forged_entry_hash),
        )
        conn.execute(
            "UPDATE w12_chain_tip SET tip_seq = 2, tip_entry_hash = ?, row_count = 2, tip_digest = ? "
            "WHERE id = 1",
            (forged_entry_hash, forged_tip_digest),
        )
        conn.commit()
    finally:
        conn.close()

    integrity = store.verify_integrity()
    assert integrity["ok"] is False
    assert any("entry_mac mismatch" in e for e in integrity["errors"])
    assert any("tip_mac mismatch" in e for e in integrity["errors"])
    assert any("external tip anchor" in e for e in integrity["errors"])

    for call in (
        store.latest_status,
        store.to_flat_projection_overrides,
        store.publication_manifest,
        store.evidence_index,
        lambda: store.build_projection(as_of="2026-12-19"),
        lambda: store.run_smoke(["hive:cap:C01"], as_of="2026-12-19"),
    ):
        with pytest.raises(TamperDetectedError):
            call()

    with pytest.raises(TamperDetectedError):
        W12CoverageSmokeStore(db_path)


def test_zero_byte_preexisting_and_truncated_db_fails_closed(tmp_path):
    # Case 1: zero-byte pre-existing DB fails closed on open without creating sidecars
    zero_db = tmp_path / "zero_preexisting.db"
    zero_db.write_bytes(b"")
    with pytest.raises(TamperDetectedError, match="zero-byte"):
        W12CoverageSmokeStore(zero_db)
    assert zero_db.stat().st_size == 0
    assert not Path(f"{zero_db}.smoke_key").exists()
    assert not Path(f"{zero_db}.tip_anchor").exists()

    # Case 2: populated DB truncated to zero bytes fails closed on verify/latest_status/run/reopen
    live_db = tmp_path / "truncated_live.db"
    store = W12CoverageSmokeStore(live_db)
    store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    live_db.write_bytes(b"")

    with pytest.raises(TamperDetectedError, match="zero-byte"):
        store.verify_integrity()
    with pytest.raises(TamperDetectedError, match="zero-byte"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="zero-byte"):
        store.to_flat_projection_overrides()
    with pytest.raises(TamperDetectedError, match="zero-byte"):
        store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    with pytest.raises(TamperDetectedError, match="zero-byte"):
        W12CoverageSmokeStore(live_db)


@pytest.mark.parametrize("dropped_table", ["w12_smoke_runs", "w12_chain_tip"])
def test_dropped_required_table_fails_closed(tmp_path, dropped_table):
    db_path = tmp_path / f"drop_{dropped_table}.db"
    store = W12CoverageSmokeStore(db_path)
    store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(f"DROP TABLE {dropped_table}")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(TamperDetectedError, match="missing required tables"):
        W12CoverageSmokeStore(db_path)
    with pytest.raises(TamperDetectedError, match="missing required tables"):
        store.verify_integrity()
    with pytest.raises(TamperDetectedError, match="missing required tables"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="missing required tables"):
        store.to_flat_projection_overrides()
    with pytest.raises(TamperDetectedError, match="missing required tables"):
        store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")


def test_full_wipe_all_rows_and_chain_tip_caught_by_tip_anchor_on_reopen(tmp_path):
    db_path = tmp_path / "full_wipe.db"
    store = W12CoverageSmokeStore(db_path)
    store.run_smoke(["hive:cap:C01", "hive:sys:SYS01"], as_of="2026-12-19")

    # Attacker wipes BOTH w12_smoke_runs AND w12_chain_tip
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("DELETE FROM w12_smoke_runs")
        conn.execute("DELETE FROM w12_chain_tip")
        conn.commit()
    finally:
        conn.close()

    # Reopen MUST fail closed (never recreate an empty starting tip!)
    with pytest.raises(TamperDetectedError):
        W12CoverageSmokeStore(db_path)
    with pytest.raises(TamperDetectedError):
        store.latest_status()
    with pytest.raises(TamperDetectedError):
        store.run_smoke(["hive:cap:C01"], as_of="2026-12-19")

    # Even if attacker inserts a fake empty tip row (tip_seq=0, row_count=0), .tip_anchor still catches it!
    conn = sqlite3.connect(str(db_path))
    try:
        zero_digest = w12._compute_tip_digest(
            tip_seq=0, tip_entry_hash=w12.GENESIS_HASH, row_count=0
        )
        conn.execute(
            "INSERT INTO w12_chain_tip(id,tip_seq,tip_entry_hash,row_count,tip_digest,tip_mac) "
            "VALUES(1,0,?,0,?,?)",
            (w12.GENESIS_HASH, zero_digest, "0" * 64),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(TamperDetectedError, match="tip_mac|external tip anchor"):
        W12CoverageSmokeStore(db_path)

    # Deleting the DB file entirely while .tip_anchor remains also fails closed on reopen
    db_path.unlink()
    with pytest.raises(TamperDetectedError, match="missing while tip anchor exists"):
        W12CoverageSmokeStore(db_path)


def test_missing_smoke_key_or_tampered_tip_anchor_fails_closed(tmp_path):
    # Case 1: Deleting .smoke_key on a populated DB fails closed and never mints a new key
    db_key = tmp_path / "del_key.db"
    store_key = W12CoverageSmokeStore(db_key)
    store_key.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    store_key.key_path.unlink()

    for call in (
        store_key.verify_integrity,
        store_key.latest_status,
        store_key.to_flat_projection_overrides,
        store_key.publication_manifest,
        store_key.evidence_index,
        lambda: store_key.build_projection(as_of="2026-12-19"),
        lambda: store_key.run_smoke(["hive:cap:C01"], as_of="2026-12-19"),
    ):
        with pytest.raises(TamperDetectedError, match="smoke key"):
            call()
    with pytest.raises(TamperDetectedError, match="smoke key"):
        W12CoverageSmokeStore(db_key)
    assert not store_key.key_path.exists()

    # Case 2: Replacing .smoke_key with a different key fails closed
    store_key.key_path.write_text(("a" * 64) + "\n", encoding="utf-8")
    with pytest.raises(TamperDetectedError):
        W12CoverageSmokeStore(db_key)
    with pytest.raises(TamperDetectedError):
        store_key.latest_status()

    # Case 3: Deleting or tampering .tip_anchor on a populated DB fails closed
    db_anchor = tmp_path / "tamper_anchor.db"
    store_anchor = W12CoverageSmokeStore(db_anchor)
    store_anchor.run_smoke(["hive:cap:C01"], as_of="2026-12-19")
    saved_anchor_seq1 = store_anchor.anchor_path.read_text(encoding="utf-8")
    store_anchor.run_smoke(["hive:sys:SYS01"], as_of="2026-12-19")

    # 3a: Roll .tip_anchor back to valid seq=1 anchor while DB is at seq=2
    store_anchor.anchor_path.write_text(saved_anchor_seq1, encoding="utf-8")
    with pytest.raises(TamperDetectedError, match="external tip anchor"):
        W12CoverageSmokeStore(db_anchor)
    with pytest.raises(TamperDetectedError, match="external tip anchor"):
        store_anchor.latest_status()

    # 3b: Tamper tip_mac inside .tip_anchor
    bad_anchor = json.loads(saved_anchor_seq1)
    bad_anchor["tip_mac"] = "f" * 64
    store_anchor.anchor_path.write_text(json.dumps(bad_anchor), encoding="utf-8")
    with pytest.raises(TamperDetectedError, match="tip_mac mismatch"):
        W12CoverageSmokeStore(db_anchor)
    with pytest.raises(TamperDetectedError, match="tip_mac mismatch"):
        store_anchor.verify_integrity()
    with pytest.raises(TamperDetectedError, match="tip_mac mismatch"):
        store_anchor.latest_status()

    # 3c: Delete .tip_anchor
    store_anchor.anchor_path.unlink()
    with pytest.raises(TamperDetectedError, match="tip anchor"):
        W12CoverageSmokeStore(db_anchor)
    with pytest.raises(TamperDetectedError, match="tip anchor"):
        store_anchor.verify_integrity()
    with pytest.raises(TamperDetectedError, match="tip anchor"):
        store_anchor.latest_status()
    assert not store_anchor.anchor_path.exists()


# ---- pantheon_projection.validate_projection() full 37-target round-trip -----------------------
def test_pantheon_projection_round_trip_all_26_caps_and_11_system_areas(tmp_path):
    store = W12CoverageSmokeStore(tmp_path / "proj.db")
    store.run_smoke(as_of="2026-12-19")

    grouped = store.to_projection_overrides()
    ev_index = store.evidence_index()
    assert set(grouped) == {"capabilities", "system_areas"}
    assert set(grouped["capabilities"]) == set(ALL_CAPABILITY_IDS)
    assert set(grouped["system_areas"]) == set(ALL_SYSTEM_AREA_IDS)
    assert list(ev_index.keys()) == [w12.SMOKE_MANIFEST]
    assert _SHA256_RE.match(ev_index[w12.SMOKE_MANIFEST])

    for section_key in ("capabilities", "system_areas"):
        for tid, ov in grouped[section_key].items():
            assert ov["readiness"] == "SMOKE_PASSED"
            assert ov["readiness"] not in ("QUALIFIED_SCOPED", "TRIAL_READY")
            assert ov["scope"] == w12.TARGET_SCOPES[tid]
            assert ov["as_of"] == "2026-12-19"
            assert ov["verifier"] == "deterministic.exact"
            assert ov["tested"] >= 4
            assert ov["held_out"] == 0
            assert len(ov["evidence"]) == 1
            ev = ov["evidence"][0]
            assert set(ev) == {"note_id", "manifest", "sha256"}
            assert ev["manifest"] == w12.SMOKE_MANIFEST
            assert ev["sha256"] == ev_index[w12.SMOKE_MANIFEST]

    flat_overrides = {**grouped["capabilities"], **grouped["system_areas"]}
    assert flat_overrides == store.to_flat_projection_overrides()

    doc = pp.build_current_projection(
        as_of="2026-12-19",
        source_head="abcdef1",
        status_overrides=flat_overrides,
        evidence_index=ev_index,
    )
    assert pp.validate_projection(doc, evidence_index=ev_index) == {"ok": True, "errors": []}
    assert pp.validate_projection(doc) == {"ok": True, "errors": []}
    assert store.build_projection(as_of="2026-12-19", source_head="abcdef1") == doc

    caps = {r["id"]: r for r in doc["status"]["capabilities"]}
    sys_areas = {r["id"]: r for r in doc["status"]["system_areas"]}
    assert len(caps) == 26
    assert len(sys_areas) == 11
    for cid in ALL_CAPABILITY_IDS:
        assert caps[cid]["readiness"] == "SMOKE_PASSED"
        assert caps[cid]["held_out"] == 0
    for sid in ALL_SYSTEM_AREA_IDS:
        assert sys_areas[sid]["readiness"] == "SMOKE_PASSED"
        assert sys_areas[sid]["held_out"] == 0

    # Zero private paths anywhere in serialized projection or publication manifest
    serialized = json.dumps(doc) + json.dumps(store.publication_manifest())
    assert "D:" not in serialized and "C:" not in serialized and "\\" not in serialized
    assert "/home/" not in serialized and "/Users/" not in serialized
