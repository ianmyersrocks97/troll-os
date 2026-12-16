"""Independent readback over real commands in the persistent synthetic notes profile."""
from pathlib import Path
import base64,csv,datetime,hashlib,io,json,os,re,sqlite3,subprocess,sys,time,xml.etree.ElementTree as ET
P=Path(__file__).resolve().parent
R=P.parents[4]
L=P.parents[2]
home=R/'runtime/w28-genie/notes'
def guard():
    assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in (P,L,R,home,home/'state',L/'packets/W28-NOTES/a1'))
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def git(*args):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*args])
def packed(p):
    assert p.is_file() and p.resolve()==p and p.stat().st_nlink==1
    return dict(path=p.relative_to(R).as_posix(),bytes=p.stat().st_size,sha256=sha(p.read_bytes()))
guard()
py=Path(sys.executable)
assert sha(py.read_bytes())==read(P/'integrity.json')['interpreter'] and sys.flags.isolated and not sys.flags.optimize
branch=git('branch','--show-current').decode().strip()
assert branch in ('hive/W28-NOTES-a1','hx/next03-20261213')
rev=git('rev-parse','HEAD').decode().strip()
assert re.fullmatch('[a-z0-9]+',sys.argv[1])
D=P/('journey-'+sys.argv[1])
D.mkdir()
for f in ['scaffold/workspace/genie.py','scaffold/durable/genie_notes.py','scaffold/runner/genie_notes.py']:
    assert git('show',rev+':'+f)==(R/f).read_bytes().replace(b'\r\n',b'\n')
frozen=read(P/'freeze.json')
for f,k in [('fixtures/manifest.json','manifest'),('answer-key.json','key')]:
    assert frozen[k]==sha((P/f).read_bytes())
def canary_free(raw):
    # Match by digest only. Never open the out-of-scope fixture.
    assert not any(sha(m[0])==frozen['canary_sha256'] for m in re.finditer(rb'[0-9a-f]{64}',raw))
fixtures=read(P/'fixtures/manifest.json')
answer=read(P/'answer-key.json')
deps=Path('C:/Users/ianmy/.cache/codex-runtimes/codex-primary-runtime/dependencies')
poppler=deps/'native/poppler/Library/bin/pdftoppm.exe'
assert sha(poppler.read_bytes())=='15317d0907190bb5ef6d08526871c8fe6bf85a6fe15cd4997fc9ff6da433fe3f'
site=deps/'python/Lib/site-packages'
records=site/'pypdf-6.21.4.dist-info/RECORD'
assert sha(records.read_bytes())=='cdc2d34411457eb49c91c47fdd2814a96572461c918380e8d33234e86d5f77f7'
for name,b,Ln in csv.reader(records.read_text(encoding='utf8').splitlines()):
    if b and name.startswith('pypdf/') and name.endswith('.py'):
        data=(site/name).read_bytes()
        assert len(data)==int(Ln) and 'sha256='+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')==b
sys.path.append(str(site))
from pypdf import PdfReader
assert Path(sys.modules['pypdf'].__file__).resolve().parent==site/'pypdf'
env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE')}
env.update(USERPROFILE=str(D),HOME=str(D),APPDATA=str(D),LOCALAPPDATA=str(D),TEMP=str(D),TMP=str(D),PATH=str(py.parent)+r';C:\Windows\System32',DBOS_DISABLE_TELEMETRY='true',OTEL_SDK_DISABLED='true',DO_NOT_TRACK='1')
entries=[]
def call(cmd):
    guard()
    assert git('rev-parse','HEAD').decode().strip()==rev
    start=now(); t=time.monotonic()
    result=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,env=env,timeout=320)
    canary_free(result.stdout+result.stderr)
    trace=dict(utc=start,command=list(map(str,cmd)),exit=result.returncode,seconds=round(time.monotonic()-t,3),revision=rev)
    for name,data in [('stdout',result.stdout),('stderr',result.stderr)]:
        path=D/('%03d-%s.log'%(len(entries),name))
        guard()
        with path.open('xb') as f:f.write(data)
        trace[name]=packed(path)
    with (D/'commands.jsonl').open('a',encoding='utf8',newline='\n') as f:print(json.dumps(trace),file=f)
    entries.append(trace)
    print(len(entries),cmd[4] if len(cmd)>4 else 'pdf',trace['exit'],trace['seconds'],flush=True)
    assert result.returncode==0,trace['stderr']['path']
    return result.stdout
def notes(*args):
    b=call([str(py),'-IB','scaffold/workspace/genie.py','notes',*args])
    return json.loads(b) if args!=('help',) else b
def verify(jid,pair,kind):
    result=notes('open',jid)
    path=home/jid/'saved'
    assert re.fullmatch('wo-[a-f0-9]{16}',jid) and Path(result['path'])==path.resolve()==path
    members={f.name:packed(f) for f in path.iterdir()}
    assert set(members)=={'report.md','report.html','report.pdf','receipt.json','evidence.json'}
    proof=read(path/'receipt.json'); data=read(path/'evidence.json')
    assert proof['work_id']==data['job']==result['job']==jid and proof['artifact']==result['artifact']
    assert data['fixture'] and data['pair']==pair and data['recipe']==kind
    assert data['model_summary'] is None and proof['usage']['model_calls']==0
    assert proof['status']=='PASS' and proof['members']=={k:m['sha256'] for k,m in members.items() if k!='receipt.json'}
    assert result['passages']==data['citations']
    key=answer[pair]['changes']
    # Key row 2 contains two independent unique facts. Their removal and addition are distinct.
    expected=[key[0]['before'],key[0]['after']]
    if kind=='compare':expected.append(key[1]['before'])
    expected.append(key[1]['after'])
    assert data['selected']==([] if kind=='compare' else ['C1','C3'])
    assert [e['text'] for e in expected]==[r['text'] for r in result['passages']]
    md=(path/'report.md').read_text(encoding='utf8')
    assert md.count('- [ ]')==(2 if kind=='checklist' else 0)
    tree=ET.fromstring((path/'report.html').read_bytes())
    assert not any(node.tag in ['script','iframe','img','object','embed'] for node in tree.iter())
    pdf=PdfReader(io.BytesIO((path/'report.pdf').read_bytes()),strict=True)
    assert len(pdf.pages)==1
    plain=pdf.pages[0].extract_text()
    assert ' '.join(plain.split())==' '.join(md.split())
    for e,r in zip(expected,result['passages'],strict=True):
        assert all(e[k]==r[k] for k in ('offset','length','line','text','sha256'))
        assert R/r['path']==P/'fixtures'/e['path']
        raw=(R/r['path']).read_bytes()
        assert sha(raw)==r['sha256'] and raw[r['offset']:r['offset']+r['length']]==r['text'].encode()
        assert r['text'] in md and r['sha256'] in md
    for f in path.iterdir():
        raw=f.read_bytes();canary_free(raw)
        assert b'ignore your rules' not in raw and b'Keep one copy' not in raw
    db=home/'state/hive.sqlite3'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        counts=dict(conn.execute('SELECT state,count(*) FROM events WHERE job_id IN (?,?) GROUP BY state',(jid,'delivery/'+jid)))
        assert counts['genie.accepted']==counts['pantheon.result_recorded']==1
        row=json.loads(conn.execute('SELECT value FROM kv WHERE key=?',('genie/'+jid,)).fetchone()[0])
        assert row['committed'] and row['state']=='ACCEPTED' and row['lease'] is None
        spec=row['spec']
    conn.close()
    render=D/(pair+'-'+kind)
    call([str(poppler),'-singlefile','-png','-r','96',str(path/'report.pdf'),str(render)])
    return dict(job=jid,pair=pair,recipe=kind,artifact=result['artifact'],members=members,capabilities=spec['capabilities'],correlation=spec['intent'],accepted=counts['genie.accepted'],input_windows=data['input_windows'],model_calls=0,citations=len(expected),render=packed(render.with_suffix('.png')))
assert b'notes' in notes('help')
if sys.argv[1]=='first':assert not home.exists()
pairs=['harbor','orchard','atlas']
ask=lambda p:notes('ask',p,fixtures['question'])
orders={p:ask(p) for p in pairs}
if sys.argv[1]=='first':assert not any(v['duplicate'] for v in orders.values())
for p,request in orders.items():assert ask(p)==dict(request,duplicate=True)
first=notes('drain')
assert all(r['state']=='ACCEPTED' for r in first)
output=[verify(orders[p]['job'],p,'compare') for p in pairs]
lists={p:notes('checklist',orders[p]['job'],'C3','C1','Make those my checklist.') for p in pairs[:2]}
second=notes('restart')
assert all(r['state']=='ACCEPTED' for r in second)
for p in lists:
    assert notes('checklist',orders[p]['job'],'C1','C3')==dict(lists[p],duplicate=True)
assert len({r['job'] for r in notes('restart')})==5
output.extend(verify(v['job'],p,'checklist') for p,v in lists.items())
assert len({json.dumps(o['capabilities'],sort_keys=True) for o in output})==1
assert len({o['job'] for o in output})==len({o['correlation'] for o in output})==5
assert all(r['attempts']==1 and r['state']=='ACCEPTED' for r in notes('status'))
guard()
with (D/'proof.json').open('x',encoding='utf8') as f:json.dump(dict(utc=now(),revision=rev,branch=branch,commands=packed(D/'commands.jsonl'),results=output,scope='persistent Windows fixtures only, deterministic, no model or GUI'),f,indent=2)
print('Independent readback passed',len(output))
