"""Canonical create-only Python installer: exact lock, hashes AND no source builds."""
from __future__ import annotations
import argparse,datetime,hashlib,json,os,pathlib,subprocess,zipfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
UV=ROOT/'runtime/tools/uv/0.13.15/uv.exe'
PYTHON=pathlib.Path('C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe')

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def clean_environment(temp_root):
    """Positive allowlist. Never enumerate/read provider credential variables."""
    temp_root.mkdir(parents=True,exist_ok=True)
    windows=os.environ.get('SystemRoot','C:/Windows')
    return {'SystemRoot':windows,'WINDIR':windows,'COMSPEC':str(pathlib.Path(windows)/'System32/cmd.exe'),
      'PATH':str(pathlib.Path(windows)/'System32'),'TEMP':str(temp_root),'TMP':str(temp_root),
      'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1','UV_PYTHON_DOWNLOADS':'never','UV_NO_CONFIG':'1',
      'DO_NOT_TRACK':'1','LITELLM_LOCAL_MODEL_COST_MAP':'True'}

def install_command(python,lock):
    return [str(UV),'--no-config','pip','install','--python',str(python),'--require-hashes','--no-build','--no-cache','-r',str(lock)]

def run_recorded(name,argv,out,env,expected=0):
    """Record argv/cwd/env NAMES/exit/output hashes; never credential values."""
    out.mkdir(parents=True,exist_ok=True)
    start=datetime.datetime.now(datetime.timezone.utc)
    result=subprocess.run(argv,cwd=ROOT,env=env,capture_output=True)
    stdout=out/(name+'.stdout.txt');stderr=out/(name+'.stderr.txt')
    with stdout.open('xb') as f:f.write(result.stdout)
    with stderr.open('xb') as f:f.write(result.stderr)
    record={'name':name,'argv':argv,'cwd':str(ROOT),'environment_policy':'positive allowlist, no inherited credential variables',
      'environment_names':sorted(env),'started_at':start.isoformat(),'finished_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'exit_code':result.returncode,'expected_exit_code':expected,'pass':result.returncode==expected,
      'stdout':{'path':str(stdout),'sha256':sha(stdout)},'stderr':{'path':str(stderr),'sha256':sha(stderr)}}
    with (out/(name+'.command.json')).open('x',encoding='utf-8') as f:json.dump(record,f,indent=2)
    print(json.dumps({'name':name,'exit_code':result.returncode,'expected_exit_code':expected,'record':str(out/(name+'.command.json'))}),flush=True)
    return record

def verify_uv(pins):
    archive=ROOT/'runtime/downloads/uv-x86_64-pc-windows-msvc.zip'
    if sha(archive)!=pins['tools']['uv']['sha256']:raise ValueError('uv archive differs from pin')
    with zipfile.ZipFile(archive) as z:
        members=[n for n in z.namelist() if pathlib.PurePosixPath(n).name=='uv.exe']
        if len(members)!=1 or hashlib.sha256(z.read(members[0])).hexdigest()!=sha(UV):raise ValueError('uv executable differs from pinned archive')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--venv',required=True,type=pathlib.Path);parser.add_argument('--evidence-dir',required=True,type=pathlib.Path)
    args=parser.parse_args();pins=json.loads((ROOT/'pins.yaml').read_text(encoding='utf-8'));lock=ROOT/'requirements.lock'
    if sha(lock)!=pins['python_lock']['sha256']:raise ValueError('lock differs from pins.yaml')
    verify_uv(pins)
    target=args.venv.absolute()
    if not target.is_relative_to((ROOT/'runtime').absolute()) or target.exists():raise ValueError('venv must be a NEW folder under project runtime')
    env=clean_environment(ROOT/'runtime/s0-02-fix-temp')
    result=run_recorded('create-clean-venv',[str(UV),'--no-config','venv','--python',str(PYTHON),str(target)],args.evidence_dir,env)
    if not result['pass']:return result['exit_code'] or 1
    result=run_recorded('clean-install',install_command(target/'Scripts/python.exe',lock),args.evidence_dir,env)
    return result['exit_code']

if __name__=='__main__':raise SystemExit(main())
