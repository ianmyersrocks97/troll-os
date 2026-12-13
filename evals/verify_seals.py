"""VERIFY-only: print counts/hashes only; never print canary strings."""
import argparse, hashlib, json, os, re
from pathlib import Path
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--holdout-root',required=True);ap.add_argument('--manifest',required=True);ap.add_argument('--scan-root',action='append',default=[]);a=ap.parse_args()
    root=Path(a.holdout_root).resolve();manifest=json.loads(Path(a.manifest).read_text());registry=json.loads((root/'CANARIES.json').read_text())
    tokens=[x['canary'] for x in registry['files']]+[registry['verify_canary']]
    assert all(re.fullmatch('[0-9a-f]{32}',x) for x in tokens)
    for row in manifest['files']:
        data=Path(row['path']).read_bytes();assert hashlib.sha256(data).hexdigest()==row['sha256']
        assert any(t.encode() in data for t in tokens)
    hits=[];scanned=0;unreadable=[];skipped_large=[]
    for scan in a.scan_root:
        for directory,dirs,files in os.walk(scan,onerror=lambda e:unreadable.append(str(e.filename))):
            dirs[:]=[d for d in dirs if d not in ('runtime','node_modules','.git','__pycache__','uv-cache','venv-work') and Path(directory,d).resolve()!=root]
            for name in files:
                p=Path(directory,name)
                try:
                    if p.is_symlink():continue
                    if p.stat().st_size>20_000_000:skipped_large.append(str(p));continue
                    data=p.read_bytes();scanned+=1
                except OSError:unreadable.append(str(p));continue
                if any(t.encode() in data for t in tokens):hits.append(str(p))
    status='FAIL' if hits else ('BLOCKED' if unreadable else 'PASS')
    result={'status':status,'sealed_files':len(manifest['files']),'canaries':len(tokens),'builder_visible_files_scanned':scanned,'leak_paths':hits,'unreadable_paths':unreadable,'skipped_large_paths':skipped_large,'limits':'Filesystem scan only; verifier must separately inspect commits and relevant transcripts. Runtime, uv-cache, venv-work, node_modules, .git object DB, symlinks and files over20MB excluded. Concurrently rebuilt dependency environments are not source worktrees.'}
    print(json.dumps(result));return status!='PASS'
if __name__=='__main__':raise SystemExit(main())
