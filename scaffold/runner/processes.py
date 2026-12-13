"""Own only newly spawned trees. No process-name/global termination."""
import ctypes, hashlib, os, signal, subprocess, time, threading
from pathlib import Path

def owned_run(argv,cwd,env,prompt,stdout_path,stderr_path,seconds,guard=lambda:None):
    out=Path(stdout_path);err=Path(stderr_path)
    if out.exists() or err.exists():raise FileExistsError('existing process log')
    out.parent.mkdir(parents=True,exist_ok=True);start=time.monotonic();reason=None;job=None
    with out.open('xb') as fo,err.open('xb') as fe:
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)|(4 if os.name=='nt' else 0)
        p=subprocess.Popen(argv,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=fo,stderr=fe,creationflags=flags,start_new_session=os.name!='nt')
        try:
            if os.name=='nt':
                from ctypes import wintypes as w
                k=ctypes.WinDLL('kernel32',use_last_error=True)
                class IO(ctypes.Structure):_fields_=[(n,ctypes.c_ulonglong) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
                class BASIC(ctypes.Structure):_fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
                class EXT(ctypes.Structure):_fields_=[('BasicLimitInformation',BASIC),('IoInfo',IO),('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
                k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];k.CreateJobObjectW.restype=w.HANDLE
                k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];k.CloseHandle.argtypes=[w.HANDLE]
                job=k.CreateJobObjectW(None,None);info=EXT();info.BasicLimitInformation.LimitFlags=0x2000
                if not job or not k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)) or not k.AssignProcessToJobObject(job,w.HANDLE(int(p._handle))):raise OSError(ctypes.get_last_error(),'Cannot own suspended process tree')
                n=ctypes.WinDLL('ntdll');n.NtResumeProcess.argtypes=[w.HANDLE];n.NtResumeProcess.restype=ctypes.c_long
                if n.NtResumeProcess(w.HANDLE(int(p._handle)))!=0:raise OSError('Cannot resume own suspended child')
            def feed():
                try:p.stdin.write(prompt.encode('utf-8'));p.stdin.close()
                except (BrokenPipeError,OSError):pass
            writer=threading.Thread(target=feed,daemon=True);writer.start()
            while p.poll() is None:
                reason=guard()
                if reason:break
                if time.monotonic()-start>=seconds:reason='TIME_LIMIT';break
                if out.stat().st_size+err.stat().st_size>10_000_000:reason='OUTPUT_LIMIT';break
                from run_workorder import quota_message
                tail=b''
                for path in (out,err):
                    with path.open('rb') as f:f.seek(max(0,path.stat().st_size-65536));tail+=f.read()
                if quota_message(tail.decode('utf-8','replace')):reason='QUOTA';break
                time.sleep(.2)
            if reason:
                if os.name=='nt':k.CloseHandle(job);job=None
                else:os.killpg(p.pid,signal.SIGKILL)
            p.wait(timeout=10)
        finally:
            if os.name=='nt' and job:k.CloseHandle(job)
            elif os.name!='nt':
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            if p.poll() is None:p.kill();p.wait(timeout=10)
    def meta(path):return {'path':str(path),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    return {'exit_code':p.returncode,'stop_reason':reason,'elapsed_seconds':round(time.monotonic()-start,3),'stdout':meta(out),'stderr':meta(err),'tree_control':'Windows kill-on-close Job assigned before child resumes' if os.name=='nt' else 'owned process group'}
