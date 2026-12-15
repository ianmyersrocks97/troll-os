from pathlib import Path
import json,sys,subprocess,hashlib,re,os,time,email.utils
root=Path('/mnt/d/hive-work/hx-resume-20261213/integration')
p=root/'ledger/overseer/packets/W14-DUAL/a1'
prior=p.parents[1]/'W14-GUEST/a1/debian'
keys=prior/'debian-2025.gpg'
def guard():
 assert Path.cwd()==root==root.resolve() and p.resolve()==p and os.getuid()==os.geteuid()==1000 and sys.flags.isolated and not sys.flags.optimize
 assert not any(os.path.lexists(d/'STOP') for d in [root,p,p.parents[2]])
def sha(f):
 assert f.resolve()==f and f.is_file()
 with f.open('rb') as a:return hashlib.file_digest(a,'sha256').hexdigest()
def dump(f,obj):
 guard()
 with f.open('x') as a:json.dump(obj,a,indent=2,sort_keys=True);a.write('\n')
env=dict(HOME='/nonexistent',LANG='C',LC_ALL='C',PATH='/usr/bin:/bin')
def verify(dest):
 guard()
 assert sha(keys)=='506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017'
 assert sha(Path('/usr/bin/gpgv'))=='f14d026b9eae172c432e015bce227483293b4966f2f3fdcfa582f71d3dbb2ae8'
 records={}
 for s in ['trixie','trixie-updates','trixie-security']:
  f=dest/(s+'.InRelease')
  result=subprocess.run(['/usr/bin/gpgv','--status-fd','1','--keyring',keys,f],env=env,capture_output=True,timeout=15,check=True)
  sigs=re.findall(r'^\[GNUPG:\] VALIDSIG (\w+)',result.stdout.decode(),re.M)
  assert len(set(sigs))>=2 and ('89C87ACEA5DD6B8E6A7068808E9F831205B4BA95' if s.endswith('security') else 'B8E5F13176D2A7A75220028078DBA3BC47EF2265') in sigs
  text=f.read_text()
  def field(key):return re.search('^'+key+r': (.+)$',text,re.M)[1]
  assert field('Codename')==s and field('Origin')=='Debian' and email.utils.parsedate_to_datetime(field('Date')).timestamp()<=time.time()+60
  expiry=field('Valid-Until') if s!='trixie' else None
  assert expiry is None or email.utils.parsedate_to_datetime(expiry).timestamp()>time.time()
  if not expiry:assert field('Version')=='13.8'
  rec=records[s]=dict(url='https://deb.debian.org/'+('debian-security' if s.endswith('security') else 'debian')+'/dists/'+s+'/',release=sha(f),keys=sha(keys),signers=sigs,date=field('Date'),until=expiry,files={})
  for suffix in ['','.xz']:
   fn='main/binary-amd64/Packages'+suffix
   ref,size=re.search(r'(?m)^ ([a-f0-9]{64})\s+(\d+) '+re.escape(fn)+r'$',text.split('SHA256:\n')[1]).groups()
   rec['files'][fn]=[ref,int(size)]
 return records
if __name__=='__main__':
 dest=p/sys.argv[1];assert dest.parent==p and dest.resolve()==dest
 entries=verify(dest)
 dump(dest/'verified.json',entries)
 print([(k,len(v['signers']),v['until']) for k,v in entries.items()])
