"""Focus 11 Wave 1 Lane 1: tests for W09c deterministic zero-model capability smoke panels."""
from __future__ import annotations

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
from scaffold.v4_governance import pantheon_projection as pp  # noqa: E402
from scaffold.v4_governance.capability_smoke import (  # noqa: E402
    CapabilitySmokeStore,
    TamperDetectedError,
    W09C_CAPABILITY_IDS,
    evaluate_panel_readiness,
)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _sample_cases(*, count: int = 6, kinds=None, fail_index: int | None = None) -> list[dict]:
    base_kinds = kinds or ("positive", "positive", "negative", "negative", "malformed", "fault")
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


# ---- Charter headers, hygiene, pack-string cleanliness -----------------------------------------
def test_charter_headers_and_source_hygiene():
    assert cs.HANDSFREE_LEVEL == "H0"
    assert cs.DATA_CLASS_MAX == "P0"
    assert len(W09C_CAPABILITY_IDS) == 6
    assert set(W09C_CAPABILITY_IDS) == {
        "hive:cap:C02",
        "hive:cap:C03",
        "hive:cap:C07",
        "hive:cap:C08",
        "hive:cap:C09",
        "hive:cap:C20",
    }
    src = Path(cs.__file__).read_text(encoding="utf-8")
    low = src.lower()
    for forbidden in ("litellm", "mellow", "agpl", "http://", "https://", "pickle", "eval(", "exec("):
        assert forbidden not in low, f"forbidden token {forbidden!r} found in capability_smoke.py"
    lint = pp.lint_pack_strings([Path(cs.__file__).resolve()])
    assert lint["ok"] is True, f"pack string leak: {lint['violations']}"


# ---- All 6 starter panels & stdlib fallbacks ---------------------------------------------------
@pytest.mark.parametrize("cap_id", W09C_CAPABILITY_IDS)
def test_each_starter_panel_passes_with_six_plus_cases_and_all_kinds(cap_id):
    cases = cs.DEFAULT_PANEL_RUNNERS[cap_id]()
    assert len(cases) >= 6
    kinds = {c["kind"] for c in cases}
    assert set(cs.REQUIRED_CASE_KINDS).issubset(kinds)
    for c in cases:
        assert set(c) == {"case_id", "kind", "passed", "detail", "duration_ms"}
        assert c["passed"] is True, f"{cap_id} {c['case_id']} failed: {c['detail']}"
        assert isinstance(c["duration_ms"], float) and c["duration_ms"] >= 0.0
    assert evaluate_panel_readiness(cases, model_calls=0) == "SMOKE_PASSED"


def test_total_starter_cases_at_least_36():
    total = sum(len(fn()) for fn in cs.DEFAULT_PANEL_RUNNERS.values())
    assert total >= 36


def test_c02_stdlib_fallback_matches_exact_math():
    assert cs.verify_math_expression("(3/4 + 5/6) * 12", use_sympy=False)["value"] == "19"
    assert cs.solve_linear_equation("3*x - 7", "2*x + 5", use_sympy=False)["value"] == "12"
    assert cs.verify_algebraic_identity("(x + 3)**2", "x**2 + 6*x + 9", use_sympy=False)["identical"] is True
    assert cs.verify_algebraic_identity("(x + 2)**2", "x**2 + 4", use_sympy=False)["identical"] is False
    assert cs.verify_math_expression("10 / (5 - 5)", use_sympy=False)["error"] == "division_by_zero"
    assert cs.verify_math_expression({"bad": 1}, use_sympy=False)["error"] == "non_numeric_fault"
    assert cs.verify_math_expression("2**100", use_sympy=False)["error"] == "malformed_expression:invalid_exponent"


def test_c03_ast_unsafe_and_malformed_detection():
    dyn_call = "x = " + "".join(("e", "v", "a", "l")) + "('1+1')\n"
    res = cs.analyze_python_source(dyn_call)
    assert res["ok"] is True
    assert any(u["target"] == "".join(("e", "v", "a", "l")) for u in res["unsafe_calls"])
    assert cs.analyze_python_source(123)["error"] == "non_string_source"
    assert cs.analyze_python_source("   ")["error"] == "empty_source"


def test_c09_stdlib_png_fallback_and_pillow_parity():
    raw = cs.build_deterministic_png(16, 12, text_meta={"Author": "secret-owner"})
    insp_std = cs.inspect_png_bytes(raw, use_pillow=False)
    assert insp_std["ok"] is True and insp_std["engine"] == "stdlib_png"
    assert (insp_std["width"], insp_std["height"]) == (16, 12)
    assert insp_std["metadata_chunks"] == ["tEXt"]

    proc_std = cs.process_png_deterministic(raw, target_size=(8, 6), strip_metadata=True, use_pillow=False)
    assert proc_std["ok"] is True and proc_std["engine"] == "stdlib_png"
    assert proc_std["metadata_chunks"] == []
    assert b"secret-owner" not in proc_std["output_bytes"]

    if cs._pil_image is not None:
        proc_pil = cs.process_png_deterministic(raw, target_size=(8, 6), strip_metadata=True, use_pillow=True)
        assert proc_pil["ok"] is True and proc_pil["engine"] == "pillow"
        assert (proc_pil["width"], proc_pil["height"]) == (8, 6)
        assert proc_pil["metadata_chunks"] == []


# ---- T37 / T39 strict honesty ------------------------------------------------------------------
def test_t37_t39_readiness_scorer_never_inflates():
    good = _sample_cases(count=6)
    assert evaluate_panel_readiness(good, model_calls=0) == "SMOKE_PASSED"
    assert evaluate_panel_readiness(good, model_calls=0) not in ("QUALIFIED_SCOPED", "TRIAL_READY")

    # Any failure -> INCONCLUSIVE, never SMOKE_PASSED
    assert evaluate_panel_readiness(_sample_cases(count=6, fail_index=5), model_calls=0) == "INCONCLUSIVE"
    # Fewer than 6 cases -> INCONCLUSIVE
    assert evaluate_panel_readiness(_sample_cases(count=5), model_calls=0) == "INCONCLUSIVE"
    # Missing any of the 4 required kinds -> INCONCLUSIVE
    no_fault = _sample_cases(count=6, kinds=("positive", "negative", "malformed"))
    assert evaluate_panel_readiness(no_fault, model_calls=0) == "INCONCLUSIVE"
    # Non-zero or bool model_calls -> INCONCLUSIVE
    assert evaluate_panel_readiness(good, model_calls=1) == "INCONCLUSIVE"
    assert evaluate_panel_readiness(good, model_calls=True) == "INCONCLUSIVE"  # type: ignore[arg-type]
    # Runner fault -> BLOCKED
    assert evaluate_panel_readiness([], model_calls=0, runner_fault=True) == "BLOCKED"


def test_t37_failing_and_crashing_panels_in_store_never_pass_smoke(tmp_path):
    def _failing_c02():
        return _sample_cases(count=6, fail_index=2)

    def _short_c03():
        return _sample_cases(count=5)

    def _crashing_c07():
        raise RuntimeError("simulated runner fault")

    store = CapabilitySmokeStore(
        tmp_path / "t37.db",
        panel_runners={
            "hive:cap:C02": _failing_c02,
            "hive:cap:C03": _short_c03,
            "hive:cap:C07": _crashing_c07,
        },
    )
    out = store.run_smoke(["hive:cap:C02", "hive:cap:C03", "hive:cap:C07", "hive:cap:C08"], as_of="2026-12-19")
    by_id = {r["capability_id"]: r for r in out["runs"]}
    assert by_id["hive:cap:C02"]["readiness"] == "INCONCLUSIVE" and by_id["hive:cap:C02"]["failed"] == 1
    assert by_id["hive:cap:C03"]["readiness"] == "INCONCLUSIVE" and by_id["hive:cap:C03"]["tested"] == 5
    assert by_id["hive:cap:C07"]["readiness"] == "BLOCKED" and by_id["hive:cap:C07"]["tested"] == 0
    assert by_id["hive:cap:C08"]["readiness"] == "SMOKE_PASSED"

    st = store.latest_status()
    assert st["summary"]["total_w09c"] == 6
    assert st["summary"]["smoke_passed"] == 1
    assert st["summary"]["inconclusive"] == 2
    assert st["summary"]["blocked"] == 1
    assert st["summary"]["unknown"] == 2  # C09, C20 never run
    assert st["model_calls"] == 0

    # Failures are faithfully preserved in projection overrides (never inflated, never dropped)
    overrides = store.to_projection_overrides()
    assert set(overrides) == {"hive:cap:C02", "hive:cap:C03", "hive:cap:C07", "hive:cap:C08"}
    assert overrides["hive:cap:C02"]["readiness"] == "INCONCLUSIVE"
    assert overrides["hive:cap:C03"]["readiness"] == "INCONCLUSIVE"
    assert overrides["hive:cap:C07"]["readiness"] == "BLOCKED"
    assert overrides["hive:cap:C08"]["readiness"] == "SMOKE_PASSED"

    doc = pp.build_current_projection(
        as_of="2026-12-19",
        status_overrides=overrides,
        evidence_index=store.evidence_index(),
    )
    assert pp.validate_projection(doc, evidence_index=store.evidence_index()) == {"ok": True, "errors": []}


# ---- Input validation --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_caps",
    [
        [],
        "hive:cap:C02",
        ["hive:cap:C01"],
        ["hive:cap:C99"],
        ["C02"],
        [123],
        [None],
        ["hive:cap:C02", "hive:cap:C10"],
    ],
)
def test_run_smoke_rejects_invalid_capability_args(tmp_path, bad_caps):
    store = CapabilitySmokeStore(tmp_path / "val.db")
    with pytest.raises(ValueError):
        store.run_smoke(bad_caps)  # type: ignore[arg-type]


def test_run_smoke_rejects_bad_as_of(tmp_path):
    store = CapabilitySmokeStore(tmp_path / "date.db")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        store.run_smoke(["hive:cap:C02"], as_of="12/19/2026")


# ---- SQLite WAL durability & reload ------------------------------------------------------------
def test_sqlite_wal_persistence_and_reload(tmp_path):
    db_path = tmp_path / "smoke.db"
    store = CapabilitySmokeStore(db_path)

    # Confirm WAL mode is active
    conn = sqlite3.connect(str(db_path))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"
    finally:
        conn.close()

    # Fresh store: all 6 UNKNOWN
    empty = store.latest_status()
    assert empty["ok"] is True
    assert empty["model_calls"] == 0
    assert empty["summary"] == {
        "total_w09c": 6,
        "smoke_passed": 0,
        "unknown": 6,
        "inconclusive": 0,
        "blocked": 0,
        "total_cases_run": 0,
        "model_calls": 0,
    }
    assert store.to_projection_overrides() == {}
    assert store.evidence_index() == {}

    # Partial run leaves unrun capabilities UNKNOWN
    store.run_smoke(["hive:cap:C02", "hive:cap:C20"], as_of="2026-12-19")
    partial = store.latest_status()
    assert partial["summary"]["smoke_passed"] == 2
    assert partial["summary"]["unknown"] == 4

    # Full run covers all 6 capabilities (>= 36 cases, 0 model calls)
    full_run = store.run_smoke(as_of="2026-12-19")
    assert full_run["ok"] is True
    assert full_run["model_calls"] == 0
    assert full_run["summary"]["smoke_passed"] == 6
    assert full_run["summary"]["total_cases_run"] >= 36

    # Reload from disk into a fresh store instance
    reloaded = CapabilitySmokeStore(db_path)
    st_orig = store.latest_status()
    st_reload = reloaded.latest_status()
    assert st_reload == st_orig
    assert st_reload["summary"]["total_w09c"] == 6
    assert st_reload["summary"]["smoke_passed"] == 6
    assert st_reload["summary"]["unknown"] == 0
    assert st_reload["summary"]["inconclusive"] == 0
    assert st_reload["summary"]["total_cases_run"] >= 36
    assert st_reload["summary"]["model_calls"] == 0
    assert st_reload["model_calls"] == 0
    assert reloaded.verify_integrity() == {"ok": True, "rows_checked": 8, "errors": []}


# ---- Tamper & symlink/junction/path refusal ----------------------------------------------------
def test_path_refusals_directory_and_container(tmp_path):
    with pytest.raises(ValueError, match="directory"):
        CapabilitySmokeStore(tmp_path)
    with pytest.raises(Exception):
        CapabilitySmokeStore("//server/share/smoke.db")
    with pytest.raises(Exception):
        CapabilitySmokeStore("/mnt/c/smoke.db")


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
        CapabilitySmokeStore(link_dir / "smoke.db")


def test_sqlite_tamper_detection_and_db_check_constraint(tmp_path):
    db_path = tmp_path / "tamper.db"
    store = CapabilitySmokeStore(db_path)
    store.run_smoke(["hive:cap:C02"], as_of="2026-12-19")

    # SQLite CHECK constraint blocks inflating readiness to QUALIFIED_SCOPED / TRIAL_READY directly
    conn = sqlite3.connect(str(db_path))
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE smoke_runs SET readiness = 'QUALIFIED_SCOPED'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE smoke_runs SET readiness = 'TRIAL_READY'")

        # Tamper with stored receipt_sha256 -> verify_integrity and reads fail closed
        conn.execute("UPDATE smoke_runs SET receipt_sha256 = ?", ("0" * 64,))
        conn.commit()
    finally:
        conn.close()

    integrity = store.verify_integrity()
    assert integrity["ok"] is False and integrity["errors"]
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store.latest_status()
    with pytest.raises(TamperDetectedError, match="receipt_sha256 mismatch"):
        store.to_projection_overrides()


def test_sqlite_tamper_readiness_with_recomputed_receipt_still_rejected(tmp_path):
    db_path = tmp_path / "tamper_honesty.db"
    store = CapabilitySmokeStore(
        db_path,
        panel_runners={"hive:cap:C02": lambda: _sample_cases(count=6, fail_index=0)},
    )
    store.run_smoke(["hive:cap:C02"], as_of="2026-12-19")

    # Even if attacker recomputes receipt_sha256 after flipping INCONCLUSIVE -> SMOKE_PASSED,
    # readiness cross-check against cases_json catches the lie fail-closed!
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM smoke_runs WHERE capability_id='hive:cap:C02'").fetchone()
        forged_sha = cs._compute_run_receipt(
            run_id=row["run_id"],
            capability_id=row["capability_id"],
            readiness="SMOKE_PASSED",
            tested=row["tested"],
            passed=row["passed"],
            failed=row["failed"],
            model_calls=row["model_calls"],
            cases_json=row["cases_json"],
            as_of=row["as_of"],
        )
        conn.execute(
            "UPDATE smoke_runs SET readiness='SMOKE_PASSED', receipt_sha256=? WHERE seq=?",
            (forged_sha, row["seq"]),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(TamperDetectedError, match="readiness mismatch"):
        store.latest_status()


# ---- pantheon_projection round-trip ------------------------------------------------------------
def test_pantheon_projection_round_trip_validates_with_zero_errors(tmp_path):
    store = CapabilitySmokeStore(tmp_path / "proj.db")
    store.run_smoke(as_of="2026-12-19")

    overrides = store.to_projection_overrides()
    ev_index = store.evidence_index()
    assert set(overrides) == set(W09C_CAPABILITY_IDS)
    assert list(ev_index.keys()) == [cs.SMOKE_MANIFEST]
    assert _SHA256_RE.match(ev_index[cs.SMOKE_MANIFEST])

    for cid, ov in overrides.items():
        assert ov["readiness"] == "SMOKE_PASSED"
        assert ov["scope"] == "w09c-deterministic-smoke"
        assert ov["as_of"] == "2026-12-19"
        assert ov["verifier"] == "deterministic.exact"
        assert ov["tested"] >= 6
        assert ov["held_out"] == 0
        assert len(ov["evidence"]) == 1
        ev = ov["evidence"][0]
        assert set(ev) == {"note_id", "manifest", "sha256"}
        assert ev["manifest"] == "implementation/focus11-w09c-smoke-publication.json"
        assert ev["sha256"] == ev_index[cs.SMOKE_MANIFEST]

    doc = pp.build_current_projection(
        as_of="2026-12-19",
        source_head="abcdef1",
        status_overrides=overrides,
        evidence_index=ev_index,
    )
    assert pp.validate_projection(doc, evidence_index=ev_index) == {"ok": True, "errors": []}
    assert pp.validate_projection(doc) == {"ok": True, "errors": []}

    caps = {r["id"]: r for r in doc["status"]["capabilities"]}
    assert len(caps) == 26
    for cid in W09C_CAPABILITY_IDS:
        assert caps[cid]["readiness"] == "SMOKE_PASSED"
        assert caps[cid]["verifier"] == "deterministic.exact"
        assert caps[cid]["held_out"] == 0
    # Non-W09c capabilities remain UNKNOWN
    assert caps["hive:cap:C01"]["readiness"] == "UNKNOWN"
    assert caps["hive:cap:C26"]["readiness"] == "UNKNOWN"

    # Zero private paths anywhere in serialized projection or publication manifest
    serialized = json.dumps(doc) + json.dumps(store.publication_manifest())
    assert "D:" not in serialized and "C:" not in serialized and "\\" not in serialized
