"""Download only pinned archives; verify BEFORE extraction/execution into new runtime folders."""
from __future__ import annotations
import argparse,hashlib,json,pathlib,shutil,zipfile,tarfile,urllib.request
from prepare_pins import ROOT

def main():
    parser=argparse.ArgumentParser();parser.add_argument('names',nargs='+');args=parser.parse_args()
    pins=json.loads((ROOT/'pins.yaml').read_text(encoding='utf-8'))
    records=[]
    for name in args.names:
        p=pins['tools'][name]
        expected=p.get('sha256','')
        if len(expected)!=64:raise ValueError('no SHA256 pin: '+name)
        target=ROOT/'runtime'/'tools'/name/p['version']
        target.mkdir(parents=True,exist_ok=True)
        if any(target.iterdir()):raise ValueError('refuse to overwrite nonempty runtime folder: '+str(target))
        archive=ROOT/'runtime'/'downloads'/p['url'].split('/')[-1]
        archive.parent.mkdir(parents=True,exist_ok=True)
        if not archive.exists():
            with urllib.request.urlopen(p['url'],timeout=120) as r,archive.open('xb') as w:shutil.copyfileobj(r,w)
        digest=hashlib.file_digest(archive.open('rb'),'sha256').hexdigest()
        if digest!=expected:raise ValueError('SHA256 mismatch: '+name)
        # Refuse archive traversal and all archive links. New folders only.
        if archive.suffix=='.zip':
            with zipfile.ZipFile(archive) as z:
                for member in z.infolist():
                    path=(target/member.filename).resolve()
                    if not path.is_relative_to(target.resolve()) or member.external_attr>>16&0o170000==0o120000:raise ValueError('unsafe ZIP member')
                z.extractall(target)
        elif archive.name.endswith('.tar.gz'):
            with tarfile.open(archive) as t:
                for member in t:
                    if not (target/member.name).resolve().is_relative_to(target.resolve()) or member.issym() or member.islnk():raise ValueError('unsafe TAR member')
                t.extractall(target,filter='data')
        else:
            destination=target/archive.name
            if not destination.exists():shutil.copyfile(archive,destination)
        record={'name':name,'version':p['version'],'archive':str(archive),'sha256':digest,'directory':str(target),'status':'HASH_VERIFIED_INSTALLED'}
        records.append(record);print(json.dumps(record),flush=True)
    out=ROOT/'evidence'/'s0-02'/('installed-'+'-'.join(args.names)+'.json')
    out.write_text(json.dumps(records,indent=2),encoding='utf-8')

if __name__=='__main__':main()
