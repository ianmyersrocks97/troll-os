"""Local-only production and game proofs. These tests never touch live devices or accounts."""
from __future__ import annotations

from copy import deepcopy
import json
import shutil

import pytest

from scaffold.capabilities.core import Blocked, confined
from scaffold.capabilities.interactive import TOOLS
from scaffold.capabilities.interactive_games import fingerprint, read_settings
from scaffold.capabilities.media_base import digest


BY_ID={t.number:t for t in TOOLS}
BLOCKED={341:"conference",345:"broadcast",364:"headset",366:"account"}
BAD={
    342:{"preview":False},343:{"consent":False},344:{"sources":["view.mp4","view.mp4"]},
    346:{"uplink_mbps":0},347:{"stop_frame":1000},348:{"routes":[{"source":"master","bus":"master"}]},
    349:{"consent":False},350:{"events":[{"frame":0,"action":"manual","camera":3}]},
    351:{"alerts":[{"frame":3,"until":4,"text":"Too short"}]},352:{"draft_only":False},
    353:{"rules":[]},354:{"consent":False},355:{"translations":[["one","a"],["ONE","b"]]},
    356:{"question":"Unrelated topic"},357:{"rights":False},358:{"stop":True},359:{"consent":False},
    360:{"rights":False},361:{"actions":["left"]},362:{"target_hz":-1},363:{"recording":"../timings.json"},
    365:{"inputs":["z"]},367:{"rom":"other.ch8"},368:{"players":["A","A"]},369:{"rights":"not granted"},370:{"recording":"C:/report.json"},
    371:{"target_hz":700},372:{"consent":False},373:{"replay":"events.json:alternate"},374:{"map":{}},
    375:{"wheelbase":0},376:{"replay":"../outside.json"},377:{"permitted":False},
    378:{"read_only":False},379:{"mods":[{"name":"one","version":1,"file":"script.js"},{"name":"two","version":1}]},
    380:{"controls":[{"ticks":30,"throttle":2}]},381:{"theme":"unknown"},382:{"levels":1},
    383:{"max_triangles":128},384:{"wall":-1},385:{"theme":"unregistered"},386:{"side":8},
    387:{"goal":[3,2]},388:{"initial":"undefined"},389:{"particles":10000},
    390:{"save":"../progress.json"},391:{"events":[{"player":"Dawn","action":"join"},{"player":"Dusk","action":"close"}]},
    392:{"consent":False},393:{"radius":10},394:{"sprites":-8},395:{"source":"custom.go"},396:{"collectibles":[[0,0]]},
    397:{"variants":12},398:{"seeds":[1,1]},399:{"rights":False},400:{"levels":0},
}


def inventory(root):
    return {p.name:digest(p) if p.is_file() else "unexpected folder" for p in root.iterdir()}


def test_ids_and_limits():
    assert len(BY_ID)==len(TOOLS)==60
    assert set(BAD)|set(BLOCKED)==set(BY_ID)==set(range(341,401))
    assert all(t.aliases and t.scope=="bounded" and t.limits for t in TOOLS)


@pytest.mark.parametrize("tool",TOOLS,ids=lambda t:t.id)
def test_interactive_operation_and_boundary(tool,tmp_path):
    try:
        request=tool.example(tmp_path)
    except Blocked as exc:
        pytest.skip(f"Missing fixture runtime: {exc}")
    original=deepcopy(request)
    before=inventory(tmp_path)
    with pytest.raises(ValueError):
        tool.run({},tmp_path)
    with pytest.raises(Blocked):
        tool.run({**request,"publish":True},tmp_path)
    if tool.number in BLOCKED:
        with pytest.raises(Blocked,match=BLOCKED[tool.number]):
            tool.run(request,tmp_path)
        assert inventory(tmp_path)==before
        return
    with pytest.raises((ValueError,FileNotFoundError,Blocked)):
        tool.run({**request,**BAD[tool.number]},tmp_path)
    assert inventory(tmp_path)==before
    try:
        result=tool.run(request,tmp_path)
    except Blocked as exc:
        pytest.skip(f"Missing local runtime: {exc}")
    assert request==original and json.dumps(result,allow_nan=False)
    assert set(result["files"]).isdisjoint(before)
    assert inventory(tmp_path)=={**before,**result["sha256"]}
    assert tool.verify(request,result,tmp_path)
    with confined(tmp_path,result["files"][0]).open("ab") as f:
        f.write(b"changed")
    assert not tool.verify(request,result,tmp_path)


@pytest.mark.parametrize("n",[341,342,343,344,345,346,347,348,349,350,351,352,353,354,355,356,357,358,359,360])
def test_credentials_are_never_accepted(n,tmp_path):
    with pytest.raises(Blocked):
        BY_ID[n].run({"stream_key":"invalid-test-placeholder"},tmp_path)
    assert not inventory(tmp_path)


def test_post_plan_is_idempotent_without_publication(tmp_path):
    t=BY_ID[360]
    data=t.example(tmp_path)
    rows=[]
    for i in range(2):
        folder=tmp_path/str(i)
        folder.mkdir()
        rows.append(read_settings(folder,t.run(data,folder)["files"][0]))
    assert rows[0]==rows[1] and rows[0]["duplicates_removed"]==1
    assert all(p["state"]=="draft" for p in rows[0]["posts"])
    assert rows[0]["delivery"]=="disabled"


def test_save_roundtrip_migration_and_mismatch(tmp_path):
    t=BY_ID[390]
    data=t.example(tmp_path)
    t.run(data,tmp_path)
    migrated=read_settings(tmp_path,"progress.json")
    assert migrated["version"]==2
    for i in range(3):
        path=tmp_path/str(i)
        path.mkdir()
        shutil.copyfile(tmp_path/"game.json",path/"game.json")
        restored=deepcopy(migrated)
        if i:
            restored["state"]["position"]["score"]+=1
            if i==2:
                restored["checksum"]=fingerprint(restored["state"])
        (path/"restored.json").write_text(json.dumps(restored),encoding="utf-8")
        request={"project":"game.json","save":"restored.json"}
        if i:
            with pytest.raises(ValueError):
                t.run(request,path)
            assert not (path/"progress.json").exists()
        else:
            t.run(request,path)
            assert read_settings(path,"progress.json")==migrated


def test_mod_cycles_and_conflicting_palette_edits_are_refused(tmp_path):
    t=BY_ID[379]
    request=t.example(tmp_path)
    original=inventory(tmp_path)
    cyclic=deepcopy(request)
    cyclic["mods"][1]["requires"]=["stars"]
    conflict=deepcopy(request)
    conflict["mods"][0]["palette"]={"bg":"gold"}
    for candidate in (cyclic,conflict):
        with pytest.raises(ValueError):
            t.run(candidate,tmp_path)
        assert inventory(tmp_path)==original


def test_game_metadata_never_becomes_executable_markup(tmp_path):
    t=BY_ID[381]
    data={**t.example(tmp_path),"title":"Garden </script><script>invalid()</script>"}
    result=t.run(data,tmp_path)
    page=confined(tmp_path,result["files"][0]).read_text(encoding="utf-8")
    assert "<script>invalid()" not in page and t.verify(data,result,tmp_path)


def test_inactive_party_cannot_move_or_close(tmp_path):
    t=BY_ID[391]
    data=t.example(tmp_path)
    for action in ("right","close"):
        events=data["events"][:4]+[{"player":"Dusk","action":action},data["events"][-1]]
        with pytest.raises(ValueError):
            t.run({**data,"events":events},tmp_path)
    assert not inventory(tmp_path)


@pytest.mark.parametrize("number",[381,382,383,385,386,397,400])
def test_odd_maze_side_21_runs_and_23_is_refused_before_publication(tmp_path,number):
    from scaffold.game_forge import MAX_ENTITIES
    from scaffold.capabilities.interactive_games import generated_map
    tool=BY_ID[number]
    data={**tool.example(tmp_path),"side":21}
    before=inventory(tmp_path)
    with pytest.raises(ValueError,match="21"):
        tool.run({**data,"side":23},tmp_path)
    with pytest.raises(ValueError,match="21"):
        generated_map(23,42)
    assert inventory(tmp_path)==before
    result=tool.run(data,tmp_path)
    assert tool.verify(data,result,tmp_path)
    level=generated_map(21,42)
    assert len(level["walls"])==242
    assert len(level["walls"])+len(level["collectibles"])+len(level["hazards"])<=MAX_ENTITIES


def test_maze_side_limits_apply_to_plain_language():
    from scaffold.capabilities.media_language import ActionError,parse
    from scaffold.coordinator import operation_intent
    accepted="Make a puzzle game on a 21x21 grid called Harvest"
    assert parse(accepted,[])[1]["side"]==21
    assert operation_intent.prepare(accepted,{})["params"]["arguments"]["side"]==21
    for side in (22,23,25,27,29):
        query=f"Make a puzzle game on a {side}x{side} grid called Harvest"
        with pytest.raises(ActionError,match="21"):
            operation_intent.prepare(query,{})


@pytest.mark.parametrize("number",[332,354,358,378])
def test_offline_recognition_stop_callback_propagates_and_discards_outputs(tmp_path,monkeypatch,number):
    import numpy as np
    from scaffold.voice import local_speech
    from scaffold.capabilities.execution import execute
    from scaffold.capabilities.interactive_games import sample
    from scaffold.capabilities.media import TOOLS as MEDIA_TOOLS
    from scaffold.capabilities.media_audio import write_sound
    tool=(next(t for t in MEDIA_TOOLS if t.number==332) if number==332 else BY_ID[number])
    recording=write_sound(tmp_path,"input.wav",np.ones(1600)*.1,16000)
    data={"consent":True}
    if number==332:
        data.update(audio=recording)
    elif number==354:
        data.update(chunks=[recording]*3)
    elif number==358:
        data.update(speech=recording,stop=False,responses=[{"when":"open","say":"The door is open."}])
    elif number==378:
        data.update(speech=recording,project=sample(tmp_path),read_only=True,level=0)
    before=inventory(tmp_path)
    starts=[]
    def interrupt(audio,*,cancelled,desktop_commands):
        assert bool(desktop_commands) is (number==378)  # Only the companion listens for fixed commands.
        assert not cancelled() and audio.startswith(b"RIFF")
        starts.append(True)
        assert cancelled()
        raise local_speech.SpeechUnavailable("Recognition interrupted.")
    monkeypatch.setattr(local_speech,"transcribe_bytes",interrupt)
    with pytest.raises(InterruptedError,match="Stopped"):
        execute(tool,data,tmp_path,check=lambda:bool(starts))
    assert starts==[True] and inventory(tmp_path)==before


def test_live_captions_checkpoint_before_reading_next_chunk(tmp_path,monkeypatch):
    from scaffold.capabilities import interactive_stream
    from scaffold.capabilities.execution import execute
    seen=[]
    def first_chunk(root,name,*,desktop_commands):
        assert not desktop_commands
        seen.append(name)
        return {"text":"Fixture.","duration_s":.5}
    monkeypatch.setattr(interactive_stream,"_local_words",first_chunk)
    with pytest.raises(InterruptedError,match="Stopped"):
        execute(BY_ID[354],{"consent":True,"chunks":["one.wav","two.wav"]},tmp_path,check=lambda:bool(seen))
    assert seen==["one.wav"] and not inventory(tmp_path)
