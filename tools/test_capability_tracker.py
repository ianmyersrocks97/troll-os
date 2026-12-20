"""Tracker controls. Never create training or live adjudication evidence."""
import json
import sqlite3

import pytest

from tools import capability_tracker as ct, local_report


def inputs():
    return ((ct.ROOT / ct.TABLE).read_text(encoding="utf-8"),
            (ct.ROOT / ct.LEDGER).read_text(encoding="utf-8"),
            ct.catalog.load_catalog_rows(ct.ROOT / ct.CSV))


def test_mapping_and_rank_evidence_are_distinct():
    ranks, items = ct.inventory(*inputs())
    assert len(ranks) == 40 and tuple(items) == ct.IDS
    assert {r["rank"] for r in ranks if r["count"] == 0} == {3, 12, 15, 19, 20, 40}
    assert len({r["capability"] for r in items.values()}) == 500
    assert sum(i["catalog_route_updated"] for i in items.values()) == 7
    assert "speech cues only" in items["HIVE-298"]["secondary"]
    assert all(i["direct_evidence"] == "NOT_RUN" for i in items.values())


@pytest.mark.parametrize("old,new", [
    ("| HIVE-002 |", "| HIVE-001 |"), ("| HIVE-500 |", "| HIVE-501 |"),
    ("| L1 | Calculator / Python math |", "| L4 | Calculator / Python math |"),
    ("| 26 | Spreadsheets and analysis |", "| 27 | Research and comparison |"),
    ("speech cues only", "facial cues"), ("| 38 | Cross-device continuity and compute | 2 |",
                                        "| 38 | Cross-device continuity and compute | 22 |"),
])
def test_rejects_corrupted_mapping_and_rank_totals(old, new):
    mapping, ledger, catalog = inputs()
    assert old in mapping
    with pytest.raises(ValueError):
        ct.inventory(mapping.replace(old, new, 1), ledger, catalog)


def test_rejects_mismatched_sources():
    mapping, ledger, entries = inputs()
    with pytest.raises(ValueError, match="rank"):
        ct.inventory(mapping, ledger.replace("| 40 |", "| 39 |", 1), entries)
    with pytest.raises(ValueError, match="S07"):
        ct.inventory(mapping, ledger, entries, source="unrelated")
    with pytest.raises(ValueError, match="catalog"):
        ct.inventory(mapping, ledger, [*entries, entries[0]])
    entries[0]["capability"] += " wrong"
    with pytest.raises(ValueError, match="HIVE-001"):
        ct.inventory(mapping, ledger, entries)


def test_real_registry_reports_callable_coverage_without_promoting():
    doc = ct.build()
    assert doc["catalog_gate"] is True and doc["summary"]["mapped"] == 500
    expected = sum(k in ct.catalog.CATALOG_BINDINGS for k in ct.IDS)
    assert doc["summary"]["bindings"]["resolved"] == expected
    assert doc["summary"]["direct_evidence"] == {"NOT_RUN": 500}
    assert doc["summary"]["rank_evidence"] == {
        "repeatably verified": 21, "demonstrated": 11, "connected": 6, "proposed": 2}
    assert "HIVE-501" not in doc["capabilities"]
    assert "HIVE-001" in doc["capabilities"]


def test_unresolved_or_changed_binding_is_visible():
    _, items = ct.inventory(*inputs())
    with pytest.raises(ValueError, match="partial"):
        ct.attach_bindings(items, {"verified_entries": [], "failed_bindings": []})
    ct.attach_bindings(items, {"verified_entries": [],
                               "failed_bindings": [{"id": k} for k in ct.catalog.CATALOG_BINDINGS]})
    assert items["HIVE-001"]["binding"] == "failed"


def test_no_field_evidence_by_default():
    field = ct.field_evidence()
    assert field["human_B1"] == {"floors": {"signed": 100, "declines": 30, "groups": 5},
                                 "status": "NOT_RUN", "observed": None}
    assert field["independent_adjudication"] == {
        "status": "NOT_RUN", "verifiers": [], "floors": {"5pct": 59, "1pct": 299}}


def test_snapshots_are_read_only_and_empty_is_not_success(tmp_path):
    db = tmp_path / "snapshot.sqlite"
    with pytest.raises(ValueError):
        ct.field_evidence(episodes=db)
    with pytest.raises(ValueError):
        ct.field_evidence(adjudications=db)
    assert not db.exists()
    from scaffold.v4_governance import episodes_and_reports as er
    conn = sqlite3.connect(db)
    try:
        conn.executescript(er._SCHEMA + ct.vc._SCHEMA)
    finally:
        conn.close()
    before = db.read_bytes()
    field = ct.field_evidence(episodes=db, public_key="ab" * 32, adjudications=db)
    assert field == ct.field_evidence()
    assert before == db.read_bytes() and list(tmp_path.iterdir()) == [db]
    (tmp_path / "snapshot.sqlite-wal").write_bytes(b"uncommitted")
    with pytest.raises(ValueError, match="checkpointed"):
        ct.field_evidence(adjudications=db)


def test_no_synthetic_origin_or_bad_signatures(monkeypatch):
    bad = dict(episode_id=1, origin="synthetic_calibration_fixture", outcome="edit",
               task_id="DO-NOT-REVEAL", capability_id="fixture", edit_diff=None,
               ts_utc=0.0, signature="00" * 64)
    monkeypatch.setattr(ct, "read_snapshot", lambda *a: [bad])
    with pytest.raises(ValueError, match="origin"):
        ct.episode_counts(None, "ab" * 32)
    bad["origin"] = "user"
    with pytest.raises(Exception) as exc:
        ct.episode_counts(None, "ab" * 32)
    assert "DO-NOT-REVEAL" not in str(exc.value)


def test_cannot_pool_verifiers_or_accept_same_family(monkeypatch):
    # Three tiny, explicitly non-evidentiary negative controls, never saved to the tracker.
    base = dict(verifier_id="test", case_id="invalid", model_family="Builder", builder_family="builder ",
                verifier_verdict=1, ground_truth=0)
    other = dict(base, verifier_id="control", model_family="different")
    monkeypatch.setattr(ct, "read_snapshot", lambda *a: [base, other])
    a, b = ct.adjudication_counts(None)
    assert a["dependent_rows"] == 1 and a["independent_accepts"] == 0
    assert b["false_accepts"] == b["independent_accepts"] == 1
    assert not any(i["stage_5pct"] or i["stage_1pct"] for i in [a, b])
    assert "builder" not in json.dumps([a, b]).lower()
    monkeypatch.setattr(ct, "read_snapshot", lambda *a: [other, other])
    with pytest.raises(ValueError, match="duplicate"):
        ct.adjudication_counts(None)


def test_changed_and_duplicate_binding_rows_are_rejected():
    _, items = ct.inventory(*inputs())
    live = [{"id": k, "callable_ref": v["callable_ref"]} for k, v in ct.catalog.CATALOG_BINDINGS.items()]
    result = {"verified_entries": live, "failed_bindings": []}
    live.append(live[0])
    with pytest.raises(ValueError, match="duplicate"):
        ct.attach_bindings(items, result)
    live.pop()
    next(x for x in live if x["id"] == "HIVE-001")["callable_ref"] = "obsolete:binding"
    with pytest.raises(ValueError, match="stale"):
        ct.attach_bindings(items, result)


def test_cli_report_collision_and_missing_parent_are_private(tmp_path, monkeypatch, capsys):
    report = {"summary": {"mapped": 500}, "catalog_gate": True, "field_evidence": ct.field_evidence()}
    monkeypatch.setattr(ct, "build", lambda **kw: report)
    target = tmp_path / "DO-NOT-PRINT.json"
    assert ct.main(["--out", str(target)]) == 0
    assert json.loads(capsys.readouterr().out) == report
    before = target.read_bytes()
    assert json.loads(before) == report
    report["catalog_gate"] = False
    assert ct.main([]) == 1
    capsys.readouterr()
    for path in (target, tmp_path / "missing" / target.name):
        assert ct.main(["--out", str(path)]) == 2
        io = capsys.readouterr()
        assert not io.out and io.err.startswith("Evidence check failed (")
        assert "Traceback" not in io.err and target.name not in io.err and str(tmp_path) not in io.err
    assert target.read_bytes() == before and list(tmp_path.iterdir()) == [target]


def test_failed_report_never_publishes_partial_output(tmp_path, monkeypatch, capsys):
    target = tmp_path / "not-for-disclosure.json"
    def fail(_fd):
        raise OSError("not-for-disclosure")
    with monkeypatch.context() as m:
        m.setattr(ct, "build", lambda **kw: {"summary": {}})
        m.setattr(local_report.os, "fsync", fail)
        assert ct.main(["--out", str(target)]) == 2
    assert capsys.readouterr().err == "Evidence check failed (OSError)\n"
    assert list(tmp_path.iterdir()) == []
