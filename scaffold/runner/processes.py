"""Own only newly spawned trees. No process-name/global termination."""
import ctypes, hashlib, os, re, signal, subprocess, time, threading
from pathlib import Path

# One deadline for the whole Windows tree teardown (not per member). Tree death was measured up to 11.3 s on a loaded
# machine (FIX r1) and ~0.1-0.3 s otherwise; 20 s leaves ~2x headroom without letting a stuck tree hold a step for minutes.
TEARDOWN_SECONDS=20.0

class TeardownIncomplete(RuntimeError):
    """The step's process tree could not be confirmed gone. `.result` is the finished owned_run result (stop_reason kept)
    and `.problems` says what was unconfirmed. run_order turns any exception into a FAIL receipt named after the class,
    so the subclass name carries the stop reason: TeardownIncomplete_TIME_LIMIT, TeardownIncomplete_CANCELLED, ..."""

def _incomplete(reason,problems,result):
    name='TeardownIncomplete_'+(re.sub(r'\W+','_',str(reason))[:40] or 'NONE' if reason else 'EXIT')
    exc=type(name,(TeardownIncomplete,),{})('TEARDOWN_INCOMPLETE (stop_reason=%s): %s'%(reason,'; '.join(problems)))
    exc.result=result;exc.problems=list(problems);return exc

if os.name=='nt':
    from ctypes import wintypes as w
    class PIDS(ctypes.Structure):_fields_=[('Assigned',w.DWORD),('Listed',w.DWORD),('Ids',ctypes.c_size_t*256)]
    def _last_error():return ctypes.get_last_error()
    def _kernel():
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];k.CreateJobObjectW.restype=w.HANDLE
        k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];k.CloseHandle.argtypes=[w.HANDLE]
        k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE;k.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD];k.WaitForSingleObject.restype=w.DWORD
        k.TerminateJobObject.argtypes=[w.HANDLE,ctypes.c_uint];k.QueryInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.c_void_p]
        return k
    def _teardown(k,job,seconds,clock=time.monotonic):
        """Kill every member of the job and confirm each has exited, within ONE deadline. Returns the list of problems
        ([] = every member confirmed gone). Never raises. Nothing is signalled by bare PID: only TerminateJobObject on the job
        handle kills; member handles are SYNCHRONIZE-only and are used just to wait. Job accounting reads empty right after
        TerminateJobObject while members are still exiting (and still hold cwd/files), so we wait on the members themselves.
        Handles are opened BEFORE the terminate so a member's PID cannot be recycled under us."""
        deadline=clock()+seconds;problems=[];held=[];ids=PIDS()
        queried=bool(k.QueryInformationJobObject(job,3,ctypes.byref(ids),ctypes.sizeof(ids),None))
        if not queried:problems.append('job member list query failed (error %d)'%_last_error())
        elif ids.Assigned>ids.Listed:problems.append('%d of %d job members not listed'%(ids.Assigned-ids.Listed,ids.Assigned))
        try:
            for pid in ids.Ids[:ids.Listed]:
                h=k.OpenProcess(0x100000,False,pid)
                if h:held.append((pid,h))
                elif _last_error()!=87:problems.append('pid %d cannot be opened (error %d): not confirmed gone'%(pid,_last_error()))  # 87 = no such process = already gone
            if (not queried or ids.Assigned) and not k.TerminateJobObject(job,0):problems.append('TerminateJobObject failed (error %d)'%_last_error())
            for pid,h in held:
                r=k.WaitForSingleObject(h,max(0,int((deadline-clock())*1000)))
                if r!=0:problems.append('pid %d still alive after %gs teardown deadline'%(pid,seconds) if r==258 else 'wait on pid %d failed (%#x)'%(pid,r))
        finally:
            for pid,h in held:k.CloseHandle(h)  # a failed close leaks a handle, it cannot leave a member running
        return problems

def owned_run(argv,cwd,env,prompt,stdout_path,stderr_path,seconds,guard=lambda:None):
    out=Path(stdout_path);err=Path(stderr_path)
    if out.exists() or err.exists():raise FileExistsError('existing process log')
    out.parent.mkdir(parents=True,exist_ok=True);start=time.monotonic();reason=None;job=None;problems=None
    with out.open('xb') as fo,err.open('xb') as fe:
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)|(4 if os.name=='nt' else 0)
        p=subprocess.Popen(argv,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=fo,stderr=fe,creationflags=flags,start_new_session=os.name!='nt')
        try:
            if os.name=='nt':
                k=_kernel()
                class IO(ctypes.Structure):_fields_=[(n,ctypes.c_ulonglong) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
                class BASIC(ctypes.Structure):_fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
                class EXT(ctypes.Structure):_fields_=[('BasicLimitInformation',BASIC),('IoInfo',IO),('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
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
                if os.name=='nt':problems=_teardown(k,job,TEARDOWN_SECONDS)
                else:os.killpg(p.pid,signal.SIGKILL)
            p.wait(timeout=10)
        finally:
            # Normal exit: the job is queried once; with no live member there is no terminate and no wait.
            if os.name=='nt' and job:
                if problems is None:problems=_teardown(k,job,TEARDOWN_SECONDS)
                k.CloseHandle(job)
            elif os.name!='nt':
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            if p.poll() is None:p.kill();p.wait(timeout=10)
    def meta(path):return {'path':str(path),'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    result={'exit_code':p.returncode,'stop_reason':reason,'elapsed_seconds':round(time.monotonic()-start,3),'stdout':meta(out),'stderr':meta(err),'tree_control':'Windows kill-on-close Job assigned before child resumes' if os.name=='nt' else 'owned process group'}
    # A tree that is not confirmed gone is never a clean step: stop_reason (TIME_LIMIT/CANCELLED/...) stays in the result and the exception.
    if problems:raise _incomplete(reason,problems,result)
    return result
