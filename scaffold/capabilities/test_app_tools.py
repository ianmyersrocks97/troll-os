"""End-to-end local app build and refusal checks. No devices, external signing, or host installs."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest

from .app_base import checksum, config, emit, spec
from .app_release import _files
from .app_tools import TOOLS
from .app_web import utility_page
from .core import Blocked, confined
from .media_base import digest
from .platform_base import read

BY_ID={t.number:t for t in TOOLS}
BAD={
    201:{"multiplier":True},202:{"offset":-200000},203:{"multiplier":"3"},204:{"template":"user"},
    205:{"preset":"other"},206:{"launch":True},207:{"apk":"../input.apk"},208:{"api":33},
    209:{"local_start":"2026-03-08T02:15:00"},210:{"targets":["camera","camera"]},
    211:{"policy":"overwrite"},212:{"version":"1.0.0"},213:{"mockup":"../mockup.json"},
    214:{"desktop":"C:/desktop.json"},215:{"viewports":[[320,640],[320,640]]},216:{"fixture":False},
    217:{"samples":[]},218:{"project":"../game.json"},219:{"template":"custom"},220:{"revision":"invalid"},
}


def inventory(root):
    return {p.name:digest(p) if p.is_file() else "unexpected directory" for p in root.iterdir()}


@pytest.fixture
def confined_workers(tmp_path,monkeypatch):
    """Observe real launches and temporary files without replacing the actual compilers."""
    import tempfile
    from . import app_android,app_web,app_native,app_mobile,app_release,buildkit,process_lease
    home=tmp_path.resolve()
    monkeypatch.setenv("HIVE_APP_TEST_MARKER","never pass ambient fields")
    def temporary(*args,**kwargs):
        assert kwargs.get("dir") and Path(kwargs["dir"]).resolve().is_relative_to(home)
        return tempfile.TemporaryDirectory(*args,**kwargs)
    for module in (app_android,app_web,app_native,app_mobile,app_release,buildkit):
        monkeypatch.setattr(module,"tempfile",SimpleNamespace(TemporaryDirectory=temporary))
    launch=process_lease.launch
    @contextmanager
    def observe(command,directory,env,**kwargs):
        work=Path(directory).resolve()
        assert work.is_relative_to(home)
        assert "HIVE_APP_TEST_MARKER" not in env and "NODE_PATH" not in env and "NODE_OPTIONS" not in env
        for key in ("HOME","USERPROFILE","TEMP","TMP","TMPDIR"):
            assert Path(env[key]).resolve().is_relative_to(work),key
        for key in ("APPDATA","LOCALAPPDATA","GOCACHE","GOPATH"):
            if key in env:
                assert Path(env[key]).resolve().is_relative_to(work),key
        with launch(command,directory,env,**kwargs) as child:
            yield child
    monkeypatch.setattr(process_lease,"launch",observe)


def test_app_registration():
    assert len(TOOLS)==len(BY_ID)==20
    assert set(BY_ID)==set(range(201,221))==set(BAD)
    assert all(t.scope=="bounded" and t.limits and t.aliases for t in TOOLS)


@pytest.mark.parametrize("tool",TOOLS,ids=lambda t:t.id)
def test_app_proof(tool,tmp_path,confined_workers):
    try:
        data=tool.example(tmp_path)
    except Blocked as exc:
        pytest.skip(f"Missing local build fixture: {exc}")
    initial=deepcopy(data)
    before=inventory(tmp_path)
    with pytest.raises(ValueError):
        tool.run({},tmp_path)
    for name in ("launch","install","source_code","credentials","keystore","network","privileged","device_serial","executable"):
        with pytest.raises(Blocked):
            tool.run({**data,name:True},tmp_path)
    if tool.number==206:
        with pytest.raises(Blocked,match="AVD"):
            tool.run(data,tmp_path)
        assert inventory(tmp_path)==before
        return
    with pytest.raises((ValueError,FileNotFoundError,Blocked)):
        tool.run({**data,**BAD[tool.number]},tmp_path)
    assert inventory(tmp_path)==before
    try:
        result=tool.run(data,tmp_path)
    except Blocked as exc:
        pytest.skip(f"Local build dependency unavailable: {exc}")
    assert initial==data and json.dumps(result,allow_nan=False)
    assert set(before).isdisjoint(result["files"])
    assert inventory(tmp_path)=={**before,**result["sha256"]}
    assert tool.verify(data,result,tmp_path)
    body=read(tmp_path,"result.json")
    if tool.number in (205,207,208,218):
        assert not body["permissions"] and not body["installed"] and not body["launched"] and not body["signed"]
        assert body["alignment_checked"] and body["min_api"]==26 and body["target_api"]==35
        if tool.number!=207:
            with zipfile.ZipFile(tmp_path/result["files"][1]) as z:
                assert not any(name.startswith("META-INF/") for name in z.namelist())
                assert z.read("classes.dex").startswith(b"dex\n")
                if tool.number==208:
                    assert z.read("assets/HexGenieOS.html")==confined(tmp_path,data["page"]).read_bytes()
    if tool.number in (213,214,215,217,219):
        assert all(v["requests"]==v["errors"]==0 and not v["layout"]["overflow"] for v in body["views"])
    if tool.number in (212,220):
        assert not body["signed"] and not body["published"]
        assert "manifest.json" in result["files"] and not any(n.endswith(".sig") for n in result["files"])
    if tool.number==209:
        # A 23-hour UTC interval preserves the same local alarm through the spring transition.
        assert body["alarms_utc"][:2]==["2026-03-07T15:50:00Z","2026-03-08T14:50:00Z"]
    if tool.number==210:
        assert [r["allowed"] for r in body["trace"]]==[False,False,True,False,True,False]
        assert not any(r["old_valid"] for r in body["trace"])
    if tool.number==211:
        assert body["trace"]==["applied","duplicate","conflict","stale","applied"]
    primary=tmp_path/"result.json"
    primary.write_bytes(b"{}")
    assert not tool.verify(data,result,tmp_path)
    result["sha256"][primary.name]=digest(primary)
    assert not tool.verify(data,result,tmp_path)


@pytest.mark.parametrize("n",[208,215])
def test_unknown_html_is_never_loaded_or_packaged(n,tmp_path):
    job=BY_ID[n]
    data=job.example(tmp_path)
    page=confined(tmp_path,data["page"])
    page.write_bytes(page.read_bytes()+b"<!-- unapproved revision -->")
    before=inventory(tmp_path)
    with pytest.raises(ValueError,match="matching|unmodified"):
        job.run(data,tmp_path)
    assert inventory(tmp_path)==before


def test_mobile_page_escapes_mockup_text():
    html=utility_page(config(spec()),{"heading":"<b>Spring</b>","accent":"teal","card_width":360})
    assert "<b>Spring</b>" not in html and "&lt;b&gt;Spring&lt;/b&gt;" in html
    assert "default-src 'none'" in html and html.count("<script>")==1


def test_playwright_rejects_linked_ancestors_before_package_reads(tmp_path,monkeypatch):
    from . import app_web
    target=tmp_path/"real"
    (target/"city/node_modules/playwright-core").mkdir(parents=True)
    link=tmp_path/"alias"
    if os.name=="nt":
        import _winapi
        _winapi.CreateJunction(str(target),str(link))
    else:
        link.symlink_to(target,target_is_directory=True)
    try:
        city=link/"city"
        monkeypatch.setenv("CITY_ROOT",str(city))
        for path in (city/"node_modules/playwright-core",Path("relative/city"),target/"city/../city"):
            with pytest.raises(Blocked,match="Playwright"):
                app_web._plain_ancestors(path)
        with pytest.raises(Blocked,match="Playwright"):
            app_web._package_copy(tmp_path)
        assert not (tmp_path/"playwright-core").exists()
    finally:
        if os.name=="nt":
            link.rmdir()
        else:
            link.unlink()
    assert target.is_dir()


@pytest.mark.parametrize("filename",["package.json","lib/utilsBundle.js","README.md"])
def test_playwright_rejects_modified_bytes_before_staging(tmp_path,monkeypatch,filename):
    """Intercept a single read. Never modify the installed dependency."""
    import io
    from . import app_web
    package=Path(os.environ.get("CITY_ROOT","C:/Repos/hexgenie-city"))/"node_modules/playwright-core"
    target=package/filename
    if not target.is_file():
        pytest.skip("The admitted Playwright package is unavailable.")
    attempted=[]
    original=Path.open
    def changed(path,*args,**kwargs):
        if path!=target:
            return original(path,*args,**kwargs)
        assert args==("rb",)
        attempted.append(path)
        with original(path,*args,**kwargs) as stream:
            raw=stream.read()
        return io.BytesIO(bytes([raw[0]^1])+raw[1:])
    monkeypatch.setattr(Path,"open",changed)
    with pytest.raises(Blocked,match="Playwright"):
        app_web._package_copy(tmp_path)
    assert attempted==[target] and not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name!="nt",reason="The offline browser worker requires Windows Node.js.")
def test_module_guard_refuses_ambient_package_and_outside_files(tmp_path,confined_workers):
    from . import app_web
    node=Path("C:/Program Files/nodejs/node.exe")
    if not node.is_file():
        pytest.skip("The approved Node.js runtime is unavailable.")
    scratch=tmp_path/"job"
    core=scratch/"playwright-core"
    ambient=scratch/"node_modules/example-ambient"
    core.mkdir(parents=True)
    ambient.mkdir(parents=True)
    (ambient/"package.json").write_bytes(b'{"main":"./outside.json"}')
    for location in (ambient,tmp_path,scratch):
        (location/"outside.json").write_bytes(b'{"outside":true}')
    (core/"inside.json").write_bytes(b'{"inside":true}')
    probe=scratch/"probe.cjs"
    probe.write_bytes((app_web._MODULE_GUARD+r'''
const assert=require("node:assert/strict"), path=require("node:path");
assert.equal(require("./playwright-core/inside.json").inside,true);
for(const ref of ["example-ambient","../outside.json",path.resolve("outside.json")]){
  assert.throws(()=>require(ref),{code:"MODULE_NOT_FOUND",message:"Outside the approved browser package"});
}
process.stdout.write("isolated");
''').encode())
    outcome=app_web.isolated([node,"--no-global-search-paths","--no-addons",probe,core/"index.js"],
                             scratch,app_web.offline_env(scratch),20)
    assert outcome.returncode==0 and outcome.stdout==b"isolated"


@pytest.mark.parametrize("n",[212,220])
def test_desktop_detached_approval_is_version_bound_and_reproducible(n,tmp_path,confined_workers):
    # Ephemeral synthetic approval for this test only. No signing material is persisted.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    job=BY_ID[n]
    data=job.example(tmp_path)
    manifest=_files(n,data)["manifest.json"]
    signer=Ed25519PrivateKey.generate()
    public=signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    signature=signer.sign(manifest)
    del signer
    data.update(phase="assemble",public_key="test.pub",signature="test.sig",trusted_key_sha256=checksum(public))
    outputs=[]
    for i in range(2):
        root=tmp_path/str(i)
        root.mkdir()
        emit(root,"test.pub",public)
        emit(root,"test.sig",signature)
        before=inventory(root)
        for changes in ({"offset":3},{"version":"2.0.0"},{"trusted_key_sha256":"f"*64}):
            with pytest.raises(ValueError):
                job.run({**data,**changes},root)
            assert inventory(root)==before
        result=job.run(data,root)
        assert job.verify(data,result,root)
        receipt=read(root,"result.json")
        assert receipt["signed"] and receipt["reproduced"] and not receipt["published"] and not receipt["installed"]
        if n==212:
            assert receipt["rollback"]["before"]==receipt["rollback"]["restored"]!=receipt["rollback"]["staged"]
        with zipfile.ZipFile(root/result["files"][1]) as archive:
            assert archive.read("manifest.json")==manifest
            assert set(archive.namelist())-{"scale.py","README.txt","manifest.json","signer.pub","manifest.sig","previous.py"}==set()
        outputs.append(receipt["archive_sha256"])
        (root/"test.sig").write_bytes(bytes(64))
        assert not job.verify(data,result,root)
    assert outputs[0]==outputs[1]


def test_release_rejects_an_unknown_rollback_version(tmp_path):
    job=BY_ID[212]
    data=job.example(tmp_path)
    data["previous"]["sha256"]="0"*64
    with pytest.raises(ValueError,match="rollback"):
        job.run(data,tmp_path)
    assert not inventory(tmp_path)


def test_offline_migration_refuses_duplicate_ids_without_creating_a_database(tmp_path):
    tool=BY_ID[211]
    data=tool.example(tmp_path)
    data["existing"]*=2
    with pytest.raises(ValueError,match="distinct"):
        tool.run(data,tmp_path)
    assert not inventory(tmp_path)


def test_unsigned_release_preparation_cannot_replace_a_file(tmp_path):
    tool=BY_ID[220]
    data=tool.example(tmp_path)
    emit(tmp_path,"README.txt","Keep this")
    existing=inventory(tmp_path)
    with pytest.raises(ValueError,match="already exists"):
        tool.run(data,tmp_path)
    assert existing==inventory(tmp_path)
