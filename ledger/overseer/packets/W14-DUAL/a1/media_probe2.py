"""Add inert Debian readback to the stock offline W14 probe. No package code runs."""
import subprocess,sys,hashlib,json,re,textwrap,os,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,out,sha,save
from cache import old_cache,check,obj
guard()
tag=sys.argv[1];assert re.fullmatch('builder[3-9]',tag)
t=out/tag
raw=out/'deb1/packages.raw'
assert sha(raw.read_bytes())=='3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451'
d=out/'meta1';lock=d/'locks2.json'
assert sha(lock.read_bytes())=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
known=old_cache()
cfg=json.loads(lock.read_bytes())
for name in cfg['plans']['livebuilder']['packages']:
 x=cfg['packages'][name];check(known.get(x['SHA256'],obj/x['SHA256']),x)
subprocess.run([sys.executable,'-IB',out/'prepare_probe.py',tag],check=True)
j=json.loads((t/'seed.json').read_bytes())
target=json.loads((t/'target.json').read_bytes())
logic=(out/'unpack2.py').read_text().replace('@CHALLENGE@',target['challenge'])+'\nguest()\n'
j['user-data']=j['user-data'].replace('\npower_state:',"\n    /usr/bin/python3 -IB -S - <<'HX_UNPACK'\n"+textwrap.indent(logic,'    ')+"    HX_UNPACK\npower_state:")
seed=json.dumps(j).encode();save(t/'checked-seed.json',seed)
target['seed']=sha(seed);save(t/'checked-target.json',json.dumps(target).encode())
s=(out/'builder2/boot.py').read_text().replace("trial/'seed.json'","trial/'checked-seed.json'").replace("trial/'target.json'","trial/'checked-target.json'")
s=s.replace('def restrict():',"""media=work/'deb1/packages.raw'
pin(media,'3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451')
assert media.stat().st_nlink==1 and media.stat().st_size==62238720
assert host['reserved_conservative']+7000000000+3000000000<60000000000
args+=['-drive','file='+str(media)+',format=raw,if=virtio,readonly=on']
def restrict():""")
s=s.replace("witness['unit_events']=",r"""debrows=re.findall(rb'^HX_DEB:([a-zA-Z0-9+/=]{4,3000})\r?\n',raw,re.M)
witness['media_read_only']=sha(media)=='3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451'
witness['debian']=json.loads(base64.b64decode(debrows[0],validate=True)) if len(debrows)==1 and raw.count(b'HX_DEB:')==1 else None
witness['unpack_errors']=[l[:230] for l in raw.decode(errors='replace').splitlines() if 'Error:' in l or 'Traceback' in l or 'File "<stdin>"' in l][:15]
witness['unit_events']=""")
save(t/'media-boot.py',s.encode())
cmd=['wsl.exe','-d','hexgenie','-u','hexgenie','--exec','/usr/bin/python3','-IB']
checksig="import sys,json,pathlib; d=pathlib.Path('ledger/overseer/packets/W14-DUAL/a1').resolve();sys.path.insert(0,str(d));from indexes import verify;assert verify(d/'meta1')==json.loads((d/'meta1/verified.json').read_bytes());print('verified signed metadata')"
subprocess.run(cmd+['-c',checksig],check=True)
guard()
path=t/'console.tmp'
try:
 subprocess.run(cmd+[(t/'media-boot.py').relative_to(Path.cwd()).as_posix(),tag],check=True)
 guard()
 w=json.loads((t/'host-observed.json').read_bytes())
 raw=path.read_bytes()
 assert sha(raw)==w['console_sha256'] and len(raw)==w['console_bytes'] and w['observed'] and w['markers']==1 and w['kvm'] and w['no_scratch']
 c=target['challenge']
 def checksql(c,b):return subprocess.run([sys.executable,'-IB','os-image/tests/guest_probe.py','check',c],input=b,capture_output=True,timeout=12)
 row=(t/'observation.bin').read_bytes();assert raw.count(row)==1
 ok=checksql(c,raw);assert ok.returncode==0
 r=json.loads(ok.stdout)
 assert r['challenge']==w['challenge']==w['environment']['challenge']==c and r['boot_id']==w['environment']['boot_id'] and r['network']==w['environment']['network']==['lo']
 negatives={}
 for k,ch,b in [('stale','0'*32,raw),('missing',c,raw.replace(row,b'')),('duplicate',c,raw+row)]:
  res=checksql(ch,b);assert res.returncode and not res.stdout
  negatives[k]=res.returncode
 assert w['media_read_only'] and w['debian']==dict(json.loads((out/'root2/readback.json').read_bytes()),uid=65534,readonly=True,boot_id=r['boot_id'],challenge=c),w['unpack_errors']
 save(t/'verified.json',json.dumps(dict(scope='Inert Debian builder media readback on stock Fedora only',stream=sha(raw),sql=r,negative_exits=negatives,debian=w['debian'],elapsed=w['elapsed_seconds']),indent=2).encode())
 print('full stream and media verified',c,r['boot_id'])
finally:
 if path.is_file() and path.resolve()==path and path.stat().st_nlink==1 and path.parent==t:path.unlink()
