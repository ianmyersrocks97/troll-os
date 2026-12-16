from pathlib import Path
import subprocess as sp,sys,os,json,hashlib,datetime,platform,time
root=Path(__file__).resolve().parents[1]
art=root/'artifacts'
sha=lambda b:hashlib.sha256(b).hexdigest()
def run(track,*args,sub=''):
 d=root.parent/track/sub
 assert not any((t/f).exists() for t in [root,d] for f in ['STOP','ledger/overseer/STOP'])
 tmp=root.parent/track/'artifacts/tmp'
 tmp.mkdir(exist_ok=True,parents=True)
 env=dict(os.environ,TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),PYTHONDONTWRITEBYTECODE='1',GIT_OPTIONAL_LOCKS='0')
 head=sp.check_output(['git','rev-parse','HEAD'],cwd=d).decode().strip()
 diff=sp.check_output(['git','status','--porcelain','-uall'],cwd=d)
 start=time.monotonic()
 try:
  p=sp.run(args,cwd=d,env=env,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=150)
  rc,out=p.returncode,p.stdout
 except sp.TimeoutExpired as e:rc,out=124,e.stdout or b''
 chain=art/'chain.jsonl'
 prev=chain.read_bytes().splitlines() if chain.exists() else []
 name=f'{len(prev)+1:03}-{track}.log'
 (art/name).write_bytes(out)
 row=dict(track=track,cwd=sub,command=args,exit=rc,artifact=name,sha256=sha(out),revision=head,status_hash=sha(diff),environment=sha((platform.platform()+sys.version+os.environ['PATH']).encode()),utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),seconds=round(time.monotonic()-start,3),previous=sha(prev[-1]) if prev else None)
 with chain.open('ab') as f:f.write(json.dumps(row,sort_keys=True).encode()+b'\n')
 print(name,rc,out[-180:].decode(errors='replace').encode('ascii','replace').decode(),flush=True)
if __name__=='__main__':run(sys.argv[1],*sys.argv[2:])

