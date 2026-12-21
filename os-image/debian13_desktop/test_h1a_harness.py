"""H1a harness fixes (review A4 positive controls, A5 provenance, p95 tail, Stop-key note). No KVM."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "rootfs_overlay" / "usr" / "libexec" / "hexgenie"))

import kvm_runner  # noqa: E402
import payload_packager  # noqa: E402


def _gates():
    spec = importlib.util.spec_from_file_location("h1a_gates_harness", HERE / "guest" / "h1a_kiosk_gates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def g(monkeypatch):
    mod = _gates()
    mod.ROWS.clear()
    monkeypatch.setattr(mod, "IN_GUEST", False)
    monkeypatch.setattr(mod, "diag", lambda: {"stub": True})
    return mod


def _dead(g, monkeypatch, calls):
    """A dead bridge: the page never answers. Any refusal-looking reply must not be graded."""
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 3, "live": False, "phase": "failed"})

    def page_call(req_id, path="/api/health", method="GET", body=None, timeout=8):
        calls.append(req_id)
        # a dead adapter still "refuses": exactly the reply a vacuous refusal gate would accept
        return {"ok": False, "id": req_id, "cap": "", "error": {"fb1": "forbidden_method", "ef1": "effects_refused",
                                                                 "ef2": "effects_refused"}.get(req_id, "not_ready")}
    monkeypatch.setattr(g, "page_call", page_call)
    monkeypatch.setattr(g, "ensure_helper", lambda: True)


@pytest.mark.parametrize("gate,control_id", [("forbidden", "fb0"), ("effects", "ef0"), ("wrong_document", "wd0"),
                                              ("stale_capability", "st0"), ("subframe", "sf0")])
def test_refusal_gates_fail_on_a_dead_bridge_and_never_grade_the_refusal(g, monkeypatch, gate, control_id):
    calls = []
    _dead(g, monkeypatch, calls)
    row = g.HANDLERS[gate]()
    assert row["status"] == "FAIL"
    assert "positive control failed" in json.dumps(row["detail"])
    assert calls == [control_id]  # stopped at the control: the refusal request was never even sent


def _live(g, monkeypatch, calls, refusals):
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 4, "live": True, "phase": "live"})
    monkeypatch.setattr(g, "ensure_helper", lambda: True)

    def page_call(req_id, path="/api/health", method="GET", body=None, timeout=8):
        calls.append(req_id)
        if req_id in refusals:
            return {"ok": False, "id": req_id, "cap": "c" * 32, "error": refusals[req_id]}
        return {"ok": True, "id": req_id, "cap": "c" * 32, "result": {"ok": True}}
    monkeypatch.setattr(g, "page_call", page_call)


def test_refusal_gates_pass_only_with_a_control_then_the_refusal(g, monkeypatch):
    calls = []
    _live(g, monkeypatch, calls, {"fb1": "forbidden_method", "ef1": "effects_refused", "ef2": "effects_refused"})
    f, e = g.gate_forbidden(), g.gate_effects()
    assert f["status"] == "PASS" and e["status"] == "PASS"
    assert calls == ["fb0", "fb1", "ef0", "ef1", "ef2"]
    assert f["measured"]["positive_control"]["ok"] is True


def test_refusal_that_is_the_wrong_code_still_fails_even_with_a_good_control(g, monkeypatch):
    calls = []
    _live(g, monkeypatch, calls, {"fb1": "malformed"})
    assert g.gate_forbidden()["status"] == "FAIL"


def test_subframe_row_is_labelled_a_csp_boundary_check(g, monkeypatch):
    assert "CSP / non-execution boundary check" in g.SUBFRAME_LABEL
    assert "NOT sender-frame enforcement" in g.SUBFRAME_LABEL and "Not proven" in g.SUBFRAME_LABEL
    assert "frame-src" in g.SUBFRAME_LABEL


def test_subframe_gate_needs_the_control_before_and_after_in_the_same_document(g, monkeypatch):
    calls = []
    _live(g, monkeypatch, calls, {})
    seq = {"n": 0}

    def eval_(src):
        return {"value": "created"}

    def pj(src):
        if "sf:window" in src:
            return {"sf": json.dumps({"top": False, "handler_visible": False, "attr": None, "own_reply": None,
                                      "top_reply": None, "same_origin": True}), "csp": ["frame-src|file"]}
        if "csp)" in src or "csp" in src and "JSON.stringify(window.__hgGate.csp)" in src:
            return ["frame-src|file"]
        return {}
    monkeypatch.setattr(g, "page_eval", eval_)
    monkeypatch.setattr(g, "page_json", pj)
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    gens = iter([4, 5])  # generation changes between the controls: a different document
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": next(gens, 5), "live": True})
    row = g.gate_subframe()
    assert calls[0] == "sf0" and calls[-1] == "sf9"
    assert row["status"] == "FAIL"  # not the same live document across the controls


def test_p95_row_records_max_and_tail_counts_and_keeps_the_criterion():
    g = _gates()
    samples = [20.0] * 190 + [30.0] * 6 + [300.0, 400.0, 1200.0, 4900.0]
    ok, m = g.p95_verdict(samples, 0)
    assert ok is True and m["p95_ms"] == 20.0  # unchanged: nearest-rank p95 over 200
    assert m["max_ms"] == 4900.0 and m["over_250_ms"] == 4 and m["over_1000_ms"] == 2
    assert "reported, not graded" in m["criterion"]


def test_p95_gate_emits_a_separate_warn_row_for_samples_over_one_second(g, monkeypatch):
    samples = [20.0] * 205 + [1500.0] * 3 + [30.0] * 2
    state = {"n": 0}

    def pj(src):
        if "L.done" in src:
            return {"done": True, "i": 215, "err": 0}
        return list(samples)
    monkeypatch.setattr(g, "ensure_helper", lambda: True)
    monkeypatch.setattr(g, "page_attr", lambda: "1")
    monkeypatch.setattr(g, "page_eval", lambda s: {"value": "started"})
    monkeypatch.setattr(g, "page_json", pj)
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    row = g.gate_p95()
    assert row["gate"] == "p95" and row["status"] == "PASS"
    warn = [r for r in g.ROWS if r["status"] == "WARN"]
    assert len(warn) == 1 and warn[0]["gate"] == "p95_tail" and "over 1000 ms" in json.dumps(warn[0]["detail"])
    assert g.aggregate(g.ROWS)["ok"] is True  # WARN is surfaced, it does not change the pass criterion


def test_no_warn_row_when_no_sample_is_over_one_second(g, monkeypatch):
    samples = [20.0] * 210
    monkeypatch.setattr(g, "ensure_helper", lambda: True)
    monkeypatch.setattr(g, "page_attr", lambda: "1")
    monkeypatch.setattr(g, "page_eval", lambda s: {"value": "started"})
    monkeypatch.setattr(g, "page_json", lambda s: {"done": True, "i": 210, "err": 0} if "L.done" in s else samples)
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    g.gate_p95()
    assert not [r for r in g.ROWS if r["status"] == "WARN"]


def test_stop_binding_row_states_that_the_physical_key_mapping_is_not_verified(g, monkeypatch):
    assert "Wayland virtual keyboard" in g.STOP_KEY_NOTE and "NOT verified" in g.STOP_KEY_NOTE
    monkeypatch.setattr(g, "clear_stop", lambda: None)
    monkeypatch.setattr(g, "press", lambda names: None)
    monkeypatch.setattr(g, "wait_stop_file", lambda timeout=10: True)
    monkeypatch.setattr(g, "snapshot_jobs_stop", lambda: {"stop_latched": True})
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    cleared = iter([True, True, False])
    monkeypatch.setattr(g, "snapshot_jobs_stop", lambda: {"stop_latched": next(cleared, False)})
    row = g.gate_stop_latch()
    assert row["measured"]["physical_key_mapping"] == "NOT_VERIFIED" and "NOT verified" in row["measured"]["key_note"]


# ---- A5 provenance ------------------------------------------------------------------------------------------

H = "a" * 64


def _prov(**kw):
    p = {"source_commit": "b" * 40, "tree_dirty": True, "tree_diff_sha256": H, "carried_patch_sha256": "c" * 64,
         "payload_tar_sha256": "d" * 64, "image_raw_sha256": "e" * 64, "firmware": "bios", "variant": "h1a-fix-uncommitted"}
    p.update(kw)
    return p


def test_valid_provenance_accepts_a_complete_block_and_clean_tree():
    assert kvm_runner.valid_provenance(_prov(), "bios") is True
    assert kvm_runner.valid_provenance(_prov(tree_dirty=False, tree_diff_sha256=None, carried_patch_sha256=None), "bios") is True


@pytest.mark.parametrize("field", ["source_commit", "tree_dirty", "payload_tar_sha256", "image_raw_sha256", "firmware",
                                    "variant", "tree_diff_sha256", "carried_patch_sha256"])
def test_judge_refuses_a_report_missing_any_provenance_field(field):
    p = _prov()
    p.pop(field)
    assert kvm_runner.valid_provenance(p, "bios") is False
    assert kvm_runner.judge(*_markers(), "bios", p)["provenance"] is False
    assert kvm_runner.judge(*_markers(), "bios", p)["pass"] is False


def test_provenance_rejects_bad_values():
    assert kvm_runner.valid_provenance(None, "bios") is False
    assert kvm_runner.valid_provenance(_prov(source_commit="zz"), "bios") is False
    assert kvm_runner.valid_provenance(_prov(variant="  "), "bios") is False
    assert kvm_runner.valid_provenance(_prov(firmware="uefi"), "bios") is False  # label must match the boot that ran
    assert kvm_runner.valid_provenance(_prov(tree_dirty=False), "bios") is False  # clean tree cannot carry a diff hash
    assert kvm_runner.valid_provenance(_prov(carried_patch_sha256=None), "bios") is False  # dirty without its patch


def _markers():
    from test_debian13_desktop import _good_markers
    return _good_markers()


def test_report_embeds_provenance_and_surfaces_warnings(tmp_path, monkeypatch):
    b1, b2, b3 = _markers()
    b1["h1a"]["rows"]["p95_tail"] = {"gate": "p95_tail", "status": "WARN", "detail": "2 samples over 1000 ms"}
    prov = _prov()
    prov.pop("firmware")
    prov.pop("image_raw_sha256")
    prov.pop("payload_tar_sha256")
    build = {"guest": {}, "payload": {"tar_sha256": "d" * 64, "manifest_sha256": "f" * 64,
                                      "source_commits": {"unified-v3": "b" * 40}, "provenance": prov},
             "lock_sha256": "x", "vendor_lock_sha256": "y", "console_sha256": "z", "wall_s": 1.0,
             "build_mode": "proof", "include_test_overlay": True}
    monkeypatch.setattr(kvm_runner, "c_free_gb", lambda: 20.0)
    target = tmp_path / "ev.json"
    kvm_runner.report(target, "bios", {}, {}, build, "e" * 64, "e" * 64, [], {1: b1, 2: b2, 3: b3})
    ev = json.loads(target.read_text("utf-8"))
    p = ev["provenance"]
    assert p["firmware"] == "bios" and p["image_raw_sha256"] == "e" * 64 and p["payload_tar_sha256"] == "d" * 64
    assert p["variant"] == "h1a-fix-uncommitted" and p["tree_dirty"] is True and p["source_commit"] == "b" * 40
    assert ev["verdict"]["provenance"] is True
    assert ev["warnings"] and ev["warnings"][0]["gate"] == "p95_tail"
    # the same evidence with the label stripped can never pass
    ev2 = dict(ev)
    ev2.pop("provenance")
    m = ev2["markers"]
    assert kvm_runner.judge(m["boot1"], m["boot2"], m["boot3"], "bios", ev2.get("provenance"))["provenance"] is False


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True,
                   capture_output=True)


def test_tree_provenance_reports_commit_dirty_state_and_hashes(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("one\n")
    _git(tmp_path, "add", "a.txt")
    _git(tmp_path, "commit", "-q", "-m", "c")
    patch = tmp_path.parent / (tmp_path.name + ".patch")
    patch.write_text("the carried patch")
    env = {"HX_VARIANT": "h1a-fix-uncommitted", "HX_PATCH_FILE": str(patch)}
    clean = payload_packager.tree_provenance(tmp_path, env)
    assert clean["tree_dirty"] is False and clean["tree_diff_sha256"] is None and len(clean["source_commit"]) == 40
    assert clean["variant"] == "h1a-fix-uncommitted"
    (tmp_path / "a.txt").write_text("two\n")
    (tmp_path / "new.py").write_text("print(1)\n")
    dirty = payload_packager.tree_provenance(tmp_path, env)
    assert dirty["tree_dirty"] is True and dirty["dirty_path_count"] == 2 and len(dirty["tree_diff_sha256"]) == 64
    assert dirty["carried_patch_sha256"] and dirty["source_commit"] == clean["source_commit"]
    (tmp_path / "new.py").write_text("print(2)\n")  # an untracked file changing must change the hash
    assert payload_packager.tree_provenance(tmp_path, env)["tree_diff_sha256"] != dirty["tree_diff_sha256"]
    assert payload_packager.tree_provenance(tmp_path, {})["variant"] is None
