"""W31 Job Object lifetime and advisory-boundary check using only synthetic sibling files."""
import sys,os,ctypes as c,subprocess,hashlib,time,datetime,json,tempfile,socket
from pathlib import Path
P=Path(__file__).resolve().parent
R=P.parents[4]
assert Path.cwd()==R==Path('D:/hive-work/hx-resume-20261213/integration') and os.name=='nt'
def guard():
    if any(os.path.lexists(d/'STOP') for d in [R,P,P.parents[2]]):return 'STOP'
assert not guard()
py=Path(sys.executable)
assert hashlib.sha256(py.read_bytes()).hexdigest()==json.loads((P/'integrity.json').read_bytes())['interpreter']
sys.path.insert(0,str(R/'scaffold/runner'))
from processes import owned_run
child="""import os,sys,time,json,socket,ctypes as c
from pathlib import Path
assert 'USERPROFILE' in os.environ and Path.cwd()==Path(os.environ['USERPROFILE'])
k=c.WinDLL('kernel32',use_last_error=True)
flag=c.c_int()
assert k.IsProcessInJob(c.c_void_p(-1),None,c.byref(flag)) and flag.value==1
if sys.argv[1]=='lifetime':
    print(os.getpid(),flush=True)
    time.sleep(20)
else:
    fd=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    fd.close()
    Path('within').write_bytes(b'fixture')
    assert (Path.cwd().parent/'adjacent').read_bytes()==b'synthetic'
    print(json.dumps(dict(in_job=True,adjacent_read=True,tcp_socket_creation=True)))
"""
def record():
    runtime=R/'runtime'
    assert runtime.resolve()==runtime
    with tempfile.TemporaryDirectory(dir=runtime,prefix='w31job-') as d:
        work=Path(d); home=work/'test'
        assert work.parent==runtime and work.resolve()==work and work.name.startswith('w31job-') and not guard()
        home.mkdir()
        (work/'adjacent').write_bytes(b'synthetic')
        env={k:str(home) for k in ('USERPROFILE','TEMP','TMP','HOME','LOCALAPPDATA','APPDATA')}
        env.update(SYSTEMROOT=os.environ['SYSTEMROOT'],WINDIR=os.environ['WINDIR'],PATH=str(py.parent)+r';C:\Windows\System32')
        data={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'fs_network':'ADVISORY only. No connection attempted. Job controls process lifetime, not data access.','lifetime':'UNRUN'}
        for mode in ('control','lifetime'):
            assert not guard()
            log=work/(mode+'.out')
            cmd=[str(py),'-IB','-S','-c',child,mode]
            watched=[]
            k=c.WinDLL('kernel32',use_last_error=True)
            k.OpenProcess.restype=c.c_void_p
            def cancel():
                if guard():return 'STOP'
                if mode=='lifetime' and log.stat().st_size and log.read_bytes().endswith(b'\n'):
                    handle=k.OpenProcess(0x100000,False,int(log.read_text().strip()))
                    assert handle
                    watched.append(c.c_void_p(handle))
                    return 'CANCEL'
            row=owned_run(cmd,home,env,'',log,work/(mode+'.err'),12,cancel)
            data[mode+'_run']=row
            assert not row['stderr']['bytes']
            if mode=='control':
                assert not row['exit_code'] and (home/'within').read_bytes()==b'fixture'
                data['control']=json.loads(log.read_bytes())
            else:
                assert row['stop_reason']=='CANCEL' and len(watched)==1
                assert k.WaitForSingleObject(watched[0],2000)==0 and k.CloseHandle(watched[0])
                data['lifetime']='ENFORCED test process exited on cancellation'
            row['stdout']['retained']=row['stderr']['retained']=False
    assert not work.exists()
    data['disposable_removed']=True
    return data
row=record()
assert not guard()
with (P/'job-object.json').open('x') as f:json.dump(row,f,indent=2)
print(row['lifetime'],row['control'])
