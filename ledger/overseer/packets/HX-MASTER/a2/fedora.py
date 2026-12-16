"""Read-only W14 builder recheck. QEMU version and help only. Preserve all QCOW2 files."""
import os,sys,hashlib,json,time,struct,shutil,subprocess,importlib.metadata as md
from pathlib import Path
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
p=root/'ledger/overseer/packets/W14-DUAL/a1'
g=p.parents[1]/'W14-GUEST/a1'
out=p.parents[1]/'HX-MASTER/a2'
home=Path('/home/hexgenie')
vm=home/'hx-vm'
probe=home/'hx-probe'
qr=probe/'root'
def guard():
    assert Path.cwd()==root and os.getuid()==os.geteuid()==1000 and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
    assert not any(os.path.lexists(d/'STOP') for d in (root,p.parents[2],p,g,out.parent,out,out.parent/'a1',root/'profile',root/'profile/state'))
def sha(f):
    assert f.resolve()==f and f.is_file()
    digest=hashlib.sha256()
    with f.open('rb') as r:
        while b:=r.read(32<<20):
            guard()
            digest.update(b)
    return digest.hexdigest()
def load(f):return json.loads(f.read_bytes())
def used(path):return path.stat().st_blocks*512
def usage(path):return sum(used(f) for f in path.rglob('*') if not f.is_symlink() and f.is_file())
guard()
assert out.resolve()==out==Path(__file__).parent and root.resolve()==root and home.resolve()==home
assert sha(Path(sys.executable).resolve())=='6aadb2fdb67d93edade833a074619e6be6b060d25ef47b0cebb6f0aa952bd410'
old=load(p/'after.json')
prior=load(g/'host.json')
inputs=load(g/'inputs.json')
def now():return time.strftime('%FT%TZ',time.gmtime())
report=dict(start=now(),uid=os.getuid(),disposition='EXTEND W14-GUEST/check-tools.py and W14-DUAL/snapshot.py without launch or old writes',sha256=sha(Path(__file__)),commands=[])
disks=report['disks']={}
base=vm/'dl/Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2'
build=vm/'build/build.qcow2'
assert {str(base),str(build)}==set(old['disks'])
for path in (base,build):
    guard()
    st=path.stat()
    rec=disks[str(path)]=dict(inode=st.st_ino,mtime_ns=st.st_mtime_ns,size=st.st_size,allocated=used(path),sha256=sha(path))
    assert rec==old['disks'][str(path)] and path.stat().st_mtime_ns==st.st_mtime_ns
    with path.open('rb') as r:
        magic,version,offset,length,bits,capacity=struct.unpack('>4sIQIIQ',r.read(32))
        assert magic==b'QFI\xfb' and version in (2,3) and length<=1024
        r.seek(offset)
        backing=r.read(length).decode() if length else None
        assert backing in (None,str(base))
    rec.update(capacity=capacity,backing=backing,matched_W14_DUAL_after=True)
    print(path.name,capacity,backing,flush=True)
import tarfile
plan=load(p/'contexts2/inputs.json')['fedora']
for item in plan['inputs']:
    f=p/'contexts2'/item['path']
    assert sha(f)==item['sha256']=='a70ea1f394133795baf2271efd0d4612e7017e560a28c9351b0f220fab2fbca2' and f.stat().st_size==item['size']
with tarfile.open(p/'contexts2/fedora-inputs-a.tar') as tf:
    member,=[t for t in tf if t.name.endswith('pins/os-rpms.lock.json')]
    assert member.isfile() and member.size<500000
    lock=json.load(tf.extractfile(member))
oci=p/'oci1'
info=load(oci/'result.json')['images']
assert info['base']['ref']==plan['base']==lock['base_image'] and info['akmods']['ref']==lock['akmods_image']
images=report['images']={}
blobs={}
def register(h,n):
    assert h.startswith('sha256:') and n>0 and blobs.setdefault(h,n)==n
for name in ('base','akmods','bib'):
    rec=info[name]
    index=oci/(name+'-manifest.json')
    assert sha(index)==rec['manifest']==rec['ref'].split('@sha256:')[1]
    f=index
    if 'amd64' in rec:
        f=oci/(name+'-amd64.json')
        assert sha(f)==rec['amd64']
        desc,=[x for x in load(index)['manifests'] if x['digest']=='sha256:'+sha(f)]
        assert desc['size']==f.stat().st_size and desc['platform']['architecture']=='amd64'
        register(desc['digest'],desc['size'])
    register('sha256:'+sha(index),index.stat().st_size)
    man=load(f); config=oci/(name+'-config.json')
    assert sha(config)==rec['config']==man['config']['digest'].split(':')[1]
    assert man['config']['size']==config.stat().st_size
    register(man['config']['digest'],man['config']['size'])
    ids=load(config)['rootfs']['diff_ids']
    assert len(ids)==len(man['layers'])==rec['layers'] and ids==rec['uncompressed_layer_ids']
    assert sum(layer['size'] for layer in man['layers'])==rec['compressed_bytes']
    images[name]=dict(manifest=sha(f),layers=len(ids),compressed=rec['compressed_bytes'],index=sha(index),config=sha(config))
    for layer in man['layers']:register(layer['digest'],layer['size'])
assert len(lock['rpms'])==19
for rpm in lock['rpms']:register('sha256:'+rpm['sha256'],rpm['size'])
vm_size=usage(vm);probe_size=usage(probe)
original=vm_size-used(build)+max(used(build),disks[str(build)]['capacity'])+probe_size+base.stat().st_size+disks[str(base)]['capacity']
assert original==43002783744 and disks[str(build)]['backing']==str(base)
total=original+plan['active_overlay']+plan['minimum_target']
assert total==61256394752 and plan['cap']==60000000000
raw=sum(blobs.values())+item['size']
single_backing=total-base.stat().st_size-disks[str(base)]['capacity']
report.update(end=now(),kvm=os.access('/dev/kvm',os.R_OK|os.W_OK),host_free=shutil.disk_usage(root).free,wsl_free=shutil.disk_usage(home).free,probe_allocated=probe_size,vm_allocated=vm_size,plan=plan,original_reserved=original,prestage=total,
    prestage_excess=total-plan['cap'],rpm_bytes=sum(x['size'] for x in lock['rpms']),rpm_count=len(lock['rpms']),
    unique_descriptors_and_rpms=len(blobs),compressed_stage_projection_with_one_context=raw,
    cap_deficit_with_staging=total+raw-plan['cap'],
    diagnostic_only=dict(backing_logical=base.stat().st_size,backing_virtual=disks[str(base)]['capacity'],backing_allocated=used(base),count_once_before_staging=single_backing,
        margin_after_compressed_staging=plan['cap']-single_backing-raw,authorized=False),
    decision='BLOCKED. Keep original capacity rule. Even zero packages cannot close the pre-stage excess. No old image, tool, layer or recovery input removed. Size projections omit uncompressed layers, temporary files, model and gateway. No launch or product claim.')
guard()
dst=out/'fedora.json'
tmp=dst.with_suffix('.tmp')
with tmp.open('x') as f:
    json.dump(report,f,indent=2)
    f.flush();os.fsync(f.fileno())
guard()
assert not dst.exists()
os.link(tmp,dst)
tmp.unlink()
print(total,raw,total+raw-plan['cap'],report['diagnostic_only'],report['kvm'])
