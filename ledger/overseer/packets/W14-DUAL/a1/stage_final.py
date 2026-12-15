"""Stage two isolated input contexts, recording any unmet inputs. No privileged engine calls."""
import json,sys,io,tarfile,uuid,hashlib,os,shutil,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import out,guard,sha,save
guard()
base=Path('D:/Plans/hexGenieOS/os-image')
p=out/sys.argv[1];p.mkdir()
config=json.loads((out/'meta1/locks2.json').read_bytes())
assert sha((out/'meta1/locks2.json').read_bytes())=='08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59'
known=json.loads((out.parents[1]/'W14/a1/s9-comparison-pins.json').read_bytes())['bootc']
for name,h in known['source_files'].items():assert sha((base/name).read_bytes())==h
assert all(sha((out/f'hive-v1-final-{suffix}.tar').read_bytes())=='fc5a197a923cbc4f788fe685e1834719e904136b41fddcb40b7fc55e08e3fa2a' for suffix in 'ab')
oci=json.loads((out/'oci1/result.json').read_bytes())
assert oci['images']['base']['labels']['containers.bootc']=='1'
assert oci['images']['base']['ref']==known['base']
report={}
def append(t,key,b,mode=0o444):
 m=tarfile.TarInfo(key);m.mode=mode;m.size=len(b);t.addfile(m,io.BytesIO(b))
for osname in ['fedora','debian']:
 guard()
 results=[]
 prefix='overlay/' if osname=='fedora' else 'config/includes.chroot/'
 identity=str(uuid.uuid5(uuid.NAMESPACE_URL,'urn:hexgenie:w14:test-state:'+osname))
 for suffix in 'ab':
  dest=p/(osname+'-inputs-'+suffix+'.tar')
  payload={}
  with tarfile.open(out/f'hive-v1-final-{suffix}.tar') as src,dest.open('xb') as f,tarfile.open(fileobj=f,mode='w',format=tarfile.USTAR_FORMAT) as t:
   for m in src:
    assert m.name=='usr' or m.name.startswith('usr/')
    if m.isdir():continue
    assert m.isreg() and m.mode==0o444 and m.uid==m.gid==0
    b=src.extractfile(m).read();payload[m.name]=sha(b)
    append(t,prefix+m.name,b)
   assert sha(json.dumps(payload,sort_keys=True,separators=(',',':')).encode())=='cdeb8c4d3680a3a283fec43edb8b269553721b9aa7e9d222f8b0670bc53b6b01'
   assert payload['usr/lib/hexgenie/os-image/hive/payload.json']=='424dd80aaaee95c2119231f2123e2db4f0493d3b7805ee93af133046fb8db080'
   mount=f"""[Unit]
Description=Private test HIVE state
[Mount]
What=/dev/disk/by-uuid/{identity}
Where=/var/lib/hexgenie
Type=ext4
Options=nosuid,nodev,noexec
TimeoutSec=10
[Install]
WantedBy=local-fs.target
"""
   append(t,prefix+'usr/lib/systemd/system/var-lib-hexgenie.mount',mount.encode())
   append(t,prefix+'usr/lib/systemd/system-preset/40-hexgenie.preset',b'enable var-lib-hexgenie.mount\n')
   append(t,prefix+'usr/lib/systemd/user-preset/40-hexgenie.preset',b'enable hexgenie-hive.service\n')
   append(t,prefix+'usr/lib/systemd/user/hexgenie-hive.service.d/account.conf',b'[Unit]\nConditionUser=hexgenie\n')
   if osname=='debian':
    packages=config['plans']['pantheon']['packages']
    lock='\n'.join(n+'='+config['packages'][n]['Version'] for n in packages)+'\n'
    append(t,'config/package-lists/hexgenie.list.chroot',lock.encode())
    append(t,'expected-lb-fields.json',(out/'config-criteria.json').read_bytes())
   else:
    recipe=(base/'Containerfile').read_text()
    assert recipe.count('RUN bootc container lint')==1
    append(t,'Containerfile.input',recipe.replace('RUN bootc container lint','COPY overlay/usr/ /usr/\nRUN bootc container lint').encode())
    append(t,'pins/os-pins.yaml',(base/'pins/os-pins.yaml').read_bytes())
    append(t,'pins/os-rpms.lock.json',(base/'pins/os-rpms.lock.json').read_bytes())
   append(t,'DEVELOPMENT_ONLY.txt',b'Input fragment only. No install or activation. Requires dedicated hexgenie uid 1000 account, isolated state volume with private work directory, display session, approved complete dependency set and review.\n')
  with tarfile.open(dest) as t:
   chk={m.name[len(prefix):]:sha(t.extractfile(m).read()) for m in t if m.name.startswith(prefix) and m.name[len(prefix):] in payload}
   assert chk==payload and len(payload)==88
  results.append(dict(path=dest.name,size=dest.stat().st_size,sha256=sha(dest.read_bytes())))
 assert results[0]['sha256']==results[1]['sha256']
 report[osname]=dict(test_state_uuid=identity,inputs=results,application_files=len(payload),status='BLOCKED',purpose='Repeatable staging only. Not bootable. No state volume formatted or attached.')
report['fedora'].update(base=known['base'],builder=known['builder'],stored=43002783744,active_overlay=5368709120,minimum_target=12*2**30,minimum_total=oci['min_existing_recipe_bytes'],cap=60000000000,container_config=oci['images']['base']['config'],blockers=['Current recipe allocation before image layers and staging exceeds the approved envelope.','Builder has Podman, but no admitted signed all-layer replacement for prior license and scanner failures. No SSH or deployment key injected.'])
assert report['fedora']['minimum_total']>report['fedora']['cap']
report['debian'].update(builder_packages=len(config['plans']['livebuilder']['packages']),guest_packages=len(config['plans']['pantheon']['packages']),blockers=['Missing populated native builder root, complete bootstrap and installer dependency closure, reviewed package configuration and authorized root scan disposition.','Projected critical matches remain unresolved. ISO and independently selectable update slots absent.'])
save(p/'inputs.json',json.dumps(report,indent=2).encode())
print([(k,v['inputs'][0]['sha256']) for k,v in report.items()])
