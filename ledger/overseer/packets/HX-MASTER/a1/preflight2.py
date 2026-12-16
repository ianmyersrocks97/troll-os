"""P0 receipts. No previous gate is promoted by this inventory."""
from pathlib import Path
import datetime,os,sys,subprocess,json,hashlib,collections
P=Path(__file__).resolve().parent
L=P.parents[2]
R=L.parents[1]
W=L/'packets/W28/a1'
def guard():
    assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in (P,L,R))
def git(*a,cwd=R):
    guard()
    assert cwd in (R,Path('D:/Plans/hexGenieOS'))
    return subprocess.check_output(['git','--no-optional-locks',*a],cwd=cwd)
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def load(f):return json.loads(f.read_bytes().decode('utf-8-sig'))
def write(f,data):
    guard()
    with (P/f).open('x',encoding='utf8',newline='\n') as stream:json.dump(data,stream,ensure_ascii=False,indent=2);stream.write('\n')
utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
head='98a2d30a4117025a3a8b143015783bf0203eb6aa'
assert git('rev-parse','HEAD').decode().strip()==head
assert git('branch','--show-current').strip()==b'hx/next03-20261213'
owner=Path('D:/Plans/hexGenieOS')
anchors=['c5d749c7482386aa77490a012a96552065fad2d5','192755d8543d3786121f84be2496674ab510a43d']
for a in anchors:git('merge-base','--is-ancestor',a,head)
q=load(L/'QUEUE.json')
orig=json.loads(git('show','9464adc:ledger/overseer/QUEUE.json'))
xref=load(W/'queue-crosswalk.json')
release=load(R/'receipts/release-readiness-session13.json')
assert sha(R/'receipts/release-readiness.json')==release['baseline']['sha256']
assert len(release['gates'])==20 and len(xref['separate_targets'])==24
before={t['id']:t for t in orig['tasks']}
current={t['id']:t for t in q['tasks']}
assert len(before)==129 and len(current)==136 and before.keys()<=current.keys()
def counts(rows):return dict(collections.Counter(r['state'] for r in rows))
assert counts(current[k] for k in before)==counts(before.values())==dict(DONE=105,BLOCKED_HARD=12,BLOCKED_OWNER=12)
def row(t):return {k:t.get(k) for k in ('id','deps','state','blocker','attempt','evidence','built_commit')}
extra=[row(r) for k,r in current.items() if k not in before]
cost=load(P/'limits.json')
host=load(P/'host.json')
a=host['gpu'][1].split(', ')
assert all(v['Free']>cost['freeFloorBytes'][v['Name']] for v in host['volumes'] if v['Name'] in cost['freeFloorBytes'])
host['lmStudio_backends']=[r['PSChildName'] if isinstance(r,dict) else r for r in host['lmStudio_backends']]
host.pop('gpuOwners')
host['vram']={'usedMiB':int(a[2].split()[0]),'freeMiB':int(a[3].split()[0]),'temperatureC':int(a[5]),'per_process_MiB':dict(OBS=None,LM_Studio=None,HIVE=None,trial=0),'reason':'WDDM returned N/A per process. No trial lease or model change.','trial':'BLOCKED below 2048 MiB' if int(a[3].split()[0])<2048 else 'unassessed'}
cost.update(utc=load(P/'thresholds.json')['utc'],source='host-summary.json',prior='ledger/overseer/packets/W28/a1/limits.json',STOP=['STOP','ledger/overseer/STOP','profile/STOP','profile/state/STOP'],trialLeaseCount=1,liveLease=False)
assert load(P/'host-summary.json')==host
assert load(P/'thresholds.json')==cost
assert load(P/'protected-in.json')['matched']
guest=L/'packets/W14-GUEST/a1'
pair=load(guest/'guest-pair.json')['trials']
assert len({load(guest/tag/'verified.json')['boot_id'] for tag in ['boot1','boot2','recovery1','merged1','health1']})==5 and pair['fault1']['rejected_preexisting_marker'] and 'oracle' not in pair['fault1']
assert load(L/'summary.json')['queue_sha256']==sha(L/'QUEUE.json')
p=Path(sys.argv[1])
assert sha(p)=='aacd66159a3afebe44a4f9cee8f80e71a9021e3b9782c98eccc586706bd1884b'
text=p.read_text(encoding='utf8')
defaults=[l for l in text.splitlines() if l.startswith('| OD')]
assert len(defaults)==18
eol=(P/'eol.txt').read_text(encoding='utf-8-sig').splitlines()
assert all(('attr/-text' in l or 'attr/text eol=lf' in l) and ('i/lf' in l or 'i/none' in l or 'attr/-text' in l) for l in eol)
write('start.json',dict(utc=utc,master_sha256=sha(p),base=head,branch='hx/next03-20261213',anchors=anchors,root=str(R),entry_status=[],owner_root=str(owner),owner_status=git('status','--short','--branch',cwd=owner).decode().splitlines(),worktrees=git('worktree','list').decode().splitlines(),url=None,production=None,exception='decisions/OWNER_2026-12-13_full_access.md and ledger/overseer/OWNER_QUEUE.md I-01/I-02, continuation only',adoption='EXTEND W28 in place per docs/ACQUISITIONS.md',D16='No paid or API-key model provider, no fallback',STOP='ledger/overseer/STOP or root STOP',reviewed_cli='decisions/OWNER_2026-12-13_cli_repin.md',protection=sha(P/'protected-in.json'),W14=dict(command=[sys.executable,'-IB','ledger/overseer/packets/W14-GUEST/a1/replay.py'],exit=0,bootIDs=5,rejected='fault1 pre-existing marker before SQL',input=sha(guest/'guest-pair.json'),scope='prior evidence replay only',failed='receipts/W34-session11.json'),eol_checked=len(eol),prior_runlog=sha(L/'RUNLOG.jsonl'),routing='Ruflo keyword fallback architect, heuristic Opus. Native subscription Codex for serial implementation and read-only evidence. Claude subscription for independent review. No local GPU headroom. No API inference.',provisional=defaults))
write('queue-in.json',dict(utc=utc,queue=sha(L/'QUEUE.json'),original_rev='9464adc',original=counts(before.values()),current_original=counts(current[k] for k in before),full=counts(current.values()),added=extra,delta='Seven reviewed development tasks added after the frozen 129. No original gap closed.',open=[row(current[k]) for k in before if current[k]['state']!='DONE'],targets=xref['separate_targets'],release=release['counts'],watch='ledger/overseer/packets/W28/a1/intake.json',candidates='Appendix B, 38 identities by 3 environments. No change to the original count.'))
print(counts(before.values()), counts(current.values()),[r['id'] for r in extra],len(eol))
