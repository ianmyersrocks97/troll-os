"""Geometric correctness and real decode checks with neutral synthetic fixtures."""
import copy
import json

import pytest

from scaffold.capabilities.core import Blocked, confined
from scaffold.capabilities.geometry import TOOLS
from scaffold.capabilities.media_base import digest


JOBS = {t.number:t for t in TOOLS}
REFUSED = {
    261:{"format":"dll"},262:{"budget":10},263:{"subject":"unknown"},264:{"hole":90},
    265:{"parts":[]},266:{"resolution":32},267:{"color":"invalid"},268:{"roughness":1.2},
    269:{"spheres":[]},270:{"room":[1,1,1]},271:{"mesh":"../external.obj"},272:{"bed":[2,2,2]},
    273:{"approved":True},274:{"depth":0},275:{"baseline":0},276:{"holdout":"left.png"},
    277:{"brief":"Plate dimensions unspecified"},278:{"budgets":[60,80]},279:{"tolerance":.6},280:{"rights":False},
    281:{"keys":[[0,5],[0,8]]},282:{"angle":200},283:{"motion":[]},284:{"angles":[-110,60]},
    285:{"poses":[{},{"jaw":2}]},286:{"consent":False},287:{"consent":False},288:{"consent":False},
    289:{"grid":80},290:{"layers":[{"image":"../../outside.png"}]},291:{"markers":{}},
    292:{"background":"not-there.png"},293:{"title":""},294:{"charset":"#"},295:{"mode":"other"},
    296:{"focal_px":0},297:{"cues":[]},298:{"cues":[{"start":0,"end":1,"expression":"inferred"}]},
    299:{"rights":False},300:{"consent":False},
}


def test_inventory():
    assert len(TOOLS)==40 and set(JOBS)==set(REFUSED)==set(range(261,301))
    assert all(t.scope=="bounded" and t.limits and t.aliases for t in TOOLS)


@pytest.mark.parametrize("number",[262,268,280,383])
def test_glb_scene_proof_without_new_trimesh_convenience_alias(tmp_path,monkeypatch,number):
    import struct
    import trimesh
    from scaffold.capabilities.interactive import TOOLS as interactive_tools
    job=JOBS[number] if number in JOBS else next(t for t in interactive_tools if t.number==number)
    data=job.example(tmp_path)
    result=job.run(data,tmp_path)
    monkeypatch.delattr(trimesh,"load_scene",raising=False)
    assert job.verify(data,result,tmp_path)
    name=result["files"][0]
    path=tmp_path/name
    raw=path.read_bytes()
    length=struct.unpack_from("<I",raw,12)[0]
    document=json.loads(raw[20:20+length])
    document["buffers"][0]["uri"]="other.bin"
    content=json.dumps(document).encode("utf-8")
    content+=b" "*(-len(content)%4)
    binary=raw[20+length:]
    path.write_bytes(struct.pack("<4sIII4s",b"glTF",2,20+len(content)+len(binary),len(content),b"JSON")+content+binary)
    result["sha256"][name]=digest(path)
    def forbidden(*args,**kwargs):
        pytest.fail("External references must be refused before the mesh loader.")
    monkeypatch.setattr(trimesh,"load",forbidden)
    assert not job.verify(data,result,tmp_path)


def files(root):
    return {p.name:digest(p) if p.is_file() else "unexpected directory" for p in root.iterdir()}


@pytest.mark.parametrize("tool",TOOLS,ids=lambda t:t.id)
def test_render_and_check_each_row(tool,tmp_path):
    try:
        data = tool.example(tmp_path)
    except Blocked as missing:
        pytest.skip(f"Missing fixture runtime: {missing}")
    original = copy.deepcopy(data)
    before = files(tmp_path)
    with pytest.raises(ValueError):
        tool.run({},tmp_path)
    with pytest.raises(Blocked):
        tool.run({**data,"upload":True},tmp_path)
    with pytest.raises((ValueError,FileNotFoundError,Blocked)):
        tool.run({**data,**REFUSED[tool.number]},tmp_path)
    assert files(tmp_path)==before
    if tool.number==273:
        with pytest.raises(Blocked,match="printer connector"):
            tool.run(data,tmp_path)
        assert files(tmp_path)==before
        return
    try:
        result = tool.run(data,tmp_path)
    except Blocked as missing:
        pytest.skip(f"Missing local runtime: {missing}")
    assert original==data and json.dumps(result,allow_nan=False)
    assert files(tmp_path)=={**before,**result["sha256"]}
    assert set(before).isdisjoint(result["files"])
    assert tool.verify(data,result,tmp_path)
    with confined(tmp_path,result["files"][0]).open("ab") as stream:
        stream.write(b"altered")
    assert not tool.verify(data,result,tmp_path)


@pytest.mark.parametrize("bad",[
    "mtllib ../foreign.mtl\nv 1 2 3\n",
    "v 0 0 0\nv 0 1 0\nv 0 0 1\nf 1 2 999\n",
    "v 0 0 0\nv 0 1 0\nv nan 0 1\nf 1 2 3\n",
    "v 0 0 0\nv 0 1 0\nv 0 0 1\nf 1 2 2\n",
])
def test_no_external_mesh_dependencies_or_invalid_geometry(tmp_path,bad):
    (tmp_path/"mesh.obj").write_text(bad,encoding="ascii")
    with pytest.raises(ValueError):
        JOBS[261].run({"mesh":"mesh.obj","format":"stl"},tmp_path)
    assert list(files(tmp_path))==["mesh.obj"]


def test_different_dimensions_fail_despite_valid_hash(tmp_path):
    job=JOBS[264]
    request=job.example(tmp_path)
    receipt=job.run(request,tmp_path)
    assert not job.verify({**request,"hole":13},receipt,tmp_path)


def test_marker_disagreement_fails_proof(tmp_path):
    job=JOBS[291]
    request=job.example(tmp_path)
    receipt=job.run(request,tmp_path)
    assert receipt["lost"]==1
    request["reference"][0]["target"]=[1,1]
    assert not job.verify(request,receipt,tmp_path)


def test_reusable_rig_never_grants_future_consent(tmp_path):
    job=JOBS[300]
    request=job.example(tmp_path)
    receipt=job.run(request,tmp_path)
    manifest=json.loads(confined(tmp_path,receipt["files"][1]).read_text(encoding="utf-8"))
    fresh=tmp_path/"replay"
    fresh.mkdir()
    for name in ["speech.wav","plate-0.png","plate-1.png"]:
        (fresh/name).write_bytes((tmp_path/name).read_bytes())
    with pytest.raises(Blocked):
        job.run({**manifest["recipe"],"rights":"owned"},fresh)
    rendered=job.run({**manifest["recipe"],"rights":"owned","consent":True},fresh)
    again=json.loads(confined(fresh,rendered["files"][1]).read_text(encoding="utf-8"))
    assert again==manifest
