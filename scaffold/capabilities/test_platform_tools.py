"""Fixture-only verification for local system, permission, observation and device operations."""
from copy import deepcopy
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import zipfile

import pytest

from .core import Blocked, confined
from .media_base import digest
from .platform_base import read, tag
from .platform_tools import TOOLS

BY_ID={t.number:t for t in TOOLS}
UNAVAILABLE={612:"Android client",613:"Android device"}
BAD={
    221:{"samples":7},222:{"pins":[["numpy","notaversion"]]},223:{"desired":["calendar"]},
    224:{"after":"2026-01-03T10:00:15Z"},225:{"as_of":"2026-01-02T08:00:00"},226:{"requests":[["guest"]]},
    227:{"allow":[["outside","editor"]]},228:{"observations":[{"link":0}]},229:{"stage_only":False},
    230:{"authorized":False},231:{"check":"other"},232:{"user":"root"},233:{"denied_digests":["truncated"]},
    234:{"fixture":False},235:{"declared":["not-a-fixture"]},236:{"events":"../events.json"},
    237:{"baseline":{"offline":"yes"}},238:{"gap_seconds":0},239:{"files":["notes.txt","notes.txt"]},
    240:{"authorized":False},501:{"runtime":"host"},502:{"request":"Open an external account"},
    503:{"id":"HIVE-999"},504:{"tool":"unapproved"},505:{"range":">4"},506:{"table":"../data.csv"},
    507:{"owner":"someone-else"},508:{"capacity":16},509:{"artifacts":{"read":"design.json"}},
    510:{"stages":["unknown"]},511:{"submissions":1},512:{"cancel":False},513:{"contract":["png","wav","test"]},
    514:{"body":{"text":"Wrong value"}},515:{"label":"Other"},516:{"origin":"https://outside.invalid"},
    517:{"mapping":[["title","notes"],["title","title"]]},518:{"end":0},519:{"authorized":False},
    520:{"files":["notes.txt","../other.txt"]},521:{"samples":"../telemetry.json"},522:{"jobs":[]},
    523:{"observations":[{"state":"warm","ms":20}]},524:{"max_decoded_bytes":64},525:{"roles":[]},526:{"campaign":0},
    527:{"accelerator_s":400},528:{"gpu_limit":105},529:{"authorized":False},530:{"threshold":0},
    531:{"checkpoint":0},532:{"authorized":False},533:{"unavailable":"unknown"},534:{"files":["../notes.txt"]},
    535:{"events":[{"operation":"raw body"}]},536:{"generation":0},537:{"fault":"shutdown"},538:{"temperature_c":-300},
    539:{"samples":"C:/telemetry.json"},540:{"iterations":10000},541:{"file":"design.json"},
    542:{"chain":["https://catalog.invalid","https://unknown.invalid"]},543:{"mode":"execute"},
    544:{"fixture":False},545:{"ttl":0},546:{"events":[{"at":0,"action":"check","scope":"preview"}]},
    547:{"records":[0]},548:{"inventory":"inventory.json:stream"},549:{"trusted_key_sha256":"0"*64},
    550:{"authorized":False},551:{"events":[]},552:{"synthetic":False},553:{"days":0},
    554:{"fields":[{"field":"other","class":"P4"}]},555:{"proposed":[""]},556:{"authorized":False},
    557:{"partitions":["owner"]},558:{"records":[1]},559:{"events":["start"]},560:{"events":[{}]},
    601:{"buttons":["press"]},602:{"save_audio":False},603:{"consent":False},604:{"save_transcript":False},
    605:{"capacity":0},606:{"pairs":[[1,1],[2,2],[2,3]]},607:{"masks":[[92,1,12,4]]},
    608:{"objects_only":False},609:{"query":["blue OR red"]},610:{"speed":0},611:{"scope":"network"},
    614:{"classification":"P3"},615:{"devices":["desk"]},616:{"consent":False},617:{"max_moves":2},
    618:{"device":"real"},619:{"observations":[{"state":"fresh","light":.1,"override":1}]},620:{"stop":True},
}


def inventory(root):
    return {p.name:digest(p) if p.is_file() else "directory" for p in root.iterdir()}


@pytest.mark.parametrize("number",[221,538])
def test_system_metrics_do_not_claim_live_gpu_or_temperature_access(tmp_path,number):
    task=BY_ID[number]
    data=task.example(tmp_path)
    if number==221:
        capture=tmp_path/"metrics.json"
        capture.write_bytes(b'[{"time":"2026-01-01T00:00:00Z","percent":35}]')
        data["gpu_capture"]=capture.name
    result=task.run(data,tmp_path)
    assert task.verify(data,result,tmp_path)
    body=read(tmp_path,"result.json")
    if number==221:
        assert body["gpu_capture"][0]["percent"]==35
        body["gpu_polled"]=True
    else:
        body["temperature_source"]="sensor"
    report=tmp_path/"result.json"
    report.write_text(json.dumps(body),encoding="utf-8")
    result["sha256"][report.name]=digest(report)
    assert not task.verify(data,result,tmp_path)


@pytest.mark.parametrize("number",[221,538])
def test_system_metrics_need_the_approved_package_even_when_psutil_is_installed(tmp_path,monkeypatch,number):
    from . import system_psutil
    def unavailable():
        raise ImportError("The signed system package was not admitted.")
    monkeypatch.setattr(system_psutil,"admitted_psutil",unavailable)
    task=BY_ID[number]
    data=task.example(tmp_path)
    before=inventory(tmp_path)
    with pytest.raises(Blocked,match="verified local psutil"):
        task.run(data,tmp_path)
    assert inventory(tmp_path)==before


@pytest.mark.parametrize("number",[231,501])
@pytest.mark.parametrize("stop",[False,True])
def test_python_health_probe_has_a_bounded_lease_and_scoped_environment(tmp_path,monkeypatch,number,stop):
    from . import process_lease
    from .execution import execute
    monkeypatch.setenv("HIVE_TEST_PRIVATE","must-not-propagate")
    launch=process_lease.launch
    active=[]
    @contextmanager
    def observed(command,directory,env,**kwargs):
        work=Path(directory)
        assert work.parent==tmp_path and not list(work.iterdir())
        assert Path(command[0]).resolve()==Path(sys.executable).resolve()
        assert command[1:4]==["-I","-S","-B"] and command[4]==("--version" if number==501 else "-c")
        assert "HIVE_TEST_PRIVATE" not in env and "PYTHONPATH" not in env
        for name in ("TEMP","TMP","TMPDIR","HOME","USERPROFILE"):
            assert Path(env[name])==work
        assert kwargs["max_processes"]==4 and kwargs["max_mib"]==256
        with launch(command,directory,env,**kwargs) as proc:
            active.append(proc)
            yield proc
    monkeypatch.setattr(process_lease,"launch",observed)
    t=BY_ID[number]
    data=t.example(tmp_path)
    if stop:
        with pytest.raises(InterruptedError):
            execute(t,data,tmp_path,check=lambda:bool(active))
        assert not inventory(tmp_path)
    else:
        result=execute(t,data,tmp_path)
        assert set(inventory(tmp_path))==set(result["files"])=={"result.json"}
    assert len(active)==1 and active[0].poll() is not None


@pytest.mark.parametrize("number",[510,511])
def test_receipts_bind_the_same_canonical_text_when_written_and_checked(tmp_path,number):
    from scaffold.durable.receipt_effect import validate_file
    t=BY_ID[number]
    data={**t.example(tmp_path),"input":" \u2003  Three green paths   "}
    result=t.run(data,tmp_path)
    valid,_,receipt=validate_file(tmp_path/"checkpoint.json",data["job"])
    assert valid and receipt["input_digest"]==tag("Three green paths")
    assert receipt["usage"]=={"characters":17} and receipt["verdict"]["words"]==3
    assert t.verify(data,result,tmp_path)
    assert t.verify({**data,"input":"Three green paths"},result,tmp_path)
    assert not t.verify({**data,"input":"Three other paths"},result,tmp_path)


@pytest.mark.parametrize("number",[601,604])
def test_nonzero_word_error_is_reported_for_review_and_cannot_be_edited_away(tmp_path,number):
    t=BY_ID[number]
    try:
        data=t.example(tmp_path)
        # The known reference deliberately differs from a real synthesized and
        # transcribed clip. Changing the reference must not change the audio.
        reference="neverexpectedword"
        if number==601:
            data["reference"]=reference
        else:
            for row in data["sources"]:
                row["reference"]=reference
        result=t.run(data,tmp_path)
    except Blocked as exc:
        pytest.skip(str(exc))
    assert t.verify(data,result,tmp_path)
    path=tmp_path/"result.json"
    evidence=read(tmp_path,path.name)
    if number==601:
        assert not evidence["dispatched"] and evidence["draft"]["requires_review"]
        records=[(evidence,evidence["draft"]["request"])]
    else:
        assert evidence["requires_review"] and len(evidence["clips"])==2
        records=[(row,row["text"]) for row in evidence["clips"]]
    for row,heard in records:
        tokens=re.findall(r"\w+",heard.casefold())
        assert tokens and reference not in tokens
        assert row["word_error_rate"]==len(tokens)>0
    records[0][0]["word_error_rate"]=0.0
    path.write_text(json.dumps(evidence),"utf-8")
    result["sha256"][path.name]=digest(path)
    assert not t.verify(data,result,tmp_path)


def test_package_quarantine_preflights_metadata_without_opening_members(tmp_path,monkeypatch):
    bundle=tmp_path/"review.zip"
    with zipfile.ZipFile(bundle,"w") as archive:
        archive.writestr("clean.txt","ordinary")
        archive.writestr("CLEAN.txt","duplicate")
        linked=zipfile.ZipInfo("link.txt")
        linked.create_system=3
        linked.external_attr=0o120777<<16
        archive.writestr(linked,"not followed")
        archive.writestr("bad/name.png","not read")
        archive.writestr("NUL.txt","reserved")
    def forbidden(*args,**kwargs):
        pytest.fail("Quarantine cannot read or extract a member.")
    monkeypatch.setattr(zipfile.ZipFile,"open",forbidden)
    request={"bundle":bundle.name,"authorized":True}
    job=BY_ID[550]
    result=job.run(request,tmp_path)
    assert job.verify(request,result,tmp_path)
    evidence=read(tmp_path,"result.json")
    assert {row["index"] for row in evidence["findings"]}=={1,2,3,4}
    assert evidence["state"]=="quarantined" and not evidence["extracted"]
    assert "link.txt" not in json.dumps(evidence) and set(inventory(tmp_path))=={"review.zip","result.json"}


def test_package_quarantine_rejects_unbounded_or_ambiguous_directory_before_parser(tmp_path,monkeypatch):
    bundle=tmp_path/"review.zip"
    with zipfile.ZipFile(bundle,"w") as archive:
        archive.writestr("clean.txt","ordinary")
        archive.comment=b"unsupported"
    before=inventory(tmp_path)
    def forbidden(*args,**kwargs):
        pytest.fail("Unapproved directory metadata reached the ZIP parser.")
    monkeypatch.setattr(zipfile,"ZipFile",forbidden)
    with pytest.raises(ValueError):
        BY_ID[550].run({"bundle":bundle.name,"authorized":True},tmp_path)
    assert inventory(tmp_path)==before


def test_chunked_speech_requires_the_actual_engine_for_each_audible_sentence(tmp_path):
    from .media_audio import RATE, sound, stock_engine
    tool=BY_ID[602]
    data={**tool.example(tmp_path),"stop_after":2}
    try:
        result=tool.run(data,tmp_path)
    except Blocked as exc:
        pytest.skip(str(exc))
    assert tool.verify(data,result,tmp_path)
    profile=read(tmp_path,"result.json")
    assert profile["cancelled"] and profile["sentences_remaining"]==1
    assert profile["engine"]==stock_engine()
    assert [row["engine"] for row in profile["chunks"]]==[stock_engine()]*2
    for row in profile["chunks"]:
        samples,sr=sound(tmp_path,row["file"])
        assert sr==RATE and samples.shape==(row["frames"],1)
    path=tmp_path/"result.json"
    for changed in ("summary","sentence","both"):
        edited=deepcopy(profile)
        false_engine="espeak-ng" if profile["engine"]=="sapi5" else "sapi5"
        if changed in ("summary","both"):
            edited["engine"]=false_engine
        if changed in ("sentence","both"):
            for row in edited["chunks"]:
                row["engine"]=false_engine
        path.write_text(json.dumps(edited),"utf-8")
        result["sha256"][path.name]=digest(path)
        assert not tool.verify(data,result,tmp_path)


def test_tone_fallback_never_counts_as_a_stream_or_recognition_fixture(tmp_path,monkeypatch):
    from scaffold.voice import tts
    def tone(self,phrase,**kwargs):
        self.last_engine="tone-fallback"
        return tts.tone_fallback_pcm(phrase)
    monkeypatch.setattr(tts.LocalOfflineTTS,"synthesize_pcm",tone)
    with pytest.raises(Blocked,match="Fallback"):
        BY_ID[602].run(BY_ID[602].example(tmp_path),tmp_path)
    with pytest.raises(Blocked,match="Fallback"):
        BY_ID[601].example(tmp_path)
    assert not inventory(tmp_path)


def test_streaming_propagates_cancellation_into_the_stock_voice(tmp_path,monkeypatch):
    from scaffold.voice import local_speech,tts
    from .execution import execute
    started=[]
    def interrupt(self,phrase,*,cancelled):
        assert not cancelled()
        started.append(phrase)
        assert cancelled()
        raise local_speech.SpeechUnavailable("Interrupted.")
    monkeypatch.setattr(tts.LocalOfflineTTS,"synthesize_pcm",interrupt)
    with pytest.raises(InterruptedError,match="Stopped"):
        execute(BY_ID[602],BY_ID[602].example(tmp_path),tmp_path,check=lambda:bool(started))
    assert len(started)==1 and not inventory(tmp_path)


def test_streaming_stop_between_chunks_discards_the_complete_staged_result(tmp_path,monkeypatch):
    from . import platform_edge_voice
    from .execution import execute
    original=platform_edge_voice.stock_pcm
    seen=[]
    def observe(voice,phrase):
        seen.append(phrase)
        return original(voice,phrase)
    monkeypatch.setattr(platform_edge_voice,"stock_pcm",observe)
    data={**BY_ID[602].example(tmp_path),"stop_after":2}
    try:
        with pytest.raises(InterruptedError):
            execute(BY_ID[602],data,tmp_path,check=lambda:len(seen)>1)
    except Blocked as exc:
        pytest.skip(str(exc))
    assert len(seen)==2 and not inventory(tmp_path)


def test_platform_registration():
    assert len(TOOLS)==len(BY_ID)==100
    assert set(BY_ID)==set(range(221,241))|set(range(501,561))|set(range(601,621))==set(BAD)|set(UNAVAILABLE)
    assert all(t.scope=="bounded" and t.limits and t.aliases for t in TOOLS)


@pytest.mark.parametrize("tool",TOOLS,ids=lambda t:t.id)
def test_platform_workflow(tool,tmp_path):
    try:
        data=tool.example(tmp_path)
    except (Blocked,ImportError) as exc:
        pytest.skip(f"Local proof fixture is unavailable: {exc}")
    initial=deepcopy(data)
    before=inventory(tmp_path)
    with pytest.raises(ValueError):
        tool.run({},tmp_path)
    for field in ("publish","network","install","actuate","credentials"):
        with pytest.raises(Blocked):
            tool.run({**data,field:True},tmp_path)
    if tool.number in UNAVAILABLE:
        with pytest.raises(Blocked,match=UNAVAILABLE[tool.number]):
            tool.run(data,tmp_path)
        assert inventory(tmp_path)==before
        return
    with pytest.raises((ValueError,Blocked,FileNotFoundError)):
        tool.run({**data,**BAD[tool.number]},tmp_path)
    assert inventory(tmp_path)==before
    try:
        result=tool.run(data,tmp_path)
    except Blocked as exc:
        pytest.skip(f"Local dependency unavailable: {exc}")
    assert initial==data and json.dumps(result,allow_nan=False)
    assert not set(before)&set(result["files"])
    assert inventory(tmp_path)=={**before,**result["sha256"]}
    assert tool.verify(data,result,tmp_path)
    report=confined(tmp_path,"result.json")
    report.write_bytes(b"{}")
    assert not tool.verify(data,result,tmp_path)
    result["sha256"]["result.json"]=digest(report)
    assert not tool.verify(data,result,tmp_path)


@pytest.mark.parametrize("n",[229,239,520,532,534,541,556])
def test_linked_input_cannot_enter_job(n,tmp_path):
    tool=BY_ID[n]
    data=tool.example(tmp_path)
    os.link(tmp_path/"notes.txt",tmp_path/"second.txt")
    before=inventory(tmp_path)
    with pytest.raises(ValueError,match="Linked"):
        tool.run(data,tmp_path)
    assert before==inventory(tmp_path)


@pytest.mark.parametrize("n",[239,520,532,534])
def test_archives_are_portable_and_do_not_overwrite(n,tmp_path):
    tool=BY_ID[n]
    data=tool.example(tmp_path)
    result=tool.run(data,tmp_path)
    archive=confined(tmp_path,result["files"][1])
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.namelist()==data["files"]
        assert all(bundle.read(name)==(tmp_path/name).read_bytes() for name in data["files"])
    before=inventory(tmp_path)
    with pytest.raises(ValueError):
        tool.run(data,tmp_path)
    assert inventory(tmp_path)==before


def test_proposal_reaches_an_executable_operation(tmp_path):
    from .operations import get_tool
    from .media_images import load
    job=BY_ID[502]
    data={"request":"Draw a blue rose with 21 petals"}
    result=job.run(data,tmp_path)
    assert job.verify(data,result,tmp_path)
    body=read(tmp_path,"result.json")["proposal"]["payload"]
    assert body["capability"]=="HIVE-253" and "21 petals" in body["args"]["prompt"]
    render=get_tool(body["capability"])
    child=tmp_path/"render"
    child.mkdir()
    image=render.run(body["args"],child)
    assert render.verify(body["args"],image,child)
    assert load(child,image["files"][0]).getbbox()


@pytest.mark.parametrize("origin",["https:","https://","https://@catalog.invalid","https://bad-.invalid",
                                      "http://catalog.invalid","https://catalog.invalid:81","https://catalog.invalid?"])
def test_bad_origin_never_opens_an_endpoint(origin,tmp_path):
    for n in (516,542):
        row={"origin":origin,"approved_origin":origin,"authorized":True,"origins":[origin],"chain":[origin]}
        with pytest.raises((Blocked,ValueError)):
            BY_ID[n].run(row,tmp_path)
    assert not inventory(tmp_path)


def test_edited_artifact_is_refused_even_after_new_checksum(tmp_path):
    tool=BY_ID[549]
    data=tool.example(tmp_path)
    artifact=confined(tmp_path,data["artifact"])
    artifact.write_bytes(b"Changed synthetic release")
    data["sha256"]=digest(artifact)
    with pytest.raises(ValueError,match="signature"):
        tool.run(data,tmp_path)
    assert not (tmp_path/"result.json").exists()


def test_unknown_archive_content_never_extracted(tmp_path):
    tool=BY_ID[550]
    with zipfile.ZipFile(tmp_path/"review.zip","x") as archive:
        archive.writestr("../ignored.txt","harmless label")
        archive.writestr("opaque.dat","harmless label")
    result=tool.run({"authorized":True,"bundle":"review.zip"},tmp_path)
    assert result["files"]==["result.json"]
    assert read(tmp_path,"result.json")["state"]=="quarantined"
    assert set(inventory(tmp_path))=={"review.zip","result.json"}


@pytest.mark.parametrize("n",[535,547,551,558,560])
def test_sensitive_fields_are_not_serialized(n,tmp_path):
    tool=BY_ID[n]
    data=tool.example(tmp_path)
    entries=data.get("records",data.get("events"))
    entries[0]["extra"]="SYNTHETIC-PRIVATE-MARKER"
    result=tool.run(data,tmp_path)
    assert tool.verify(data,result,tmp_path)
    assert b"SYNTHETIC-PRIVATE-MARKER" not in (tmp_path/"result.json").read_bytes()


def test_tamper_source_breaks_lineage(tmp_path):
    tool=BY_ID[556]
    data=tool.example(tmp_path)
    result=tool.run(data,tmp_path)
    assert tool.verify(data,result,tmp_path)
    (tmp_path/"notes.txt").write_bytes(b"Changed version")
    assert not tool.verify(data,result,tmp_path)


def test_chain_reordering_breaks_evidence_even_with_updated_outer_digest(tmp_path):
    tool=BY_ID[560]
    data=tool.example(tmp_path)
    result=tool.run(data,tmp_path)
    doc=read(tmp_path,"result.json")
    doc["events"].reverse()
    out=tmp_path/"result.json"
    out.write_text(json.dumps(doc),encoding="utf-8")
    result["sha256"]["result.json"]=digest(out)
    assert not tool.verify(data,result,tmp_path)


def test_observation_replay_is_deterministic(tmp_path):
    job=BY_ID[610]
    data=job.example(tmp_path)
    def run_once(i):
        folder=tmp_path/str(i)
        folder.mkdir()
        job.run(data,folder)
        return read(folder,"result.json")
    baseline=run_once(1)
    data["events"].reverse()
    assert baseline==run_once(2)
    assert baseline["actuations"]==0 and baseline["digest"]==tag(baseline["events"])


@pytest.mark.parametrize("event",["fault","stop","stale"])
def test_rehearsal_cannot_resume_after_a_fault(event,tmp_path):
    job=BY_ID[619]
    data=job.example(tmp_path)
    data["observations"][3]["state"]=event
    job.run(data,tmp_path)
    body=read(tmp_path,"result.json")
    assert body["levels"][3:]==[0.,0.] and body["actuations"]==0 and body["latched"]


def test_approved_status_filters_private_and_disconnected_devices(tmp_path):
    tool=BY_ID[620]
    data=tool.example(tmp_path)
    data["devices"][2]["latency_ms"]=15
    tool.run(data,tmp_path)
    b=read(tmp_path,"result.json")
    assert b["mode"]=="local summary" and b["excluded"]==1 and b["unavailable"]==["hall"]
    assert b["summary"]==[{"device":"tablet","status":"idle"}]
    assert b["actuations"]==b["external_calls"]==0


def test_native_linux_probe_is_explicit_and_bound_to_its_observations(tmp_path, monkeypatch):
    from . import platform_system, platform_wsl
    monkeypatch.setattr(platform_wsl, "captured", lambda *args: pytest.fail("Must not start WSL"))
    tool = BY_ID[231]
    data = {"check": "linux-isolation"}
    if sys.platform != "linux":
        with pytest.raises(Blocked, match="Linux"):
            tool.run(data, tmp_path)
    original = {"root_mount_read_only": True, "job_mount_read_only": False, "coordinator_confined": True}
    monkeypatch.setattr(platform_system, "_linux_boundary", lambda root: original)
    with pytest.raises(Blocked):
        tool.run(dict(data, command="uname"), tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    assert read(tmp_path, "result.json")["linux"] == original
    assert not tool.verify({"check": "isolated-python"}, result, tmp_path)
    original["coordinator_confined"] = False
    with pytest.raises(Blocked, match="not confined"):
        tool.run(data, tmp_path)
    assert not tool.verify(data, result, tmp_path)
