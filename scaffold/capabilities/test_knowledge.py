"""Executable knowledge contracts, independent checks and refusal boundaries."""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
import secrets
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.knowledge import TOOLS
from scaffold.capabilities.knowledge_base import fixture, sample_cases
from scaffold.capabilities.productivity_base import digest, load, read, write

ITEMS = {tool.number:tool for tool in TOOLS}


def _snapshot(root):
    return {p.relative_to(root).as_posix():digest(p) for p in root.rglob("*") if p.is_file()}


def _run(n, root, data=None, **options):
    tool = ITEMS[n]
    data = {**(tool.example(root) if data is None else data), **options}
    out = tool.run(data,root)
    assert tool.verify(data,out,root)
    return load(root,out["files"][0]) if n != 589 else out


def test_inventory_and_import_boundaries():
    assert len(TOOLS) == 80 and set(ITEMS) == set(range(421,461)) | set(range(561,601))
    assert all(tool.aliases and tool.scope == "bounded" and tool.limits for tool in TOOLS)
    code = """import sys
from scaffold.capabilities import knowledge
prefixes = ('scaffold.memory_store', 'scaffold.learning', 'scaffold.sandbox', 'scaffold.harmonia_channels')
unexpected = [name for name in sys.modules if name.startswith(prefixes)]
assert not unexpected, unexpected
"""
    subprocess.run([sys.executable,"-B","-c",code],check=True,timeout=180,shell=False,cwd=Path(__file__).resolve().parents[2])


@pytest.mark.parametrize("tool",TOOLS,ids=lambda item:item.id)
def test_every_job_produces_replayable_evidence(tool,tmp_path):
    body = tool.example(tmp_path)
    before, original = _snapshot(tmp_path),deepcopy(body)
    with pytest.raises(ValueError):
        tool.run({},tmp_path)
    with pytest.raises(Blocked):
        tool.run({**body,"production":True},tmp_path)
    with pytest.raises(Blocked):
        tool.run({**body,"network":True},tmp_path)
    result = tool.run(body,tmp_path)
    assert original == body and json.dumps(result,allow_nan=False)
    assert tool.verify(body,result,tmp_path)
    assert _snapshot(tmp_path) == {**before,**result["sha256"]}
    assert not set(before).intersection(result["files"])
    first = tmp_path/result["files"][0]
    first.write_bytes(b'{"forged":true}')
    assert not tool.verify(body,result,tmp_path)
    result["sha256"][result["files"][0]] = digest(first)
    assert not tool.verify(body,result,tmp_path)


@pytest.mark.parametrize(("n","patch"),[
    (421,{"selected_ids":["absent"]}),(421,{"term":"rose OR anything"}),(422,{"limit":-1}),
    (423,{"selected_ids":["old","old"]}),(424,{"revision":9}),(425,{"kind":"executable"}),
    (426,{"plan":[{"id":"loop","needs":["loop"],"recipe":{"id":"norm","params":{}}}]}),
    (427,{"input":"new request"}),(428,{"minimum_terms":0}),(429,{"fields":["Color","color"]}),
    (430,{"required_ids":["missing"]}),(431,{"test_ids":["s1","s1"]}),
    (432,{"holdout":[{"x":[1,0],"y":[2,1]},{"x":[9,1],"y":[18,10]}]}),
    (433,{"holdout":[{"id":"0","predicted":1,"actual":2}]}),(434,{"recipe":{"id":"test","params":{"shell":"never"}}}),
    (435,{"claims":[{"id":"bad","source":"missing","quote":"x","supported":True}]}),
    (437,{"transfer":[sample_cases()[0]]}),(439,{"input":""}),
    (441,{"coefficients":[True]}),(442,{"low":2,"high":3}),(443,{"count":1}),(444,{"rate":5,"duration":10,"steps":4}),
    (445,{"steps":10}),(446,{"elements":100}),(447,{"gap_m":0}),(448,{"volts":30}),
    (449,{"edge_clearance_mm":6}),(450,{"declared_bandwidth_hz":128}),(451,{"angle_degrees":721}),
    (453,{"inventory":[{"bin":1,"records":1,"length_sum":100,"complete":2}]}),
    (454,{"coefficient":.26}),(455,{"background_level":254}),(456,{"measurements":[{"id":"s","unit":"s","value":1}]}),
    (457,{"requirements":[{"id":"x","low":2,"high":1,"delta":.1,"unit":"ms","risk":"low"}]}),
    (458,{"designs":[{"id":"a","metrics":{}}]}),(459,{"plan":{"file":"analytic-plan.json","sha256":"0"*64}}),
    (460,{"seconds":60,"cooling_w_k":1,"steps":10}),
    (561,{"reference":"Wrong answer"}),(562,{"modifiers":["unapproved@example.test"]}),(563,{"cases":[]}),
    (564,{"floor":.9,"ceiling":.1}),(566,{"candidate":"reviewer"}),(570,{"factor":"procedure"}),
    (571,{"retry_calls":1}),(572,{"max_bytes":20}),(573,{"limit":0}),(574,{"windows":[]}),
    (575,{"candidate":{"id":"x","params":{}}}),(576,{"draft_approved":False}),(577,{"risk_ceiling":-1}),
    (580,{"rank":50}),(581,{"scope":"another"}),(582,{"rate_id":"other"}),(583,{"owner":"other"}),
    (584,{"decision_id":"another"}),(586,{"field":"medical_history"}),(587,{"scope":"other"}),
    (588,{"action":"remove_live"}),(590,{"transcript":"do something else"}),(592,{"permissions":["external"]}),
    (594,{"license_notice":"other"}),(596,{"as_of":"2025-04-01T09:00:00Z"}),
])
def test_rejects_invalid_scope_or_dimensions(n,patch,tmp_path):
    tool = ITEMS[n]
    body = tool.example(tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError):
        tool.run({**body,**patch},tmp_path)
    assert before == _snapshot(tmp_path)


@pytest.mark.parametrize(("n","changes"),[
    (432,{"base":"unadmitted"}),(432,{"weights":"unadmitted"}),(438,{"promote":True}),
    (440,{"allowed":["spaces"]}),(440,{"background":True}),(449,{"fabricate":True}),
    (451,{"lesson":"unsupported"}),(452,{"molecule":"unsupported"}),(452,{"docking":True}),
    (453,{"raw":True}),(561,{"approved_nonprivate":False}),(573,{"approved_nonprivate":False}),
    (576,{"scope":"live"}),(580,{"scope":"train"}),(580,{"weights":True}),(583,{"scope":"live"}),
    (589,{"approved":False}),(590,{"consent":False}),(594,{"redistribution_authorized":False}),
    (594,{"publish":True}),(597,{"award":True}),(598,{"require_verified":True}),(599,{"pay":True}),
    (600,{"approved_draft":False}),(600,{"install":True}),
])
def test_gates_no_unsupported_effects(n,changes,tmp_path):
    tool = ITEMS[n]
    body = tool.example(tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(Blocked):
        tool.run({**body,**changes},tmp_path)
    assert before == _snapshot(tmp_path)


def test_index_rebuild_scope_and_stale_exclusion(tmp_path):
    body = ITEMS[421].example(tmp_path)
    exact = _run(421,tmp_path,body)
    assert exact["hits"] == [{"id":"a","spans":[{"start":4,"end":8,"quote":"rose"}]}]
    vectors = _run(422,tmp_path,body,query="rose",limit=2)
    assert vectors["ranked"][0]["id"] == "a"
    later = tmp_path/"later"
    later.mkdir()
    updated = ITEMS[422].example(later)
    previous = write(later,"prior.json",(tmp_path/"vectors.json").read_bytes())
    (later/"a.txt").write_text("A different rose.",encoding="utf-8")
    refreshed = _run(422,later,updated,selected_ids=["a"],previous={"file":previous,"sha256":digest(later/previous)})
    assert refreshed["removed"] == ["b"] and refreshed["changed"] == ["a"]
    lookup = _run(423,tmp_path)
    assert lookup["ranked"][0]["id"] == "current" and lookup["excluded"] == ["old"]
    assert _run(428,tmp_path,body,question="Unrelated subject",minimum_terms=1)["abstained"]
    assert _run(429,tmp_path,body,fields=["Color","Absent"])["documents"][0]["facts"]["Absent"] is None


def test_trace_replay_checkpoint_recovery_and_authority(tmp_path):
    data = ITEMS[440].example(tmp_path)
    first = _run(440,tmp_path,data)
    assert first["state"] == "paused" and not first["background"]
    path = "checkpoint-1.json"
    ref = {"file":path,"sha256":digest(tmp_path/path)}
    second = _run(427,tmp_path,{"plan":data["plan"],"input":data["input"],"previous":ref,"step_budget":1})
    assert second["state"] == "done" and second["result"] == "RED ROSE"
    prior = load(tmp_path,path)
    prior["events"][0]["output"] = "0"*64
    forged = fixture(tmp_path,"forged",prior)
    with pytest.raises(ValueError):
        ITEMS[440].run({**data,"previous":forged},tmp_path)


def test_prompt_revision_round_trip(tmp_path):
    initial = _run(425,tmp_path)
    next_root = tmp_path/"next"
    next_root.mkdir()
    plan = ITEMS[425].example(next_root)
    next_value = _run(425,next_root,plan,text="Summarize the page.",previous=fixture(next_root,"before",initial))
    assert next_value["versions"][1]["previous"] == initial["versions"][0]["sha256"]
    initial["versions"][0]["text"] = "altered"
    with pytest.raises(ValueError):
        ITEMS[425].run({**plan,"previous":fixture(tmp_path,"tampered",initial)},tmp_path)


def test_learning_gates_and_metrics(tmp_path):
    assert _run(431,tmp_path)["accuracy"] == 1
    fit = _run(432,tmp_path)
    assert fit["candidate_mse"] < 1e-14 < fit["base_mse"] and fit["adapter_bytes"] == 32 and not fit["activated"]
    assert not _run(433,tmp_path)["regressions"]
    synthetic = _run(434,tmp_path)
    assert synthetic["removed"] == {"duplicates":1,"excluded":1} and not synthetic["promotion_eligible"]
    assert _run(435,tmp_path)["error_recall"] == 1
    result = _run(436,tmp_path)
    assert result["decisions"][-1]["choice"] == "zero_model"
    assert _run(437,tmp_path)["transfer"] == [{"id":"food","passed":True}]
    assert _run(438,tmp_path)["restored"]
    assert _run(439,tmp_path)["selected"] == "RED ROSE"


def test_numeric_reference_answers(tmp_path):
    assert _run(441,tmp_path)["coefficients"] == ["0","2","3/2","5/3"]
    assert _run(442,tmp_path)["x"] == pytest.approx(math.sqrt(2))
    monte = _run(443,tmp_path)
    assert abs(monte["estimate"] - 1/3) < 3*monte["standard_error"]
    trajectory = _run(444,tmp_path)
    assert trajectory["half_step_error"] < trajectory["absolute_error"]/10
    assert _run(445,tmp_path)["max_energy_error"] < .0001
    assert _run(446,tmp_path)["predicted_tip_m"] == pytest.approx(.0001)
    flow = _run(447,tmp_path)
    assert flow["refined_flux"] == pytest.approx(flow["analytic_flux"],rel=.001)
    assert _run(448,tmp_path)["tau_s"] == pytest.approx(.02)
    assert _run(450,tmp_path)["dominant_hz"] == 16
    assert _run(451,tmp_path)["probabilities"] == pytest.approx({"0":.5,"1":.5})
    assert _run(455,tmp_path)["centroid_px"] == [12,8]
    assert _run(456,tmp_path)["review"] == ["s"]
    assert _run(458,tmp_path)["ranked"][0]["id"] == "a"
    assert _run(459,tmp_path)["within_tolerance"]
    assert _run(460,tmp_path)["coupling_effect_k"] < 0


@pytest.mark.parametrize("n",[565,567,568,569,570,578,579])
def test_compare_arm_equal_budget_enforcement(n,tmp_path):
    data = ITEMS[n].example(tmp_path)
    data["arms"][1]["runs"][0]["calls"] += 1
    with pytest.raises(ValueError):
        ITEMS[n].run(data,tmp_path)
    data["arms"][1]["runs"][0]["calls"] -= 1
    result = _run(n,tmp_path,data)
    assert result["observations"][0]["gain"] == pytest.approx(1/3)
    assert not result["activated"]


def test_prompt_only_rejects_changed_model(tmp_path):
    data = ITEMS[567].example(tmp_path)
    data["arms"][1]["model"] = "other"
    with pytest.raises(ValueError):
        ITEMS[567].run(data,tmp_path)


def test_split_leakage_is_rejected(tmp_path):
    data = ITEMS[563].example(tmp_path)
    data["cases"][-1]["input"] = "  PHRASE   0  "
    with pytest.raises(ValueError):
        ITEMS[563].run(data,tmp_path)


def test_zero_risk_and_unknown_scores(tmp_path):
    assert _run(566,tmp_path)["overall"] is None
    assert _run(577,tmp_path)["selective_risk"] == 0
    assert _run(580,tmp_path)["adapter_storage_bytes"] == 1664
    signal = _run(576,tmp_path)
    assert signal["chain"][0] == signal["chain"][-1] != signal["chain"][1]
    assert load(tmp_path,"draft.json") == load(tmp_path,"undo.json")


def test_catalog_checks_real_registry_without_overclaiming_health(tmp_path):
    result = _run(585,tmp_path)
    assert result["count"] == 1 and result["results"][0]["id"] == "HIVE-001"
    assert result["results"][0]["verification"] == "binding_only" and not result["runtime_tested"]


def test_event_scope_and_terminal_control(tmp_path):
    receipt = _run(596,tmp_path)
    assert [r["event"] for r in receipt["events"]] == ["e2"]
    run = ITEMS[583].example(tmp_path)
    cancelled = _run(583,tmp_path,run,transition="cancel")
    assert cancelled["after"] == "cancelled"
    next_run = fixture(tmp_path,"terminal",load(tmp_path,"control-2.json"))
    with pytest.raises(ValueError):
        ITEMS[583].run({**run,"run":next_run,"transition":"resume"},tmp_path)


def test_personalization_revocation_scope_and_inert_markup(tmp_path):
    event = _run(586,tmp_path)
    assert event["current"] == {"brevity":"short"}
    second = tmp_path/"second"
    second.mkdir()
    old = fixture(second,"history",event)
    assert _run(586,second,preferences=old,action="revoke")["current"] == {}
    result = _run(587,tmp_path,lines=["<article> & asterisk *"])
    assert result["formatting"] == "markdown" and "<article>" not in read(tmp_path,"formatted.md")
    settings = _run(588,second)
    assert not settings["changed_live_profile"] and not load(second,"preferences.json")["history"]


def test_project_is_encrypted_and_recoverable(tmp_path):
    body = ITEMS[589].example(tmp_path)
    result = _run(589,tmp_path,body)
    ciphertext = (tmp_path/"project.enc").read_bytes()
    assert b"A red rose." not in ciphertext and (tmp_path/"project.key").read_bytes() not in ciphertext
    request = {**body,"mode":"restore","archive":"project.enc","sha256":result["sha256"]["project.enc"]}
    write(tmp_path,"wrong.key",secrets.token_bytes(32))
    with pytest.raises(ValueError):
        ITEMS[589].run({**request,"key_file":"wrong.key"},tmp_path)
    with pytest.raises(ValueError):
        ITEMS[589].run({**request,"project":"wrong"},tmp_path)
    assert _run(589,tmp_path,request)["files"] == ["restored/notes.md"]
    assert read(tmp_path,"restored/notes.md") == read(tmp_path,"notes.md")


def test_theme_cannot_change_permissions(tmp_path):
    data = ITEMS[591].example(tmp_path)
    cover = load(tmp_path,data["cover"]["file"])
    cover["permissions"] = ["camera"]
    with pytest.raises(ValueError):
        ITEMS[591].run({"cover":fixture(tmp_path,"altered",cover)},tmp_path)


def test_share_archive_to_quarantine_to_revoke_and_tamper(tmp_path):
    body = ITEMS[594].example(tmp_path)
    built = _run(594,tmp_path,body)
    assert not built["published"] and not built["signed"]
    file = "skill-review.zip"
    package = {"file":file,"sha256":digest(tmp_path/file)}
    inspected = _run(593,tmp_path,{"pack":package})
    assert inspected["status"] == "quarantined" and not inspected["author_trusted"]
    staged = _run(600,tmp_path,{"pack":package,"tests":body["tests"],"previous":{},"approved_draft":True})
    assert staged["after_revoke"] == staged["before"] and not staged["activated"]
    with ZipFile(tmp_path/file) as z:
        members = {k:z.read(k) for k in z.namelist()}
    members["skill.json"] = members["skill.json"].replace(b"sample-author",b"other-author")
    with ZipFile(tmp_path/"forged.zip","w") as z:
        for k,value in members.items():
            z.writestr(k,value)
    with pytest.raises(ValueError):
        ITEMS[593].run({"pack":{"file":"forged.zip","sha256":digest(tmp_path/"forged.zip")}},tmp_path)


def test_community_claims_never_override_trust(tmp_path):
    data = ITEMS[598].example(tmp_path)
    claim = _run(598,tmp_path,data,verified=True,signature="caller-supplied")
    assert not claim["verified_author"] and not claim["credit"]
    proof = ITEMS[597].example(tmp_path)
    rows = load(tmp_path,proof["receipts"]["file"])["runs"]
    original = {**rows[0],"origin":"user"}
    supplied = [rows[0],original,original,{**original,"task":"t2"},{**original,"verifier":original["actor"]}]
    scan = _run(597,tmp_path,proof,receipts=fixture(tmp_path,"submissions",{"runs":supplied}))
    assert [row["reason"] for row in scan["checks"]] == [
        "practice_or_synthetic","requires_authenticated_completion","duplicate","duplicate","self_review"]
    assert scan["total_awarded"] == 0


def test_pack_value_math_and_no_tools_in_random_drops(tmp_path):
    scenario = ITEMS[599].example(tmp_path)
    value = _run(599,tmp_path,scenario)
    assert value["net_cents"] == 900 and value["compute_microcents"] == 36000 and not value["charged"]
    scenario["scenario"].update(bundle_type="rng_pack",awarded=["s1"],roll_count=1)
    with pytest.raises(ValueError):
        ITEMS[599].run(scenario,tmp_path)
