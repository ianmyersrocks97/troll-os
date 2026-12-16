"""Read-only W14 builder recheck. QEMU version and help only. Preserve all QCOW2 files."""
import os,sys,hashlib,json,time,struct,shutil,subprocess,importlib.metadata as md
from pathlib import Path
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
p=root/'ledger/overseer/packets/W14-DUAL/a1'
g=p.parents[1]/'W14-GUEST/a1'
out=p.parents[1]/'HX-MASTER/a1/images'
home=Path('/home/hexgenie')
vm=home/'hx-vm'
probe=home/'hx-probe'
qr=probe/'root'
def guard():
    assert Path.cwd()==root and os.getuid()==os.geteuid()==1000 and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
    assert not any(os.path.lexists(d/'STOP') for d in (root,p.parents[2],p,g,out.parent,out))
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
assert out.resolve()==out==Path(__file__).parent and root.resolve()==root and Path.home()==home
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
tools={}
for name in old['tools']:
    f=shutil.which(name,path='/usr/bin:/bin:'+str(qr/'usr/bin'))
    tools[name]=None if not f else dict(path=f,sha256=sha(Path(f).resolve()))
assert tools==old['tools']
report['tools']=tools
env=dict(HOME='/nonexistent',PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',LD_LIBRARY_PATH=str(qr/'usr/lib/x86_64-linux-gnu')+':'+str(qr/'lib/x86_64-linux-gnu'))
def run(args):
    guard()
    report['commands'].append(args)
    return subprocess.check_output(args,cwd=root,env=env,timeout=20,text=True)
for rel,h in inputs['files'].items():assert sha(qr/rel)==h
for rel,link in inputs['symlinks'].items():assert os.readlink(qr/rel)==link
assert not any(str(f.relative_to(qr)) not in inputs['files'] and str(f.relative_to(qr)) not in inputs['symlinks'] for f in qr.rglob('*') if f.is_symlink() or f.is_file())
for name,expected in prior['libraries'].items():
    listing=run(['/lib64/ld-linux-x86-64.so.2','--list',tools[name]['path']])
    found={}
    for line in listing.splitlines():
        if 'linux-vdso' in line:continue
        f=Path(line.split(' => ')[-1].strip().split(' ')[0]).resolve()
        assert str(f) in expected
        found[str(f)]=sha(f)
    assert found==expected
q=tools['qemu-system-x86_64']['path']
version=run([q,'--version']).splitlines()[0]
assert version==prior['executable']
models=run([q,'-machine','help']).splitlines()
firmware='seabios_1.16.3-2_all.deb'
digest=sha(probe/'apt/cache/archives'/firmware)
assert digest==inputs['packages'][firmware]
argv=load(p/'builder5/host-observed.json')['argv']
report['hypervisor']=dict(kernel=os.uname().release,kvm=os.access('/dev/kvm',os.R_OK|os.W_OK),kvm_modules=sorted(f.name for f in Path('/sys/module').glob('kvm*')),accelerators=run([q,'-accel','help']).splitlines(),version=version,pc_alias=[m for m in models if m.split()[:1]==['pc']],libraries_matched={k:len(v) for k,v in prior['libraries'].items()},prior_probe={k:argv[argv.index(k)+1] for k in ('-machine','-cpu','-m','-smp','-nic')},firmware_package=firmware,package_sha256=digest,verified_bios={k:v for k,v in inputs['files'].items() if k.startswith('usr/share/seabios/bios')},firmware_choice='Prior launch used -L without explicit -bios. Actual runtime selection unobserved. Product CPU and firmware unselected.')
vm_usage=usage(vm)
probe_usage=usage(probe)
plan=load(p/'contexts2/inputs.json')['fedora']
reserved=vm_usage-used(build)+max(used(build),disks[str(build)]['capacity'])+probe_usage+base.stat().st_size+disks[str(base)]['capacity']
total=reserved+plan['active_overlay']+plan['minimum_target']
report['resources']=dict(host_free=shutil.disk_usage(root).free,wsl_free=shutil.disk_usage(home).free,quota='W14 conservative planning envelope in bytes, not filesystem quota',vm_files=vm_usage,probe_files=probe_usage,backing_logical=base.stat().st_size,conservative_reservation=reserved,prior_reservation=prior['reserved_conservative'],overlay=plan['active_overlay'],target=plan['minimum_target'],total_before_staging=total,cap=plan['cap'],excess=total-plan['cap'],prior_trial_cap=prior['additional_trial_max'])
def installed(name):
    try:return md.version(name)
    except md.PackageNotFoundError:return None
report['wsl']=dict(python=sys.version.split()[0],distribution_metadata={n:installed(n) for n in ['PyYAML','dbos','litellm','PyGObject']},gtk_typelib=Path('/usr/lib/x86_64-linux-gnu/girepository-1.0/Gtk-3.0.typelib').is_file())
report['end']=now()
guard()
with (out/time.strftime('host-%Y%m%dT%H%M%SZ.json',time.gmtime())).open('x') as f:json.dump(report,f,indent=2)
print(report['hypervisor'],report['resources'],report['wsl'])

