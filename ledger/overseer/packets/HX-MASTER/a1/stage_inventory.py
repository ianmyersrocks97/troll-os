"""Inventory the two offline input contexts. Does not create a product image."""
import datetime,json,tarfile,os,sys,subprocess,hashlib,re
from pathlib import Path
P=Path(__file__).resolve().parent
R=P.parents[4];L=P.parents[2];W=L/'packets/W14-DUAL/a1';C=W/'contexts2'
def guard():
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration') and not any(os.path.lexists(x/'STOP') for x in (R,L,P,W))
def git(*a):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*a])
def sha(raw):return hashlib.sha256(raw).hexdigest()
def info(f):return dict(path=f.relative_to(R).as_posix(),sha256=sha(f.read_bytes()),bytes=f.stat().st_size)
def read(f):return json.loads(f.read_bytes())
def emit(name,data):
    guard()
    target=P/name
    with target.open('x',encoding='utf8',newline='\n') as f:print(json.dumps(data,indent=2,sort_keys=True),file=f)
    return info(target)
def item(kind,name,digest,version=None,scope='optional',**props):
    assert re.fullmatch('[a-f0-9]{64}',digest)
    row=dict(type=kind,name=name,scope=scope,hashes=[{'alg':'SHA-256','content':digest}],properties=[dict(name='hexgenie:'+key,value=str(value)) for key,value in props.items()])
    if version:row['version']=version
    return row
guard()
now=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
source=read(P/'subjects.json')
rev=git('rev-parse','HEAD').decode().strip()
assert rev==source['revision'] and git('branch','--show-current').strip()==b'hx/next03-20261213'
ip=next((P/'images').glob('inputs-*.json'))
inp=read(ip)
lock=W/'meta1/locks2.json'; separate=W/'meta1/bootstrap.json'
assert sha(lock.read_bytes())==inp['debian']['lock']
primary=read(lock)['packages']
bs=read(separate)['packages']
supp={k:v for k,v in bs.items() if k not in primary or v['SHA256']!=primary[k]['SHA256']}
assert len(primary)==367 and len(supp)==12 and len(set(primary)&set(supp))==11
both=C/'inputs.json'
stages=read(both)
parts=[ip,lock,separate,W/'mirror1.json',both,P/'subjects.json',next((P/'images').glob('host-*.json'))]
manifest=dict(utc=now,head=rev,scope='Staging only. No installed package, product, complete transitive inventory or approval implied.',inputs=[info(p) for p in parts],bases={},status='BLOCKED')
for base,top in [('fedora','overlay/usr/lib/hexgenie/'),('debian','config/includes.chroot/usr/lib/hexgenie/')]:
    tab=source['contexts'][base]
    staged=stages[base]['inputs']
    assert [info(C/r['path'])['sha256'] for r in staged]==[tab['sha256']]*2
    with tarfile.open(C/staged[0]['path'],'r:') as archive:
        def extract(path):return archive.extractfile(path).read()
        names=archive.getnames()
        assert len(set(names))==len(names) and all(m.isfile() for m in archive.getmembers())
        items=[item('file',n,sha(extract(n)),scope='required',origin='staged bytes') for n in names]
        path='scaffold/durable/executor_bridge.py'
        assert tab['project_mismatches']==[path]
        raw=git('show',rev+':'+path)
        assert raw.count(b'\r\n')==231 and raw.replace(b'\r\n',b'\n')==extract(top+path)
        if base=='fedora':
            rpms=json.loads(extract('pins/os-rpms.lock.json'))['rpms']
            for x in rpms:items.append(item('file',x['file'],x['sha256'],origin='RPM lock reference only',bytes=x['size']))
            for k,row in inp['fedora']['verified_descriptors'].items():
                ref=row['ref']
                items.append(item('container',ref.split('@')[0],ref.split('@sha256:')[1],origin='OCI descriptor only',role=k))
        else:
            for role,pkgs in [('candidate-lock',primary),('bootstrap-only',supp)]:
                for k,x in pkgs.items():
                    items.append(item('library',k,x['SHA256'],x['Version'],origin=role,architecture=x['Architecture'],suite=x.get('suite','unknown'),filename=x['Filename'],bytes=x['Size']))
    doc={'bomFormat':'CycloneDX','specVersion':'1.5','version':1,'metadata':{'timestamp':now,'component':{'type':'file','name':staged[0]['path'],'hashes':[{'alg':'SHA-256','content':tab['sha256']}],'description':'Development input archive plus referenced dependencies only. Incomplete inventory.'}},'components':items,'compositions':[{'aggregate':'incomplete'}]}
    out=emit(base+'.cdx.json',doc)
    manifest['bases'][base]=dict(context=[info(C/r['path']) for r in staged],sbom=out,staged_files=len(names),references=len(items)-len(names),source_delta=dict(path=path,CRLF_to_LF=231,raw_sha256=sha(raw),stage_sha256=tab['files'][path]['sha256']),status='BLOCKED')
    print(base,len(names),'staged files and',len(items)-len(names),'dependency references')
print(emit('builder-manifest.json',manifest))
