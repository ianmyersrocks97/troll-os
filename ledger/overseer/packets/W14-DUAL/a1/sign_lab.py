"""Offline cosign rehearsal over actual input artifacts. Never enrolled or deployed."""
from pathlib import Path
import sys,tempfile,subprocess,os,json,secrets,re,time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,save,out,sha
guard()
cos=Path('D:/Plans/hexGenieOS/runtime/tools/cosign/3.1.6/cosign-windows-amd64.exe')
pin=json.loads(Path('pins.yaml').read_bytes())['tools']['cosign']
assert cos.resolve()==cos and sha(cos.read_bytes())==pin['sha256']=='0a5abb35f16b18266d6f3991cb69f8933c4449c1eafb475ae57bde554b273ddf'
name=sys.argv[1];assert re.fullmatch('sign[0-9]+',name)
dest=out/name;dest.mkdir()
scope='Input digests only. This verifies a disposable offline blob signature. No OS image, deployment, update, guest trust or firmware verification.'
files=[out/'meta1/locks2.json',out/'oci1/result.json',out/'meta1/scan1/summary.json']
if len(sys.argv)>2:
 target=out/sys.argv[2];assert target.parent==out and target.resolve()==target and target.suffix=='.tar'
 files.append(target)
body=json.dumps(dict(scope=scope,sha256={str(f.relative_to(out)):sha(f.read_bytes()) for f in files}),sort_keys=True).encode()
media=dest/'media';trust=dest/'verifier'
media.mkdir();trust.mkdir()
artifact=media/'inputs.json';save(artifact,body)
altered=media/'changed.json';save(altered,body+b'\n')
private_dir=Path(os.environ['LOCALAPPDATA'])/'Temp'
assert private_dir.is_dir() and private_dir.resolve()==private_dir
proof={'scope':scope,'version':pin['version'],'cosign_sha256':pin['sha256'],'signed_file_sha256':sha(body),'operations':{}}
with tempfile.TemporaryDirectory(prefix='w14-ephemeral-',dir=private_dir) as folder:
 path=Path(folder)
 env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC')}
 env.update(USERPROFILE=folder,HOME=folder,LOCALAPPDATA=folder,TMP=folder,TEMP=folder,APPDATA=folder)
 password=secrets.token_hex(32)
 def run(key,cmd,secret=False):
  guard()
  r=subprocess.run([cos,*cmd],cwd=path,capture_output=True,timeout=50,env=dict(env,COSIGN_PASSWORD=password if secret else ''))
  proof['operations'][key]=dict(exit=r.returncode,stderr_hash=sha(r.stderr),stdout_hash=sha(r.stdout))
  print(key,r.returncode)
  if r.returncode and key in ('generate','sign','valid'):print(r.stderr.decode(errors='replace')[-320:].replace(password,'[redacted]'))
  return r.returncode
 assert run('generate',['generate-key-pair'],True)==0
 pub=trust/'cosign.pub';save(pub,(path/'cosign.pub').read_bytes())
 proof['key_sha256']=sha(pub.read_bytes())
 signature=media/'inputs.sig'
 assert run('sign',['sign-blob','--yes','--key',path/'cosign.key','--tlog-upload=false','--use-signing-config=false','--new-bundle-format=false','--output-signature',signature,artifact],True)==0
 def verify(label,file,sig):
  assert sha(pub.read_bytes())==proof['key_sha256']
  return run(label,['verify-blob','--offline','--key',pub,'--signature',sig,'--insecure-ignore-tlog=true',file])
 assert verify('valid',artifact,signature)==0
 assert verify('unsigned',artifact,media/'absent.sig')!=0
 assert verify('tampered',altered,signature)!=0
 assert verify('valid_again',artifact,signature)==0 and artifact.read_bytes()==body
assert not path.exists()
proof['private_material_removed']=True
save(dest/'result.json',json.dumps(proof,indent=2).encode())
