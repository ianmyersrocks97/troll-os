"""Independent observable checks for simulation and consented snapshots."""
from __future__ import annotations

from copy import deepcopy
import json

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.devices import TOOLS, _barcode_example
from scaffold.capabilities.office_tools_utilities import image, save_image
from scaffold.capabilities.productivity_base import digest, load, report, write

ITEMS = {tool.number:tool for tool in TOOLS}


def _job(n,root,body=None,**patch):
    tool = ITEMS[n]
    request = {**(tool.example(root) if body is None else body),**patch}
    result = tool.run(request,root)
    assert tool.verify(request,result,root)
    return load(root,result["files"][0])


def test_inventory():
    assert len(TOOLS)==20 and set(ITEMS)==set(range(461,481))
    assert all(t.scope=="bounded" and t.limits and t.aliases for t in TOOLS)


@pytest.mark.parametrize("tool",TOOLS,ids=lambda item:item.id)
def test_all_jobs_are_reproducible_and_offline(tool,tmp_path):
    request = tool.example(tmp_path)
    original = deepcopy(request)
    existing = {p.name:digest(p) for p in tmp_path.iterdir()}
    for settings in ({"live":True},{"network":True},{"approved":False},{"port":3},{"credentials":"none"},
                     {"environment":"hardware"},{"actuate":True}):
        with pytest.raises(Blocked):
            tool.run({**request,**settings},tmp_path)
    assert existing == {p.name:digest(p) for p in tmp_path.iterdir()}
    result = tool.run(request,tmp_path)
    assert request==original and json.dumps(result,allow_nan=False)
    assert result["files"][0] == f"device-{tool.number}.json"
    assert tool.verify(request,result,tmp_path)
    assert all(digest(tmp_path/k)==v for k,v in existing.items())
    target = result["files"][0]
    (tmp_path/target).write_text('{"fake":true}',encoding="utf-8")
    result["sha256"][target] = digest(tmp_path/target)
    assert not tool.verify(request,result,tmp_path)


@pytest.mark.parametrize(("n","patch"),[
    (461,{"as_of":"2026-04-01T09:00:00Z"}),(461,{"selected":["s1","s1"]}),
    (462,{"brightness":101}),(462,{"targets":["a","a"]}),
    (463,{"declared_limit":False}),(464,{"calibration":0}),(465,{"field":"state"}),
    (467,{"masks":[[100,12,9999,20]]}),(468,{"classes":["people"]}),(469,{"minimum_fraction":0}),
    (472,{"declared_bytes":2}),(472,{"sha256":"0"*64}),
    (473,{"step_budget":1}),(473,{"goal":[2,1]}),(474,{"steps":[{"delta":[2,2],"occupied":[]}]}),
    (475,{"poses":[{"a":0,"b":270,"stopped":False}]}),
    (476,{"request":"Set the reading lamp to 102 percent."}),(477,{"interval_s":0}),
    (478,{"unit":"other"}),(479,{"stop_after":100}),(480,{"targets":["a"]}),
])
def test_rejects_invalid_measurements_and_configuration(n,patch,tmp_path):
    request = ITEMS[n].example(tmp_path)
    with pytest.raises(ValueError):
        ITEMS[n].run({**request,**patch},tmp_path)
    assert not (tmp_path/f"device-{n}.json").exists()


@pytest.mark.parametrize(("n","patch"),[
    (462,{"allowed":["b"]}),(463,{"allowed":["other"]}),
    (466,{"test_events":[{"id":"one","type":"smoke_test","test":False,"at":"2026-05-05T09:00:00Z"}]}),
    (467,{"capture_consent":False}),(468,{"non_sensitive":False}),(469,{"identify":True}),
    (470,{"non_sensitive":False}),(471,{"requests":[{"op":"write"}]}),(471,{"device":"unapproved"}),
    (472,{"flash":True}),(472,{"compile":True}),(475,{"interlock":False}),
    (476,{"request":"Turn on the desk lamp and open another program."}),(477,{"camera_url":"ignored","live":True}),
    (480,{"override":True}),
])
def test_denies_real_controls_or_unapproved_scope(n,patch,tmp_path):
    request = ITEMS[n].example(tmp_path)
    with pytest.raises(Blocked):
        ITEMS[n].run({**request,**patch},tmp_path)


def test_readings_fresh_stale_and_unknown(tmp_path):
    data = _job(461,tmp_path,selected=["s1","s2","s3"])
    assert [r["stale"] for r in data["sensors"]] == [False,True,True]
    assert data["sensors"][0]["age_seconds"]==60 and data["sensors"][2]["last"] is None
    assert data["history"]["s3"] == [] and not data["polled"]


def test_energy_gaps_counter_resets_and_calibration(tmp_path):
    meter = _job(464,tmp_path)
    assert meter["known_delta_wh"] == pytest.approx(120) and len(meter["gaps"]) == 1 and not meter["complete"]
    second = tmp_path/"second"
    second.mkdir()
    body = ITEMS[464].example(second)
    rows = load(second,body["observations"])
    rows[2]["reading"] = 100
    source = report(second,"reset",rows)
    reset = _job(464,second,body,observations=source,calibration=1.1)
    assert reset["known_delta_wh"] == pytest.approx(55) and len(reset["counter_decreases"])==1


def test_alert_once_and_no_alarm_delivery(tmp_path):
    first = _job(465,tmp_path)
    assert len(first["threshold_events"])==1 and not first["delivered"]
    second = tmp_path/"second"
    second.mkdir()
    assert not _job(465,second,seen=first["seen"])["threshold_events"]
    alarm = _job(466,tmp_path)
    assert not alarm["live_relay"] and not alarm["safety_monitoring"] and len(alarm["test_log"])==2


def test_simulated_lamps_confirm_and_preserve_manual_state(tmp_path):
    request = ITEMS[480].example(tmp_path)
    request["lamps"][1]["override"] = True
    receipts = _job(480,tmp_path,request)["receipts"]
    assert receipts[0]["confirmed"] and receipts[0]["after"]==40
    assert not receipts[1]["confirmed"] and receipts[1]["status"]=="manual_override" and receipts[1]["after"]==80
    single = ITEMS[462].example(tmp_path)
    single["lamps"][0]["online"] = False
    assert _job(462,tmp_path,single)["receipts"][0]["status"]=="offline"
    assert _job(463,tmp_path)["exceeds_declared_limit"]


@pytest.mark.parametrize(("phrase","value"),[
    ("Turn the desk lamp on",100),("Turn off the desk lamp.",0),("Set desk lamp to 28 percent",28)
])
def test_virtual_natural_language_allowlist(phrase,value,tmp_path):
    response = _job(476,tmp_path,request=phrase)
    assert response["receipts"][0]["after"]==value and not response["hardware_changed"]


def test_ambiguous_lamp_is_rejected(tmp_path):
    request = ITEMS[476].example(tmp_path)
    request["lamps"][1]["label"]="desk lamp"
    with pytest.raises(ValueError):
        ITEMS[476].run(request,tmp_path)


def test_consent_masks_cannot_leak_into_detection(tmp_path):
    request = ITEMS[468].example(tmp_path)
    results = _job(468,tmp_path,request)
    assert results["metrics"] == {"hits":3,"precision":1,"recall":1}
    assert {r["class"] for r in results["detections"]}=={"red_marker"}
    sheet_request = {k:v for k,v in request.items() if k not in ("labels","classes","minimum_pixels")}
    _job(467,tmp_path,sheet_request)
    sheet = image(tmp_path,"masked-review.png")
    assert sheet.getpixel((201,116)) == (0,0,0)
    assert image(tmp_path,"frame-0.png").getpixel((140,82)) == (21,67,222)
    motion = _job(469,tmp_path,sheet_request,channel_threshold=60,minimum_fraction=.02)
    assert [r["changed"] for r in motion["comparisons"]]==[False,True]
    assert motion["comparisons"][1]["fraction"] == pytest.approx(.05)


def test_barcode_checksum_and_ambiguity(tmp_path):
    valid = _job(470,tmp_path)
    assert valid["digits"]=="1234567890128" and valid["confirmed_lines"]==9
    with pytest.raises(ValueError):
        _barcode_example("1234567890120")
    from PIL import Image
    first,second = _barcode_example("1234567890128"),_barcode_example("4006381333931")
    joined = Image.new("L",(first.width,first.height*2),255)
    joined.paste(first,(0,0))
    joined.paste(second,(0,first.height))
    path = save_image(tmp_path,"ambiguous.png",joined)
    request = {"environment":"snapshot","approved":True,"capture_consent":True,"non_sensitive":True,"source":path}
    with pytest.raises(ValueError,match="single EAN"):
        ITEMS[470].run(request,tmp_path)


def test_serial_only_receives_virtual_echo(tmp_path):
    data = _job(471,tmp_path)
    assert data["replies"][1]["payload"]=={"value":27} and not data["hardware_connected"]


@pytest.mark.parametrize("hex_data",[
    ":040000000102030400\n:00000001FF\n",
    ":0400000001020304F2\n",
    ":0400000001020304F2\n:0400000001020304F2\n:00000001FF\n",
    ":00000001FF\n:0400000001020304F2\n",
])
def test_firmware_checked_without_board(hex_data,tmp_path):
    data = ITEMS[472].example(tmp_path)
    name = write(tmp_path,"bad.hex",hex_data)
    with pytest.raises(ValueError):
        ITEMS[472].run({**data,"image":name,"sha256":digest(tmp_path/name)},tmp_path)


def test_grid_and_arm_termination(tmp_path):
    navigation = _job(473,tmp_path)
    assert navigation["steps"]==9
    assert _job(474,tmp_path)["mean_pre_correction_error_cells"]==1
    stopped = _job(475,tmp_path)
    assert len(stopped["poses"])==1 and stopped["status"]=="stopped"
    second = tmp_path/"second"
    second.mkdir()
    checked = _job(479,second)
    assert checked["stop_trace"]==checked["path"][:4] and not checked["deployment_allowed"]
    assert checked["blocked_cell"] not in checked["reroute"]


def test_sensor_fusion_and_missing_observations(tmp_path):
    result = _job(478,tmp_path)
    assert result["rmse"]==pytest.approx(0)
    assert result["estimates"][0]["estimate"] == pytest.approx(10.)
    assert result["estimates"][1]["missing"]==["b"]
    assert result["estimates"][2]["estimate"] is None
