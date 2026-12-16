"""Recheck hashes without importing any provider, launching an engine or installing a package."""
from pathlib import Path
import csv,json,hashlib,base64,sys,os,datetime,urllib.request,time
root=Path('D:/hive-work/hx-resume-20261213/integration')
L=root/'ledger/overseer'
P=Path(__file__).resolve().parent
def check():
    assert Path.cwd()==root and not any(os.path.lexists(d/'STOP') for d in [root,L,P])
def sha(p):
    check()
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(p.read_bytes())
check()
pin,wh=read(L/'packets/W28/a1/wheel.json')
assert Path(sys.executable)==Path(pin['python']) and sys.flags.isolated and sys.dont_write_bytecode
for name, key in [('python','sha256'),('base_python','base_sha256')]:assert sha(Path(pin[name]))==pin[key]
assert sha(root/'requirements.lock')==pin['lock']
assert wh['sha256']==pin['wheel_cache_digest'] and wh['sha256'] in (root/'requirements.lock').read_text()
out={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'interpreter':pin['sha256'],'base':pin['base_sha256'],'lock':pin['lock'],'records':{},'cli':{}}
cli=read(L/'packets/CLI-REPIN/a1/official-verification.json')['pins']
for key,v in cli.items():
    actual=sha(Path(v['path']))
    out['cli'][key]=dict(match=actual==v['new_sha256'],actual=actual,pinned=v['new_version'])
    assert actual==v['new_sha256']
packages=Path(sys.executable).parents[1]/'Lib/site-packages'
assert sorted(p.name for p in packages.glob('*.pth'))==pin['pth']==['pywin32.pth']
assert [p.name for p in packages.glob('litellm-*.dist-info')]==['litellm-1.113.3.dist-info']
out['pth']=pin['pth']
for dist,n in pin['checked_records'].items():
    r=packages/dist/'RECORD'
    count=0
    with r.open(encoding='utf-8',newline='') as f:
        for name,digest,size in csv.reader(f):
            if not digest:continue
            p=(packages/name).resolve()
            assert p.is_relative_to(packages.parents[1]) and digest.startswith('sha256=')
            assert int(size)==p.stat().st_size and base64.urlsafe_b64encode(bytes.fromhex(sha(p))).decode().rstrip('=')==digest[7:],name
            count+=1
    out['records'][dist]=dict(count=count,record=sha(r),prior=n)
    print(dist,count,n,flush=True)
    assert count==n
scan=read(L/'packets/W14-DUAL/a1/meta1/scan1/tools.json')
assert sha(Path(scan['grype']['binary']))==scan['grype']['sha256']
out['scanner']=scan['grype']
out['db']=dict(date=scan['database']['built'],sha256=sha(Path(scan['database']['path'])))
out['wheel']=dict(wh,mode='prior publisher digest and lock + current RECORD checks')
with (P/'integrity.json').open('x') as f:json.dump(out,f,indent=2)
# One rehash in memory of the original package, no credentials, redirects or install.
assert wh['url'].startswith('https://files.pythonhosted.org/packages/') and wh['bytes']<60*1024**2
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
check()
started=time.monotonic()
h=hashlib.sha256(); n=0
with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect).open(wh['url'],timeout=20) as response:
    while True:
        check()
        b=response.read(1024*1024)
        if not b:break
        n+=len(b)
        assert n<=wh['bytes'] and time.monotonic()-started<90
        h.update(b)
assert h.hexdigest()==wh['sha256'] and n==wh['bytes']
with (P/'wheel-check.json').open('x') as f:json.dump(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),url=wh['url'],bytes=n,sha256=h.hexdigest(),installed=False),f,indent=2)
print('Matched original compressed wheel and lock.',flush=True)
