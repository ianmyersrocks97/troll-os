"""Re-run a fresh stock builder observation, using the original Windows checker on the full serial stream."""
import subprocess,sys,hashlib,json,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,out,sha,save
guard()
tag=sys.argv[1]
assert re.fullmatch('builder[2-9]',tag)
t=out/tag
subprocess.run([sys.executable,'-IB',out/'prepare_probe.py',tag],check=True)
s=(t/'launch.py').read_text()
start=s.index(" cmd=['/usr/bin/python3'")
end=s.index('\npin(base,basepin)',start)
s=s[:start]+""" with (trial/'console.tmp').open('xb') as f:f.write(raw)
""" +s[end:]
s=s[:s.index("assert witness['correlated']")]
s=s.replace("witness['warnings']=",r"""witness['unit_events']=[l[:230] for l in raw.decode(errors='replace').splitlines() if 'Failed to start' in l or 'preset' in l.lower()][:20]
witness['warnings']=""")
save(t/'boot.py',s.encode())
path=t/'console.tmp'
try:
 guard()
 subprocess.run(['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB',(t/'boot.py').relative_to(Path.cwd()).as_posix(),tag],check=True)
 guard()
 w=json.loads((t/'host-observed.json').read_bytes())
 raw=path.read_bytes()
 assert sha(raw)==w['console_sha256'] and len(raw)==w['console_bytes'] and w['observed'] and w['markers']==1 and w['kvm'] and w['no_scratch']
 c=json.loads((t/'target.json').read_bytes())['challenge']
 def check(c,b):return subprocess.run([sys.executable,'-IB','os-image/tests/guest_probe.py','check',c],input=b,capture_output=True,timeout=12)
 row=(t/'observation.bin').read_bytes();assert raw.count(row)==1
 ok=check(c,raw);assert ok.returncode==0
 r=json.loads(ok.stdout)
 assert r['challenge']==w['challenge']==w['environment']['challenge']==c and r['boot_id']==w['environment']['boot_id'] and r['network']==w['environment']['network']==['lo']
 negatives={}
 for k,ch,b in [('stale','0'*32,raw),('missing',c,raw.replace(row,b'')),('duplicate',c,raw+row)]:
  res=check(ch,b);assert res.returncode and not res.stdout
  negatives[k]=res.returncode
 save(t/'verified.json',json.dumps(dict(scope='Stock builder only',stream=sha(raw),sql=r,negative_exits=negatives,elapsed=w['elapsed_seconds']),indent=2).encode())
 print('full stream and negatives verified',c,r['boot_id'])
finally:
 if path.is_file() and path.resolve()==path and path.stat().st_nlink==1 and path.parent==t:path.unlink()
