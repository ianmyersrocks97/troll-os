from pathlib import Path
import hashlib,sys,json,subprocess,datetime,copy,itertools,re
packet=Path('ledger/overseer/packets/W34-ROLLBACK/a1')
assert not Path('ledger/overseer/STOP').exists() and Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
old=Path('D:/Plans/hexGenieOS/os-image/scripts/rollback_drill.sh').read_bytes()
oldsha=hashlib.sha256(old).hexdigest()
assert oldsha=='d711f6d7f448254cbba6269bc83f3b18b645b8202c81b192ddf486bd8076d916'
assert b'"$rc_unsigned" != 0' in old and b'and d["unsigned_switch_rejected"] is True' in old
script='os-image/scripts/rollback_drill.py'
def id_for(s):return hashlib.sha256(s.encode()).hexdigest()
one,two,bad=['sha256:'+id_for(s) for s in ['healthy','broken','unsigned']]
repo='ghcr.io/ianmyersrocks97/hexgenieos-image@'
run,b0,b1,b2=[id_for(s)[:32] for s in ['w34-recheck','first','second','last']]
def event(phase,boot,**kwargs):return dict(phase=phase,run=run,boot=boot,transport='ok',**kwargs)
def read(phase,boot,digest):
 problem=digest==two
 g=dict(unit='hive-gateway.service',state='active')
 if problem:g.update(state='failed',failed_command='ExecStartPre=/bin/false',exit=1)
 return event(phase,boot,status=dict(booted=digest,exit=0,staged=None),gateway=g,health_exit=int(problem),health=dict(booted_digest=digest,release='v2-drill' if problem else 'v1',healthy=not problem, failures=['hive-gateway.service not active','gateway liveness'] if problem else []))
obs=[read('baseline',b0,one),event('switch-unsigned',b0,remote_exit=1,target=repo+bad,policy=dict(subject=repo+bad,action='switch',decision='deny',reason='missing-signature')),read('after-refusal',b0,one),event('switch-v2',b0,remote_exit=0,target=repo+two,staged=two),read('drill',b1,two),event('rollback',b1,remote_exit=0,target=repo+one,staged=one),read('restored',b2,one)]
out={}
def check(label,events,ok=False):
 p=subprocess.run([sys.executable,'-IB',script,run,one,two,bad],input=json.dumps(events).encode(),capture_output=True,timeout=10)
 res=json.loads(p.stdout)
 assert p.returncode==int(not ok) and res['matched'] is ok and res['live_vm']=='NOT_RUN' and res['signature_verification']=='NOT_RUN' and res['release']=='BLOCKED' and not p.stderr
 out[label]={'exit':p.returncode,'output':res}
check('synthetic complete sequence',obs,True)
for label,idx,patch in [('SSH 255',1,dict(remote_exit=255,transport='error',policy=None)),('wrong subject',1,dict(policy={**obs[1]['policy'],'subject':repo+one})),('registry 403',1,dict(policy={**obs[1]['policy'],'reason':'unauthorized'})),('unsigned staged',2,dict(status={**obs[2]['status'],'staged':bad})),('no reboot',4,dict(boot=b0)),('wrong v2 cause',4,dict(gateway={**obs[4]['gateway'],'failed_command':'unrelated'})),('health identity mismatch',6,dict(health={**obs[6]['health'],'booted_digest':two})),('stale event',6,dict(run=b0))]:
 trial=copy.deepcopy(obs);trial[idx].update(patch);check(label,trial)
for i in range(7):check('missing '+str(i),obs[:i]+obs[i+1:])
print(json.dumps(dict(historical_sha=oldsha,old_ssh_exit_255_derived_rejection_flag=(255!=0),scope='Synthetic controller-only checks. The old flag is derived from its pinned predicate only. No guest, SSH session, keys or registry used.',observations=out),indent=2))
