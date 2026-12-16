"""Read W14 OCI documents and history. Never pull, extract, execute or re-label an image."""
from pathlib import Path
import sys, io, tarfile, re, copy
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
a=P.parent/'a1'
d=L/'packets/W14-DUAL/a1/oci1'
rev=git('rev-parse','HEAD')
assert rev=='1131914713c65fa2dc8f0b6a92d76d43738f542d'
assert not any(os.path.lexists(f/'STOP') for f in (d,d.parent,L/'packets/W28-REC/a1'))
def digest(b):return hashlib.sha256(b).hexdigest()
def gitraw(*args):
    guard()
    return subprocess.check_output(['git','--no-optional-locks',*args])
records={}
def raw(f,limit=16000000):
    assert f.resolve()==f and f.is_relative_to(R) and f.is_file() and 0<f.stat().st_size<=limit
    b=f.read_bytes()
    assert len(b)==f.stat().st_size
    key=f.relative_to(R).as_posix()
    records[key]=dict(size=len(b),sha256=digest(b))
    return b
for f in (a/'source-identity.json',a/'subjects.json',a/'builder-manifest.json',d/'result.json'):
    assert raw(f)==gitraw('show',rev+':'+f.relative_to(R).as_posix())
historical=read(a/'source-identity.json')['historical_only']['subjects']
prior=read(a/'subjects.json')
fragment=read(a/'builder-manifest.json')['bases']
images=read(d/'result.json')
assert set(historical)==set(prior['subjects'])=={'litellm','llama_swap','os'}
for base in ('fedora','debian'):
    pair=fragment[base]['context']
    assert len(pair)==2 and pair[0]['sha256']==pair[1]['sha256']==prior['contexts'][base]['sha256']
    for f in pair:
        b=raw(R/f['path'])
        assert digest(b)==f['sha256'] and len(b)==f['bytes']
    with tarfile.open(fileobj=io.BytesIO(b),mode='r:') as archive:
        members=[m for m in archive if m.isfile()]
        assert len({m.name for m in members})==len(members)
        if base=='fedora':
            pin,=[m for m in members if m.name=='pins/os-pins.yaml']
            blob=archive.extractfile(pin).read()
            assert digest(blob)==images['pins']
            fp=json.loads(blob)
        else:
            keys=[i['binding']['source_id'].encode() for i in historical.values()]
            for m in members:
                data=archive.extractfile(m).read()
                assert all(k not in data for k in keys)
def check_desc(desc,b):
    assert type(desc['size']) is int and len(b)==desc['size']
    assert desc['digest']=='sha256:'+digest(b)
def linux(index):
    matches=[m for m in index['manifests'] if (m['platform']['os'],m['platform']['architecture'])==('linux','amd64')]
    assert len(matches)==1
    return matches[0]
def compare(binding,ref,manifest,config):
    assert binding['source_id']==manifest
    meta=binding['source_metadata']
    assert meta['userInput']==ref and meta['repoDigests']==[ref]
    assert meta['manifestDigest']=='sha256:'+manifest and meta['imageID']=='sha256:'+config
    assert meta['os']=='linux' and meta['architecture']=='amd64'
def reject(fn,*args):
    try:fn(*args)
    except AssertionError:return
    raise AssertionError('bad descriptor accepted')
joined={}
for kind,name,pin in [('gateway','litellm','litellm'),('cpu','llama_swap','llama_swap_cpu'),('base','os',None)]:
    item=images['images'][kind]
    hist=historical[name]
    binding=hist['binding']
    h=prior['subjects'][name]
    assert h['historical']=='sha256:'+binding['source_id'] and binding['artifact_count']==h['artifacts']
    meta=binding['source_metadata']
    top=raw(d/(kind+'-manifest.json'))
    assert item['ref'].endswith('@sha256:'+digest(top)) and item['manifest']==digest(top)
    if pin:
        spec=fp['gateway_quadlet_images'][pin]
        assert spec['image']==item['ref']
        index=json.loads(top)
        desc=linux(index)
        platform=raw(d/(kind+'-amd64.json'))
        check_desc(desc,platform)
        assert digest(platform)==item['amd64']
        assert h['fedora_reference']==spec.get('amd64_manifest',spec['image'].split('@')[1])
        reject(linux,dict(index,manifests=index['manifests']+[desc]))
        reject(check_desc,desc,platform[:-1]+bytes([platform[-1]^1]))
        reject(check_desc,dict(desc,size=len(platform)+1),platform)
    else:
        platform=top
        assert fp['base']['digest']==h['fedora_reference']=='sha256:'+digest(top)
    manifest=json.loads(platform)
    config=raw(d/(kind+'-config.json'))
    check_desc(manifest['config'],config)
    assert digest(config)==item['config']
    c=json.loads(config)
    assert (c['os'],c['architecture'])==('linux','amd64')
    assert c['rootfs']['diff_ids']==item['uncompressed_layer_ids']
    assert len(manifest['layers'])==len(c['rootfs']['diff_ids'])==item['layers']
    assert sum(x['size'] for x in manifest['layers'])==item['compressed_bytes']
    if pin:
        compare(binding,item['ref'],digest(platform),digest(config))
        reject(compare,binding,item['ref'],digest(top),digest(config))
        reject(compare,binding,item['ref'],digest(platform),'0'*64)
    else:
        assert meta['manifestDigest']!='sha256:'+digest(top) and meta['imageID']!='sha256:'+digest(config)
        reject(compare,binding,item['ref'],digest(top),digest(config))
    joined[name]=dict(reference=item['ref'],previous_input=meta['userInput'],recorded_subject=meta['manifestDigest'],
        previous_config=meta['imageID'],inventory_sha256=hist['inventory']['sha256'],inventory_components=binding['artifact_count'],
        old_terms=hist['license_gate']['status'],index_sha256=digest(top) if pin else None,
        amd64_manifest_sha256=digest(platform),config_sha256=digest(config),layer_descriptors=len(manifest['layers']),
        relation='MATCH stored linux/amd64 manifest and config' if pin else 'DISTINCT historical local product versus base input',
        debian='UNRUN. No literal historical manifest digest in either verified input fragment.',installed='UNRUN')
# Reconstruct stage.py's deterministic file set from an in-memory Git archive and CMP pins.
lock='os-image/hive/payload.json'
project=read(R/lock)['project']
assert len(project)==14 and all(re.fullmatch('[A-Za-z0-9_./-]+',p) and '..' not in p for p in project)
assert sys.argv[1]=='b'
args=['archive','--format=tar',rev,'--',lock,*sorted(project)]
# Process-local Git switches. Never change repository or global settings.
arc=gitraw('-c','core.autocrlf=false','-c','core.eol=lf',*args)
defaults=gitraw(*args)
with tarfile.open(fileobj=io.BytesIO(arc),mode='r:') as tar:
    files={m.name:tar.extractfile(m).read() for m in tar if m.isfile()}
    assert set(files)==set(project)|{lock}
for key,b in files.items():assert b==gitraw('show',rev+':'+key)
differences={}
with tarfile.open(fileobj=io.BytesIO(defaults),mode='r:') as tar:
    for member in tar:
        if not member.isfile():continue
        b=tar.extractfile(member).read()
        if b==files[member.name]:continue
        assert b.replace(b'\r\n',b'\n')==files[member.name]
        differences[member.name]=dict(archive_sha256=digest(b),blob_sha256=digest(files[member.name]),changed=b.count(b'\r\n'))
assert set(differences)=={lock,'os-image/hive/hexgenie-pantheon.desktop','os-image/hive/notes/v1.md','os-image/hive/notes/v2.md'}
manifest=files[lock].replace(b'\r\n',b'\n')
payload=json.loads(manifest)
assert payload['project']==project and len(payload['cmp'])==74
root='usr/lib/hexgenie/'
entries={root+lock:digest(manifest)}
normalized={}
for group in ('project','cmp'):
    for k,pin in payload[group].items():
        if group=='project':
            b=files[k]
            staged=b.replace(b'\r\n',b'\n')
            assert digest(staged)==pin
            if staged!=b:normalized[k]=dict(pairs=b.count(b'\r\n'),blob_sha256=digest(b),staged_sha256=pin)
        else:
            assert all(prior['contexts'][b]['files'][k]['sha256']==pin for b in ('fedora','debian'))
        dest={'.desktop':'usr/share/applications/','.service':'usr/lib/systemd/user/'}.get(Path(k).suffix)
        key=dest+Path(k).name if dest else root+k
        assert key not in entries
        entries[key]=pin
bridge='scaffold/durable/executor_bridge.py'
assert list(normalized)==[bridge] and normalized[bridge]['pairs']==231
assert len(entries)==89
stages=[json.loads(line) for line in raw(L/'packets/W28-REC/a1/after-c-linux.log').splitlines() if b'"source_stage"' in line]
stage,=stages
assert stage['files']==len(entries) and stage['manifest_sha256']==digest(manifest)
assert stage['payload_sha256']==digest(json.dumps(entries,sort_keys=True,separators=(',',':')).encode())
assert git('rev-parse','HEAD')==rev
publish(P/('subjects-'+sys.argv[1]+'.json'),dict(revision=rev,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    inputs=records,subjects=joined,stage=stage,cmp_pins_only=74,git_project_files=14,default_windows_archive=differences,line_endings=normalized,
    controls='Tampered bytes, size, ambiguous Linux selection, index substituted for manifest, wrong config, product as base all rejected.',
    status='BLOCKED',limits='Links historical bindings to saved metadata, not layer bytes, signatures, actual installed files or licence approval. Current payload derived independently from Git blobs and historical CMP pins. No boot, build, install or extraction.'))
print('PASS descriptor chains 2 distinct product 1 normalized project 1 staged 89')
