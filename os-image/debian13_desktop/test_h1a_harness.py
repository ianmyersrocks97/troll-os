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


# ---- Home Room kiosk gates (Focus 21 H1b kiosk room) ------------------------------------------------------------

def _room_probe(**over):
    p = {"href": "file:///usr/lib/hexgenie/interface/genesis/HomeRoom.html", "title": "HexGenieOS · Home Room",
         "page": "room", "ready": "true", "room": True,
         "stats": {"frames": 3, "actual": "2.5D", "source": "baked-pose", "idle": True, "reason": "3D unavailable"},
         "ds": {"mode": "2.5D", "art": "ready", "relief": "ready", "god": "fallback"},
         "god": {"path": "fallback", "hidden": True,
                 "label": "God slice unavailable \u00b7 showing existing room \u00b7 3D unavailable"},
         "px": {"w": 1308, "h": 648, "samples": 121084, "lit": 45581, "hash": 1}, "webgl2": False}
    p.update(over)
    return p


def test_room_ready_needs_the_open_panel_the_started_app_and_a_frame(g):
    assert g.room_ready(_room_probe())
    assert not g.room_ready(_room_probe(page=""))                      # desk, not the room
    assert not g.room_ready(_room_probe(ready=None))                   # app still starting
    assert not g.room_ready(_room_probe(room=False))
    assert not g.room_ready(_room_probe(stats={"frames": 0}))
    assert not g.room_ready(_room_probe(stats=None))
    assert not g.room_ready({"_error": {"ok": False}})


def test_blank_canvas_is_never_a_rendered_room(g):
    assert g.non_blank(_room_probe())
    assert not g.non_blank(_room_probe(px={"samples": 1000, "lit": 0}))
    assert not g.non_blank(_room_probe(px={"samples": 100000, "lit": 400}))   # under 1 %
    assert not g.non_blank(_room_probe(px=None))
    ok, why = g.room_render_verdict(_room_probe(px={"samples": 1000, "lit": 0}))
    assert ok is False and "blank" in why


def test_render_path_is_named_and_must_agree_with_webgl2(g):
    assert g.render_path(_room_probe()) == "fallback"
    gl = _room_probe(god={"path": "webgl2"}, stats={"frames": 2, "actual": "3D", "source": "glb-full"}, webgl2=True)
    assert g.render_path(gl) == "webgl2" and g.room_render_verdict(gl)[0] is True
    lying = dict(gl, webgl2=False)
    assert g.room_render_verdict(lying) == (False, "page claims webgl2 but a fresh webgl2 context is refused")
    ok, why = g.room_render_verdict(_room_probe(webgl2=True))                # webgl2 offered but the room fell back
    assert ok is False and "settled on its fallback" in why                  # fallback counts only when WebGL2 is refused
    # the god slice is another canvas: healthy there while the stage shows its 2.5D or stand-in is still a failed room
    for stage in ({"frames": 2, "actual": "2.5D", "source": "baked-pose"}, {"frames": 2, "actual": "3D", "source": "local-fallback"}):
        split = dict(gl, stats=stage)
        assert g.render_path(split) == "fallback" and g.room_render_verdict(split)[0] is False
    ok, why = g.room_render_verdict(dict(gl, god={"path": "fallback", "label": "God slice unavailable"}))
    assert ok is False and "god slice" in why
    assert g.render_path(_room_probe(stats={"frames": 1})) == "unknown"
    assert g.room_render_verdict(_room_probe(stats={"frames": 1}))[0] is False


def test_csp_row_needs_the_console_capture_control(g):
    assert g.csp_verdict(True, []) == ("PASS", None)
    assert g.csp_verdict(True, ["Refused to load"])[0] == "FAIL"
    assert g.csp_verdict(False, [])[0] == "NOT_RUN"          # no proven capture: never a vacuous zero


def test_room_gates_fail_a_page_that_is_not_the_room(g, monkeypatch):
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (False, {"href": g.COMMITTED_URI, "title": "HexGenieOS · Local desk"}))
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 1, "live": True})
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    assert g.gate_room_document()["status"] == "FAIL"
    assert g.gate_room_render()["status"] == "FAIL"


def test_room_document_passes_only_with_every_check(g, monkeypatch):
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 1, "live": True})
    monkeypatch.setattr(g, "file_facts", lambda p: {"path": p})
    monkeypatch.setattr(g, "KIOSK_STATE", str(HERE / "kiosk-state-does-not-exist.json"))
    assert g.gate_room_document()["status"] == "FAIL"          # no kiosk state file naming the committed URI
    state = HERE / "_tmp_kiosk_state.json"
    state.write_text(json.dumps({"uri": g.COMMITTED_URI}), "utf-8")
    try:
        monkeypatch.setattr(g, "KIOSK_STATE", str(state))
        row = g.gate_room_document()
        assert row["status"] == "PASS" and all(row["measured"]["checks"].values())
        monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe(title="HexGenieOS · Local desk", room=False)))
        assert g.gate_room_document()["status"] == "FAIL"      # the flat desk document is not the Home Room
    finally:
        state.unlink()


def test_room_render_row_names_the_path_and_never_lets_the_screenshot_decide(g, monkeypatch):
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False, "error": "grim missing"})
    row = g.gate_room_render()
    assert row["status"] == "PASS" and row["measured"]["render_path"] == "fallback"
    assert row["measured"]["screenshot"]["captured"] is False      # no screenshot, same verdict
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe(px={"samples": 1000, "lit": 0})))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": True, "bytes": 99})
    assert g.gate_room_render()["status"] == "FAIL"                # a screenshot cannot pass a blank room


def test_recovery_record_keeps_the_fields_h1a_never_recorded(g, monkeypatch):
    snap = {"ok": True, "generation": 4, "live": True, "phase": "live", "termination_reason": "terminated-by-api",
            "failure": None, "terminate_error": None, "overlaps_refused": 0, "recovering": False, "bridge": True}
    monkeypatch.setattr(g, "ping", lambda: dict(snap))
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    monkeypatch.setattr(g.time, "monotonic", lambda: 107.25)
    rec = g.recovery_record(100.0, dict(snap, termination_reason=None))
    assert rec["elapsed_s"] == 7.25
    for key in ("phase", "termination_reason", "failure", "terminate_error", "overlaps_refused"):
        assert key in rec["at_live"] and key in rec["settled"]
    assert rec["at_live"]["termination_reason"] is None and rec["settled"]["termination_reason"] == "terminated-by-api"
    assert g.state_record({}) == {"ping": "no_answer"}


def test_recovery_gates_carry_the_recovery_record(g, monkeypatch):
    rec = {"elapsed_s": 3.0, "at_live": {"phase": "live"}, "settled": {"phase": "live"}}
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 2, "live": True, "phase": "live"})
    monkeypatch.setattr(g, "reload_via_super_z", lambda: (True, {"generation": 3, "recovery": rec}, "super+z"))
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    monkeypatch.setitem(g.ROOM_FIRST, "path", "fallback")
    row = g.gate_room_recovery()
    assert row["status"] == "PASS" and row["measured"]["recovery"] == rec
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (False, _room_probe(page="")))
    assert g.gate_room_recovery()["status"] == "FAIL"             # recovered, but the room did not come back


def _loading(**over):
    """Right after a load: the pack is still being offered, and the page reads 'fallback' meanwhile."""
    return _room_probe(ds={"god": "loading"}, god={"path": "fallback", "label": "God slice \u00b7 loading pack"},
                       webgl2=True, **over)


def _mounted():
    return _room_probe(ds={"god": "pack"}, god={"path": "webgl2"}, webgl2=True,
                       stats={"frames": 3, "actual": "3D", "source": "glb-full"})


def test_settled_means_a_mounted_slice_or_a_fallback_with_its_reason(g):
    mjs = (HERE.parents[1] / "scaffold/interface/genesis/spatial/god-mount.mjs").read_text("utf-8")
    assert "export const FALLBACK_LABEL = '%s'" % g.GOD_FALLBACK_LABEL in mjs
    assert g.render_settled(_mounted()) and g.render_settled(_room_probe())
    assert not g.render_settled(_loading())
    # before the pack is offered at all the page shows the bare fallback label: not an answer either
    assert not g.render_settled(_room_probe(god={"path": "fallback", "label": g.GOD_FALLBACK_LABEL}))
    assert not g.render_settled(dict(_mounted(), stats={"frames": 3, "actual": "3D", "source": "loading"}))   # stage still loading
    assert not g.render_settled({"_error": {"ok": False}})


def test_render_path_is_settled_not_sampled_once_and_a_timeout_fails(g, monkeypatch):
    seq = iter([_loading(), _loading(), _mounted()])
    monkeypatch.setattr(g, "room_probe", lambda: next(seq))
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    p, waited, settled = g.settle_render(_loading())
    assert settled and g.render_path(p) == "webgl2" and waited >= 0
    monkeypatch.setattr(g, "room_probe", lambda: _loading())
    _p, ok, why, path, _w = g.settled_room(True, _loading(), timeout=0)
    assert ok is False and path is None and "did not settle" in why          # never recorded as 'fallback'


def test_room_render_waits_for_the_slice_before_naming_the_path(g, monkeypatch):
    seq = iter([_loading(), _mounted()])
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _loading()))
    monkeypatch.setattr(g, "room_probe", lambda: next(seq))
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    monkeypatch.setattr(g, "safe", lambda fn, *a: {})
    monkeypatch.setattr(g, "ROOM_FIRST", {})
    row = g.gate_room_render()
    assert row["status"] == "PASS" and row["measured"]["render_path"] == "webgl2" and g.ROOM_FIRST["path"] == "webgl2"
    monkeypatch.setattr(g, "room_probe", lambda: _loading())
    monkeypatch.setattr(g, "GOD_SETTLE_TIMEOUT", 0)
    row = g.gate_room_render()
    assert row["status"] == "FAIL" and g.ROOM_FIRST["path"] is None


def test_recovery_fails_when_first_path_was_webgl2_and_the_room_comes_back_on_fallback(g, monkeypatch):
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 2, "live": True})
    monkeypatch.setattr(g, "reload_via_super_z", lambda: (True, {"generation": 3, "recovery": {}}, "super+z"))
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    monkeypatch.setitem(g.ROOM_FIRST, "path", "webgl2")
    row = g.gate_room_recovery()
    assert row["status"] == "FAIL" and row["measured"]["checks"]["same_render_path_as_first"] is False


def test_png_chunks_rebuild_the_exact_bytes(g):
    import base64
    data = bytes(range(256)) * 50
    parts = g.png_chunks(data, size=100)
    assert all(len(p) <= 100 for p in parts) and base64.b64decode("".join(parts)) == data
    assert g.png_chunks(b"") == [""]


def test_fallback_verdict_needs_webgl_refused_a_non_blank_2d_room_and_no_webgl_path(g):
    off = _room_probe()  # the stand-in probe is a fallback room with webgl2 refused
    assert g.room_fallback_verdict(off)[0] is True
    assert g.room_fallback_verdict(dict(off, webgl2=True))[0] is False                 # patch not in effect
    assert g.room_fallback_verdict(dict(off, px={"samples": 1000, "lit": 0}))[0] is False
    assert g.room_fallback_verdict(dict(off, god={"path": "webgl2"}))[0] is False
    assert g.room_fallback_verdict(dict(off, stats={"frames": 2, "actual": "3D"}))[0] is False
    assert g.room_fallback_verdict(dict(off, page=""))[0] is False


def test_fallback_gate_always_puts_webgl_back_and_needs_a_fallback_room_in_between(g, monkeypatch):
    ops, rooms = [], iter([_mounted(), _room_probe(), _mounted()])
    monkeypatch.setattr(g, "set_webgl", lambda enabled: ops.append(enabled) or {"ok": True})
    monkeypatch.setattr(g, "reload_page", lambda: (True, {"generation": 9}))
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, next(rooms)))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    row = g.gate_room_fallback()
    assert row["status"] == "PASS" and ops == [False, True]            # off for one load, then restored
    assert row["measured"]["path_before"] == "webgl2" and row["measured"]["webgl_restored"]["render_path"] == "webgl2"
    # the second load still ran WebGL: the no-WebGL script did not take effect, so there is no fallback to credit
    ops.clear()
    rooms = iter([_mounted(), _mounted(), _mounted()])
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, next(rooms)))
    assert g.gate_room_fallback()["status"] == "FAIL" and ops == [False, True]
    # WebGL is back and the stage draws 3D, but the slice failed or never finished loading: not a recovered room
    monkeypatch.setattr(g, "GOD_SETTLE_TIMEOUT", 0)
    monkeypatch.setattr(g, "settle_render", lambda p, timeout=0, real=g.settle_render: real(p, 0))
    for last in (dict(_mounted(), god=_room_probe()["god"], ds={"god": "fallback"}), dict(_loading(), stats=_mounted()["stats"])):
        rooms = iter([_mounted(), _room_probe(), last])
        monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, next(rooms)))
        row = g.gate_room_fallback()
        assert row["status"] == "FAIL" and row["measured"]["webgl_restored"]["verdict"]
    ops.clear()
    # the kiosk refused the op (no gate socket): FAIL, and nothing is reloaded
    ops.clear()
    monkeypatch.setattr(g, "set_webgl", lambda enabled: ops.append(enabled) or {"ok": False})
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _mounted()))
    assert g.gate_room_fallback()["status"] == "FAIL"


def test_cpu_percent_separates_guest_work_from_host_steal(g):
    a = {"user": 0, "system": 0, "idle": 0, "iowait": 0, "irq": 0, "steal": 0}
    b = {"user": 30, "system": 10, "idle": 40, "iowait": 0, "irq": 0, "steal": 20}
    assert g.cpu_percent(a, b) == {"busy_pct": 40.0, "iowait_pct": 0.0, "steal_pct": 20.0}


def _desk(place, page, open_="false", buds=True):
    return {"place": place, "page": page, "open": open_, "buds": buds, "room": page == "room"}


HOME_ROOM = _desk("HOME ROOM", "room")


def _keys_rig(g, monkeypatch, after_key):
    """A tiny kiosk: F2 opens the menu, the first bud opens a page, `after_key` says where a later key lands."""
    state = {"now": HOME_ROOM, "keys": []}

    def press(names):
        state["keys"].append(names[0])
        if names[0] == "f2" and state["now"]["open"] == "false":
            state["now"] = _desk("HOME", "", "true", False)
        else:
            state["now"] = after_key(names[0])

    def open_first_bud():
        state["now"] = _desk("SETTINGS", "settings")
        return state["now"]
    monkeypatch.setattr(g, "press", press)
    monkeypatch.setattr(g, "open_first_bud", open_first_bud)
    monkeypatch.setattr(g, "page_json", lambda src: dict(state["now"]))
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "ensure_helper", lambda: True)
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": 5, "live": True})
    return state


def test_room_home_needs_every_key_to_land_in_the_home_room(g, monkeypatch):
    state = _keys_rig(g, monkeypatch, lambda key: HOME_ROOM)
    row = g.gate_room_home()
    assert row["status"] == "PASS" and {"esc", "f2", "home"} <= set(state["keys"])
    assert [s["step"] for s in row["measured"]["steps"]][-1] == "home_key_in_room"
    _keys_rig(g, monkeypatch, lambda key: _desk("HOME", ""))      # the old behaviour: the flat desk rest state
    assert g.gate_room_home()["status"] == "FAIL"
    _keys_rig(g, monkeypatch, lambda key: _desk("SETTINGS", "settings") if key == "home" else HOME_ROOM)
    row = g.gate_room_home()
    assert row["status"] == "FAIL" and [s["step"] for s in row["detail"] and row["measured"]["steps"] if not s["ok"]]


def test_escape_home_expects_the_home_room(g, monkeypatch):
    _keys_rig(g, monkeypatch, lambda key: HOME_ROOM)
    monkeypatch.setattr(g, "state_record", lambda: {})
    assert g.gate_escape_home()["status"] == "PASS"
    _keys_rig(g, monkeypatch, lambda key: _desk("HOME", ""))
    monkeypatch.setattr(g, "state_record", lambda: {})
    assert g.gate_escape_home()["status"] == "FAIL"


def _flat_rig(g, monkeypatch, state=None, href=None, refused="effects_refused", text=400):
    flat = {"fallback_reason": "load_failed", "uri": g.FLAT_URI, "notice": "... showing the flat desk ...", **(state or {})}
    monkeypatch.setattr(g, "wait_flat", lambda reason, timeout=90: (
        flat["fallback_reason"] == reason, {"href": flat["uri"], "text": text, "room": False, "ready": "true"}, flat))
    monkeypatch.setattr(g, "ensure_helper", lambda: True)
    monkeypatch.setattr(g, "positive_control", lambda tag: (True, {"ok": True}, {}))
    monkeypatch.setattr(g, "page_call", lambda *a, **k: {"ok": False, "error": refused})
    monkeypatch.setattr(g, "page_eval", lambda src: {"value": href or g.FLAT_URI})
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)


@pytest.mark.parametrize("broken,failed_check", [
    ({}, None), ({"state": {"notice": None}}, "labelled"), ({"text": 0}, "not_blank"),
    ({"state": {"uri": "file:///elsewhere"}}, "flat_page_live"), ({"refused": None}, "effects_refused"),
    ({"href": "file:///usr/lib/hexgenie/interface/genesis/HomeRoom.html"}, "page_cannot_navigate_to_room")])
def test_flat_fallback_needs_a_labelled_non_blank_page_under_the_same_rules(g, monkeypatch, broken, failed_check):
    _flat_rig(g, monkeypatch, **broken)
    checks, _facts = g.flat_checks("load_failed")
    assert [k for k, v in checks.items() if not v] == ([failed_check] if failed_check else [])


def test_load_fallback_gate_hides_the_room_and_always_puts_it_back(g, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "HIDE_DIR", str(tmp_path / "hide"))
    monkeypatch.setattr(g.shutil, "copyfile", lambda a, b: Path(b).write_text("flat"))
    monkeypatch.setattr(g, "sh", lambda argv, timeout=60: ran.append(argv[0]) or (0, "", ""))
    monkeypatch.setattr(g.os.path, "exists", lambda p: False)
    monkeypatch.setattr(g, "reload_via_super_z", lambda: (True, {"recovery": {}}, "super+z"))
    monkeypatch.setattr(g, "flat_checks", lambda reason: ({"flat_page_live": True}, {}))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    monkeypatch.setattr(g, "retry_room", lambda: (True, {}))
    assert g.gate_room_load_fallback()["status"] == "PASS" and ran == ["mount", "umount"]

    def boom(reason):
        raise RuntimeError("probe died")
    ran.clear()
    monkeypatch.setattr(g, "flat_checks", boom)
    assert g.run_gate("room_load_fallback")["status"] == "FAIL" and ran == ["mount", "umount"]
    ran.clear()
    monkeypatch.setattr(g, "sh", lambda argv, timeout=60: (32, "", "not permitted"))
    assert g.gate_room_load_fallback()["status"] == "NOT_RUN"       # never a pass without hiding the file


def test_crash_fallback_gate_kills_exact_pids_and_needs_reloads_then_the_flat_page(g, monkeypatch):
    killed, gen = [], {"n": 0}
    states = [{"uri": g.COMMITTED_URI, "fallback_reason": None}] * 2 + [{"uri": g.FLAT_URI, "fallback_reason": "crash_loop"}]
    seq = iter(states)
    monkeypatch.setattr(g, "wait_room", lambda timeout=0: (True, _room_probe()))
    monkeypatch.setattr(g, "kiosk_pid", lambda: 100)
    monkeypatch.setattr(g, "wait_live", lambda timeout=0: (True, {}))
    monkeypatch.setattr(g, "web_processes", lambda pid: [200 + len(killed)])
    monkeypatch.setattr(g.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(g, "ping", lambda: {"ok": True, "generation": gen["n"]})
    monkeypatch.setattr(g, "wait_reload", lambda before, timeout=0: (True, {}))
    monkeypatch.setattr(g, "kiosk_state", lambda: next(seq))
    monkeypatch.setattr(g, "flat_checks", lambda reason: ({"flat_page_live": reason == "crash_loop"}, {}))
    monkeypatch.setattr(g, "capture_screenshot", lambda tag: {"captured": False})
    monkeypatch.setattr(g, "retry_room", lambda: (True, {}))
    assert g.gate_room_crash_fallback()["status"] == "PASS" and killed == [(200, 9), (201, 9), (202, 9)]
    killed.clear()
    seq = iter([{"uri": g.FLAT_URI, "fallback_reason": "crash_loop"}] * 3)  # gave up on the first crash
    assert g.gate_room_crash_fallback()["status"] == "FAIL"
