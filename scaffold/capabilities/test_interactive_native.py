"""Only HIVE's fixed offline Go game is compiled. Imported files are untrusted board data."""
from __future__ import annotations

import base64
import contextlib
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import time
import zipfile

import pytest

from scaffold.capabilities import interactive_native as native
from scaffold.capabilities import process_lease
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.interactive import TOOLS
from scaffold.capabilities.interactive_games import project, validated
from scaffold.capabilities.media_base import digest
from scaffold.capabilities.media_language import ActionError, parse
from scaffold.coordinator import operation_intent

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
GAME=next(t for t in TOOLS if t.number==395)
BRIEF={"title":"Winter Walk","theme":"ice","levels":3,"side":9,"seed":18}
PROJECT={"project":"mine.json","rights":"owned"}


def inventory(root):
    return {p.name:digest(p) if p.is_file() else "directory" for p in root.iterdir()}


def compiler():
    try:
        return native._compiler(native._platform({}))
    except Blocked as missing:
        pytest.skip(str(missing))


def test_native_id_and_spoken_request_keep_gallery_recipes_distinct():
    text="TEE, build a native terminal ice maze game with three levels on a nine by nine grid using seed eighteen called Winter Walk"
    number,settings=parse(text,[])
    assert number==395 and settings=={**BRIEF,"genre":"puzzle","target":"host"}
    assert operation_intent.prepare(text,{})["params"]["arguments"]==settings
    assert operation_intent.prepare("HIVE-395",{"arguments":BRIEF})["params"]["arguments"]==BRIEF
    assert operation_intent.prepare("HIVE-395: "+json.dumps(BRIEF),{})["params"]["arguments"]==BRIEF
    for question in ("Build a native game binary","Compile a native game","Make a terminal maze game"):
        assert parse(question,[])[0]==395
    for question,row in [("Build a browser game",381),("Create an ice puzzle game",382),
                         ("Make a 3D maze level",383),("Build a standalone maze game",400)]:
        assert parse(question,[])[0]==row
    assert parse("Make a Windows maze game executable",[])[1]["target"]=="windows"
    assert parse("Create a console game for Linux",[])[1]["target"]=="linux"
    assert parse("I own this game, compile my game as a native executable",["mine.json"])==(395,{**PROJECT,"target":"host"})
    assert parse("I own this project, compile mine.json for Windows",["mine.json"])==(395,{**PROJECT,"target":"windows"})
    for query,names in [("Compile my game as a native executable",["mine.json"]),
                        ("Make a native game with seven levels",[]),("Build a Linux game exe",[]),
                        ("Build a native game on a 23x23 grid",[]),("Make a native game called <script>",[])]:
        with pytest.raises(ActionError):
            parse(query,names)


def test_native_rejects_arbitrary_build_parameters_before_sdk(tmp_path,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("Invalid data must be refused before any SDK or native process is opened.")
    monkeypatch.setattr(native,"_compiler",forbidden)
    monkeypatch.setattr(native,"isolated",forbidden)
    for extra in ({"source":"main.go"},{"go":"some-go"},{"compiler":"compiler"},{"env":{}},{"args":["-n"]},
                  {"flags":"-x"},{"output":"game.exe"},{"cwd":".."},{"command":"test"},{"shell":True},
                  {"network":True},{"download":True},{"publish":True},{"project":"game.json"},{"levels":0},
                  {"levels":True},{"side":8},{"side":23},{"seed":-1},{"target":"remote"},{"theme":"custom"},
                  {"title":"Bad\nTitle"},{"title":"<tag>"},{"title":"Bad\u202eTitle"},{"title":"..\\bad"}):
        with pytest.raises((Blocked,ValueError,FileNotFoundError)):
            GAME.run({**BRIEF,**extra},tmp_path)
        assert not inventory(tmp_path)
    foreign="linux" if os.name=="nt" else "windows"
    with pytest.raises(Blocked):
        GAME.run({**BRIEF,"target":foreign},tmp_path)
    assert not inventory(tmp_path)


def test_native_rejects_malformed_unauthorized_or_unreachable_projects(tmp_path,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("An invalid Game Forge project reached the compiler.")
    monkeypatch.setattr(native,"_compiler",forbidden)
    board=project(BRIEF)
    path=tmp_path/"mine.json"
    path.write_text(json.dumps(board),"utf-8")
    for options in ({"project":"mine.json"},{**PROJECT,"rights":"unspecified"},{**PROJECT,"project":"../mine.json"},
                    {**PROJECT,"project":"mine.json:stream"},{**PROJECT,"project":"main.go"},{**PROJECT,"seed":47}):
        with pytest.raises((Blocked,ValueError,FileNotFoundError)):
            GAME.run(options,tmp_path)
    extra=deepcopy(board)
    extra["levels"][0]["hook"]="external"
    unreachable=deepcopy(board)
    unreachable["levels"][0].update(walls=[[1,0],[2,1],[1,2],[0,1]],collectibles=[],hazards=[])
    overlap=deepcopy(board)
    overlap["levels"][0]["collectibles"]=[overlap["levels"][0]["goal"]]
    control=deepcopy(board)
    control["levels"][0]["name"]="invalid\x1b[32m"
    for value in [b"{",b"null",b"[]",b'{"title":"A","title":"B"}',b"x"*(256*1024+1),
                  *(json.dumps(item).encode() for item in ({**board,"script":"code"},extra,unreachable,overlap,control))]:
        path.write_bytes(value)
        before=inventory(tmp_path)
        with pytest.raises(ValueError):
            GAME.run(PROJECT,tmp_path)
        assert inventory(tmp_path)==before


def test_native_one_fixed_source_and_independent_winning_path(tmp_path):
    for side in (7,9,21):
        board=native._board({**BRIEF,"side":side},tmp_path)
        script,expected=native._winning_route(board)
        assert expected["status"]=="won" and expected["score"]==9 and expected["blocked"]==1
        assert expected["level"]==3 and expected["position"]==[side-2,side-2]
        assert script.count("n")==2 and script.count("r")==1 and len(script)<=4096
        assert board["title"].encode() not in native.PLAYER
    assert b"//go:embed game.json" in native.PLAYER
    assert b'"os/exec"' not in native.PLAYER and b'"net' not in native.PLAYER


def test_stop_reaps_actual_game_compiler_and_removes_scratch(tmp_path,monkeypatch):
    go=compiler()
    running=[]
    launch=process_lease.launch
    @contextlib.contextmanager
    def observed(command,directory,env,**kwargs):
        assert Path(command[0])==go and Path(directory).is_relative_to(tmp_path)
        with launch(command,directory,env,**kwargs) as child:
            running.append((child,time.monotonic()))
            yield child
    monkeypatch.setattr(process_lease,"launch",observed)
    with pytest.raises(InterruptedError,match="Stopped"):
        execute(GAME,BRIEF,tmp_path,check=lambda:bool(running and time.monotonic()-running[0][1]>.2))
    assert len(running)==1 and running[0][0].poll() is not None
    assert time.monotonic()-running[0][1]<12 and not inventory(tmp_path)


def test_selected_game_build_wins_and_verifier_never_runs_archive_bytes(tmp_path,monkeypatch):
    go=compiler()
    host=native._platform({})
    filename="lantern.exe" if host=="windows" else "lantern"
    board=project(BRIEF)
    board["notes"]="Only the supplied layout belongs in this build."
    payload=json.dumps(board).encode("utf-8")
    (tmp_path/"mine.json").write_bytes(payload)
    # Sibling files and ambient toolchain configuration cannot affect the build.
    (tmp_path/"main.go").write_bytes(b"not a Go program")
    (tmp_path/"go.mod").write_bytes(b"not a module")
    (tmp_path/filename).write_bytes(b"not executable")
    monkeypatch.setenv("GOFLAGS","-intentionally-invalid-test-flag")
    monkeypatch.setenv("GOWORK",str(tmp_path/"untrusted.work"))
    monkeypatch.setenv("HIVE_NATIVE_TEST_SECRET","must-not-leave-parent")
    initial=inventory(tmp_path)
    selected={"input_files":[{"name":"mine.json","b64":base64.b64encode(payload).decode()}]}
    plan=operation_intent.prepare("I own this game, compile my game as a native executable",selected)
    settings=plan["params"]["arguments"]
    assert plan["params"]["key"]=="HIVE-395" and settings=={**PROJECT,"target":"host"}
    calls=[]
    isolated=native.isolated
    def observed(command,directory,env,timeout):
        work=Path(directory)
        assert tmp_path.resolve() in work.parents and work.name.startswith(".game-sdk-")
        assert env["GOWORK"]==env["GOPROXY"]==env["GOSUMDB"]==env["GOENV"]=="off"
        assert env["GOTOOLCHAIN"]=="local" and env["CGO_ENABLED"]=="0" and env["GOTELEMETRY"]=="off"
        assert "HIVE_NATIVE_TEST_SECRET" not in env and "GOFLAGS" not in env
        for key in ("HOME","GOCACHE","TMPDIR","GOPATH"):
            assert Path(env[key]).is_relative_to(work)
        if not calls:
            assert Path(command[0])==go and command[-1]=="main.go" and command[1]=="build"
            assert set(inventory(work))=={"main.go","game.json"} and (work/"main.go").read_bytes()==native.PLAYER
        else:
            assert Path(command[0])==work/filename
        value=isolated(command,directory,env,timeout)
        calls.append((command,value))
        return value
    monkeypatch.setattr(native,"isolated",observed)
    result=GAME.run(settings,tmp_path)
    assert len(calls)==4 and [row.returncode for _,row in calls]==[0,0,0,2]
    assert b"WASD" in calls[1][1].stdout and b"Winter Walk" in calls[1][1].stdout
    assert inventory(tmp_path)=={**initial,**result["sha256"]} and GAME.verify(settings,result,tmp_path)
    path=tmp_path/"native-game.zip"
    with zipfile.ZipFile(path) as archive:
        files={name:archive.read(name) for name in archive.namelist()}
    assert set(files)=={"game.json","replay.json","README.txt","main.go",filename}
    assert b"Only the supplied layout" not in files["game.json"]
    assert files["main.go"]==native.PLAYER and files[filename].startswith(b"MZ" if host=="windows" else b"\x7fELF")
    imported=validated(json.loads(files["game.json"]))
    assert imported["levels"]==board["levels"] and imported["title"]==board["title"]
    recorded=json.loads(files["replay.json"])
    assert recorded["result"]==json.loads(calls[2][1].stdout)
    assert recorded["result"]["status"]=="won" and recorded["result"]["score"]==9
    assert recorded["moves"]==calls[2][0][-1] and recorded["result"]["level"]==3
    assert recorded["binary_sha256"]==hashlib.sha256(files[filename]).hexdigest()
    def forbidden(*args,**kwargs):
        pytest.fail("Verification must never run code from an archive.")
    monkeypatch.setattr(native,"isolated",forbidden)
    for member in ("main.go",filename,"game.json","replay.json"):
        with zipfile.ZipFile(path,"w") as archive:
            for name,content in files.items():
                info=zipfile.ZipInfo(name)
                info.external_attr=(0o100755 if name==filename else 0o100644)<<16
                archive.writestr(info,content+b"x" if name==member else content)
        result["sha256"][path.name]=digest(path)
        assert not GAME.verify(settings,result,tmp_path)
    assert len(calls)==4
