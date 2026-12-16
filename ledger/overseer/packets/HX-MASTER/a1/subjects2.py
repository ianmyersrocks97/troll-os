"""Verify W20 historical bindings independently of archived W14 staging inputs. Do not extract or run payloads."""
import pathlib,tarfile,hashlib,json,subprocess,datetime,os,sys
from pathlib import Path
P=Path(__file__).resolve().parent
L=P.parents[2]; R=P.parents[4]; C=L/'packets/W14-DUAL/a1/contexts2'
def guard():
    assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in [P,L,R])
def git(*args):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*args])
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
rev=git('rev-parse','HEAD').decode().strip()
assert rev=='36eb1d9b34e229736972b3d5a0a1ad9fb33aead4' and git('branch','--show-current').strip()==b'hx/next03-20261213'
pins=read(L/'packets/W28/a1/wheel.json')[0]
assert sha(Path(pins['base_python']).read_bytes())==pins['base_sha256']
cmd=[pins['base_python'],'-IB','os-image/scripts/check_source_identity.py']
guard()
raw=subprocess.check_output(cmd)
assert raw==(P/'source-identity.json').read_bytes()
hist=json.loads(raw)
assert hist['decision']['status']=='BLOCKED' and not hist['historical_only']['verified_source_link']
sources=hist['historical_only']['subjects']
report=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),revision=rev,run=cmd,exit=0,sha256=sha(raw),source=hist['named_source']['canonical_sha256'],source_files=hist['named_source']['files'],contexts={},subjects={},scope='No build, extraction, image promotion, licence approval or deployment. A digest reference alone does not link a source inventory to a booted product.')
ctx=read(C/'inputs.json')
for flavor,root in [('fedora','overlay/usr/lib/hexgenie/'),('debian','config/includes.chroot/usr/lib/hexgenie/')]:
    pair=ctx[flavor]['inputs']
    assert len(pair)==2 and pair[0]['sha256']==pair[1]['sha256']
    for r in pair:
        guard()
        f=C/r['path']; assert f.resolve().parent==C and f.stat().st_size==r['size'] and sha(f.read_bytes())==r['sha256']
    with tarfile.open(f,'r:') as archive:
        members=archive.getnames()
        assert len(set(members))==len(members)
        def data(name):
            entry=archive.getmember(name)
            assert entry.isfile() and 0<=entry.size<8*1024*1024
            return archive.extractfile(entry).read()
        payload=data(root+'os-image/hive/payload.json')
        manifest=json.loads(payload)
        records={}
        for kind in ('cmp','project'):
            for path,digest in manifest[kind].items():
                where={'os-image/hive/hexgenie-hive.service':'lib/systemd/user/hexgenie-hive.service','os-image/hive/hexgenie-pantheon.desktop':'share/applications/hexgenie-pantheon.desktop'}.get(path)
                raw=data(root.split('lib/hexgenie/')[0]+where if where else root+path)
                assert sha(raw)==digest,path
                rec=dict(sha256=digest,bytes=len(raw),source=kind)
                if kind=='project':
                    blob=git('show',rev+':'+path)
                    rec.update(blob_sha256=sha(blob),matched=sha(blob)==digest)
                records[path]=rec
        assert len(records)+1==ctx[flavor]['application_files']==88
        report['contexts'][flavor]=dict(sha256=pair[0]['sha256'],bytes=pair[0]['size'],count=2,files=records,payload=sha(payload),project_mismatches=[k for k,v in records.items() if v.get('matched') is False],status='BLOCKED',reason='Historical input fragment only. No bootable artifact.')
        if flavor=='fedora':
            ext=data('pins/os-pins.yaml')
            assert sha(ext)==read(next((P/'images').glob('inputs-*.json')))['fedora']['pins_sha256']
            fp=json.loads(ext)
            gateway=fp['gateway_quadlet_images']
            candidates=dict(litellm=gateway['litellm']['image'].split('@')[-1],llama_swap=gateway['llama_swap_cpu']['amd64_manifest'],os=fp['base']['digest'])
        else:
            assert all(s['binding']['source_id'].encode() not in data(f) for f in members if archive.getmember(f).isfile() for s in sources.values())
for k,item in sources.items():
    b=item['binding']
    digest=b['source_metadata']['manifestDigest']
    assert digest=='sha256:'+b['source_id']
    report['subjects'][k]=dict(historical=digest,inventory=b['file'],artifacts=b['artifact_count'],fedora_reference=candidates[k],literal_equal=digest==candidates[k],debian_reference=None,identity='Unproven. Different digest levels can refer to the same content. Resolve multi-architecture indexes and bind final image subjects.',status='BLOCKED')
guard()
with (P/'subjects.json').open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
print([(n,v['project_mismatches']) for n,v in report['contexts'].items()],[(n,v['literal_equal']) for n,v in report['subjects'].items()])
