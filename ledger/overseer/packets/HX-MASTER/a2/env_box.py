"""W31 synthetic Windows process probe. Disposable, explicitly removed profile. No network capability."""
import os,sys,time,json,hashlib,tempfile,datetime,subprocess,ctypes as c
from ctypes import wintypes as w
from pathlib import Path
P=Path(__file__).resolve().parent
R=P.parents[4]
def guard():
    assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration')
    assert not any(os.path.lexists(d/'STOP') for d in (R,P,P.parents[2],P.parents[1]/'W31-BOX/a1'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
guard()
assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
assert sha(Path(sys.executable))==json.loads((P.parent/'a1/integrity.json').read_bytes())['interpreter']
u=c.WinDLL('userenv',use_last_error=True)
k=c.WinDLL('kernel32',use_last_error=True)
a=c.WinDLL('advapi32',use_last_error=True)
ptr=c.c_void_p
dw=w.DWORD
size=c.c_size_t
class Startup(c.Structure):
    _fields_=[('cb',dw),('reserved',ptr),('desktop',ptr),('title',ptr),('fields',dw*8),('show',w.WORD),('reserved2',w.WORD),('data',ptr),('stdin',ptr),('stdout',ptr),('stderr',ptr),('attrs',ptr)]
class Process(c.Structure):
    _fields_=[('process',ptr),('thread',ptr),('pid',dw),('tid',dw)]
class Caps(c.Structure):
    _fields_=[('app',ptr),('list',ptr),('count',dw),('reserved',dw)]
class Basic(c.Structure):
    _fields_=[('times',c.c_longlong*2),('flags',dw),('min',size),('max',size),('processes',dw),('affinity',size),('priority',dw),('scheduling',dw)]
class Limits(c.Structure):
    _fields_=[('basic',Basic),('io',c.c_uint64*6),('process_memory',size),('job_memory',size),('peak_process',size),('peak_job',size)]
assert c.sizeof(Startup)==112 and c.sizeof(Limits)==144
def fun(lib,name,ret,*args):
    f=getattr(lib,name);f.argtypes=args;f.restype=ret;return f
def ok(v):
    if not v:raise c.WinError(c.get_last_error())
    return v
by=c.byref
close=fun(k,'CloseHandle',w.BOOL,ptr)
kill=fun(k,'TerminateProcess',w.BOOL,ptr,dw)
wait=fun(k,'WaitForSingleObject',dw,ptr,dw)
def boxed(exe,inputs,env,work,row):
    sid=ptr()
    name='HexGenie.Fixture.'+os.urandom(8).hex()
    create_profile=fun(u,'CreateAppContainerProfile',c.c_long,w.LPCWSTR,w.LPCWSTR,w.LPCWSTR,ptr,dw,ptr)
    dispose=fun(u,'DeleteAppContainerProfile',c.c_long,w.LPCWSTR)
    result=create_profile(name,name,'One disposable W31 synthetic test',None,0,by(sid))
    row.update(profile_result=result)
    if result: raise RuntimeError('temporary profile creation failed')
    try:
        execute(sid,exe,inputs,env,work,row)
    finally:
        fun(a,'FreeSid',ptr,ptr)(sid)
        row['delete_profile']=dispose(name)
        assert row['delete_profile']==0

def execute(sid,exe,inputs,env,work,row):
    label=ptr()
    ok(fun(a,'ConvertSidToStringSidW',w.BOOL,ptr,ptr)(sid,by(label)))
    sidtext=c.wstring_at(label.value)
    fun(k,'LocalFree',ptr,ptr)(label)
    assert sidtext.startswith('S-1-15-2-')
    src=exe.parent
    assert src.parent==work and src.resolve()==src and work.resolve()==work
    # Only the newly created subdirectory receives a temporary read/execute grant.
    guard()
    subprocess.run([str(acl),str(src),'/grant','*'+sidtext+':(OI)(CI)(RX)'],cwd=work,env=env,capture_output=True,check=True,timeout=10)
    ac=Caps(sid,None,0,0)
    alloc=fun(k,'InitializeProcThreadAttributeList',w.BOOL,ptr,dw,dw,ptr)
    n=size()
    alloc(None,1,0,by(n))
    attrs=c.create_string_buffer(n.value)
    ok(alloc(attrs,1,0,by(n)))
    ok(fun(k,'UpdateProcThreadAttribute',w.BOOL,ptr,dw,size,ptr,size,ptr,ptr)(attrs,0,0x20009,by(ac),c.sizeof(ac),None,None))
    si=Startup()
    si.cb=c.sizeof(si);si.attrs=c.addressof(attrs)
    proc=Process()
    job=ok(fun(k,'CreateJobObjectW',ptr,ptr,ptr)(None,None))
    lim=Limits()
    lim.basic.flags=0x2000|0x8|0x100
    lim.basic.processes=1
    lim.process_memory=256<<20
    ok(fun(k,'SetInformationJobObject',w.BOOL,ptr,dw,ptr,dw)(job,9,by(lim),c.sizeof(lim)))
    cmd=c.create_unicode_buffer(subprocess.list2cmdline([str(exe),*map(str,inputs)]))
    environ=c.create_unicode_buffer('\0'.join(x+'='+v for x,v in sorted(env.items(),key=lambda pair:pair[0].upper()))+'\0')
    create=fun(k,'CreateProcessW',w.BOOL,w.LPCWSTR,ptr,ptr,ptr,w.BOOL,dw,ptr,w.LPCWSTR,ptr,ptr)
    token=ptr()
    try:
        guard()
        row.update(stage='CreateProcessW',exists=exe.is_file(),access=os.access(exe,os.X_OK),identity=sha(exe)==row['binary']);ok(create(str(exe),cmd,None,None,False,0x08000000|0x80000|0x400|4,environ,str(src),by(si),by(proc)))
        ok(fun(k,'AssignProcessToJobObject',w.BOOL,ptr,ptr)(job,proc.process))
        ok(fun(a,'OpenProcessToken',w.BOOL,ptr,dw,ptr)(proc.process,8,by(token)))
        is_app=dw();nbytes=dw()
        ok(fun(a,'GetTokenInformation',w.BOOL,ptr,dw,ptr,dw,ptr)(token,29,by(is_app),4,by(nbytes)))
        assert is_app.value==1
        row.update(appcontainer=True,job=True,limit_bytes=lim.process_memory,capabilities=0,handles_inherited=False)
        guard()
        assert fun(k,'ResumeThread',dw,ptr)(proc.thread)==1
        assert wait(proc.process,15000)==0,'child timeout'
        code=dw()
        ok(fun(k,'GetExitCodeProcess',w.BOOL,ptr,ptr)(proc.process,by(code)))
        ok(fun(k,'QueryInformationJobObject',w.BOOL,ptr,dw,ptr,dw,ptr)(job,9,by(lim),c.sizeof(lim),None))
        row.update(child_exit=code.value,peak_bytes=lim.peak_process)
    finally:
        if proc.process and wait(proc.process,0)!=0:kill(proc.process,70);wait(proc.process,1500)
        for h in [token,proc.thread,proc.process,job]:
            if h:close(h)
        fun(k,'DeleteProcThreadAttributeList',None,ptr)(attrs)

compiler=Path('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
acl=Path('C:/Windows/System32/icacls.exe')
assert sha(compiler)=='eca02e6b15cde93009a59a3d129d5a77fb5008f2e1cf62cf573b6737c747ecc3'
assert sha(acl)=='cb9e55d4c02f4e55100724d2da9a1267f49e196bd39fcdf36cec6ea6314fad2a'
source=P.parent/'a1/PolicyProbe.cs'
row=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),host=sha(Path(__file__)),src=sha(source),compiler=sha(compiler),acl=sha(acl),scope='Fixture only. No installed worker approval, credential store, DNS, UDP, Internet or unrelated profile tested.',network='UNRUN',filesystem='UNRUN')
try:
    home=R/'runtime'
    assert home.resolve()==home
    with tempfile.TemporaryDirectory(dir=home,prefix='hx-app-') as d:
        work=Path(d)
        assert work.resolve()==work and work.parent==home and work.name.startswith('hx-app-')
        src=work/'allowed'
        guard()
        src.mkdir()
        exe=src/'probe.exe'
        env={'SystemRoot':'C:\\Windows','WINDIR':'C:\\Windows','TEMP':str(work),'TMP':str(work),'USERPROFILE':str(work),'HOME':str(work),'PATH':'C:\\Windows\\System32','COMPLUS_EnableDiagnostics':'0'}
        env.update(APPDATA=str(work),LOCALAPPDATA=str(work),SystemDrive='C:')
        cmd=[str(compiler),'/noconfig','/nologo','/target:exe','/platform:x64','/reference:'+str(compiler.parent/'System.dll'),'/out:'+str(exe),str(source)]
        guard()
        build=subprocess.run(cmd,capture_output=True,env=env,cwd=work,timeout=20)
        assert build.returncode==0,build.stdout[:300]
        row.update(binary=sha(exe))
        allowed=src/'control'
        outside=work/'outside'
        attempted=work/'attempt'
        guard()
        allowed.write_text('fixture');outside.write_bytes(os.urandom(24))
        prior=sha(outside)
        assert allowed.read_text()=='fixture' and not attempted.exists()
        boxed(exe,[allowed,outside,attempted],env,work,row)
        code=row['child_exit']
        row.update(intact=prior==sha(outside),outside_created=attempted.exists())
        assert code<16 and code&1 and row['intact']
        row['filesystem']='ENFORCED' if code&6==6 and not attempted.exists() else 'ADVISORY'
        row['network']='ENFORCED loopback TCP canary only' if code&8 else 'ADVISORY'
    row['clean']=not work.exists()
except Exception as e:
    import traceback;row['trace']=traceback.format_exc();row['failure']=str(e)[:300]
    raise
finally:
    row['removed']=not work.exists() if 'work' in locals() else None
    guard()
    assert sys.argv[1].isalnum()
    with (P/('appcontainer-'+sys.argv[1]+'.json')).open('x') as f:json.dump(row,f,indent=2)
    print(row)
