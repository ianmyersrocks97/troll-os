"""Offline digest and plan comparison. Run after replay.py at this same revision."""
from pathlib import Path
import hashlib,sys,datetime,email.utils,time,json,os
sys.path.insert(0,str(Path(__file__).parent))
from replay import root,out,p,guard,sha,branch,head,pins,wsl
guard()
def read(f):return json.loads(f.read_bytes())
sys.path.insert(0,str((root/p).resolve()))
from cache import old_cache,check
start=time.strftime('%FT%TZ',time.gmtime())
replay=sorted(out.glob('replay-*.jsonl'))[-1]
rows=[json.loads(line) for line in replay.read_bytes().splitlines()]
assert len(rows)==5 and all(r['exit']==0 for r in rows[1:])
assert {Path(r['argv'][-1]).name for r in rows[1:]}=={'verify_final.py','verify_mirror.py','bootstrap.py','closure.py'}
report=dict(start=start,branch=branch,head=head,source=sha(Path(__file__)),scope='P0/P3 offline evidence only. Neither product built or booted. No external effects requested.',disposition='EXTEND W14-DUAL offline replay',replay=dict(file=replay.name,sha256=sha(replay)),commands=[[sys.executable,'-IB',(out/k).as_posix()] for k in ('replay.py','inputs.py')]+[[*wsl,'/usr/bin/python3','-IB',(out/'host.py').as_posix()]])
base=Path('D:/Plans/hexGenieOS')
op=base/'os-image/pins/os-pins.yaml'
oci=p/'oci1'
graph=read(oci/'result.json')
assert sha(op)==graph['pins']
cfg=read(op)
images={}
for name,key in [('base','base'),('bib','bootc_image_builder'),('akmods','nvidia_akmods')]:
    row=graph['images'][name]
    assert row['ref']==cfg[key]['image'] and row['ref'].endswith('@sha256:'+row['manifest'])
    def node(kind):
        f=oci/(name+'-'+kind+'.json')
        assert sha(f)==row[kind]
        return read(f)
    m=node('manifest')
    if 'manifests' in m:
        desc,=[x for x in m['manifests'] if x['platform'].get('os')=='linux' and x['platform'].get('architecture')=='amd64']
        assert desc['digest']=='sha256:'+row['amd64']
        m=node('amd64')
    c=node('config')
    assert m['config']['digest']=='sha256:'+row['config'] and c['rootfs']['diff_ids']==row['uncompressed_layer_ids']
    assert len(m['layers'])==row['layers']==len(c['rootfs']['diff_ids'])
    assert sum(x['size'] for x in m['layers'])==row['compressed_bytes']
    images[name]={k:row[k] for k in ('ref','amd64','config','layers','compressed_bytes','labels') if k in row}
plan=read(p/'contexts2/inputs.json')['fedora']
report['fedora']=dict(status='BLOCKED',pins=str(op),pins_sha256=graph['pins'],verified_descriptors=images,
    signatures='UNRUN. Descriptor hashes do not authenticate publishers or verify layer contents.',
    prior_failures=['ledger/overseer/packets/S0-09/a1/s9-gates.json',str(p/'builder2/host-observed.json'),'receipts/W14-session12.md'],
    previous_plan={k:plan[k] for k in ('stored','active_overlay','minimum_target','minimum_total','cap')},
    next_action='Review the conservative VM reservation with host.py output. Preserve prior disks. Resolve signed layer provenance and prior license and scan findings before an isolated conversion.')
old=old_cache()
lock=p/'meta1/locks2.json'
assert sha(lock)=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
current=read(lock)
packages=current['packages']
for x in packages.values():check(old.get(x['SHA256'],root/p/'meta1/objects'/x['SHA256']),x)
data=read(p/'meta1/cache2.json')
assert len(packages)==367 and sum(int(x['Size']) for x in packages.values())==data['verified_bytes'] and sum(x['SHA256'] in old for x in packages.values())==data['reused']
bootstrap=read(p/'meta1/bootstrap.json')
collisions={n:dict(bootstrap=x['Version'],active=packages[n]['Version'],suite=packages[n]['suite']) for n,x in bootstrap['packages'].items() if n in packages and x['Version']!=packages[n]['Version']}
expiry=min(email.utils.parsedate_to_datetime(r['until']) for r in current['inputs'].values() if r['until'])
assert expiry>datetime.datetime.now(datetime.timezone.utc)
guest=set(current['plans']['pantheon']['packages'])
report['debian']=dict(status='BLOCKED',rehashed=data,lock=sha(lock),revalidate_before_utc=expiry.isoformat(),signed_releases={n:dict(issued=x['date'],expires=x['until'],sha256=x['release'],valid_signers=len(x['signers'])) for n,x in current['inputs'].items()},one_new_snapshot=False,bootstrap_only=len(set(bootstrap['packages'])-packages.keys()),conflicting_versions=collisions,guest={k:packages[k]['Version'] if k in guest else None for k in ('python3','python3-yaml','python3-gi','gir1.2-gtk-3.0','evilwm','sway','live-config','sudo')},nulls='Absent from the selected guest plan',scan_evidence=str(p/'guestroot2/summary.json'),next_action='Revalidate signatures and validity before reuse. Refresh all suites together under approved scope. Keep the main-only supplement separate and repin overlapping packages to active security versions. Review dynamic live-build requirements, default user, source notices, scan findings and mount scope before any privileged stage.')
wheel=base/'evidence/s0-06-builder/linux-wheel-plan-3.json'
w=read(wheel)
assert w['lock_sha256']==pins['lock']
report['linux']=dict(status='BLOCKED',lock=pins['lock'],prior_wsl_plan=str(wheel),plan_sha256=sha(wheel),target=w['target'],packages={x['name']:x['version'] for x in w['packages']},correction='Session 13 reported 6.0.3. requirements.in, requirements.lock and pins.yaml use PyYAML 6.0.4.',next_action='Use the S0-06 verification result only for the existing CPython 3.12 DBOS subset. Resolve a distinct hash-locked closure for the Debian and Fedora guest ABIs and include the gateway, desktop and model path. Do not copy the WSL venv.')
guard()
with (out/time.strftime('inputs-%Y%m%dT%H%M%SZ.json',time.gmtime())).open('x') as f:json.dump(report,f,indent=2)
print('verified',len(images),'OCI graphs',len(old),'prior archives',len(packages),'current archives',len(collisions),'bootstrap version differences',len(guest),'guest packages')

