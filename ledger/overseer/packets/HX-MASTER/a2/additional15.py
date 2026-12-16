"""Independent literal checks on the final packet. No local worker or stored command launch."""
from pathlib import Path
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *

def closures():
    safe()
    wheels=read(P/'wheel-tags.json')
    markers=read(P/'wheel-markers.json')
    projection=read(P/'abi-projection.json')
    assert all(sha(R/k)==v for k,v in wheels['sources'].items())
    assert markers['sources']==sha(P/'wheel-tags.json') and projection['source']==info(P/'wheel-markers.json')
    assert len(markers['files'])==12 and sum(len(v['requirements']) for v in markers['files'].values())==112
    assert len(projection['edges'])==13 and projection['projects']==11 and projection['status']=='BLOCKED'
    assert projection['need_compatible_artifacts']=={'greenlet':'3.5.6','psycopg-binary':'3.3.10','pyyaml':'6.0.4'}
    assert len(projection['universal_candidates'])==8
    for k,v in projection['need_compatible_artifacts'].items():
        options=[n for n in wheels['files'] if n.startswith(k.replace('-','_')+'-'+v+'-')]
        assert len(options)==1 and '-cp312-cp312-' in options[0]
    rec=read(P/'dependencies-final.json')
    assert rec['original']['states']==dict(DONE=105,BLOCKED_HARD=12,BLOCKED_OWNER=12)
    assert rec['session14']['states']==dict(DONE=113,BLOCKED_HARD=12,BLOCKED_OWNER=12)
    assert rec['current']['states']==dict(DONE=120,BLOCKED_HARD=12,BLOCKED_OWNER=12)
    assert rec['source']==sha(P/'scope-v3.json')
    scope=read(P/'scope-v3.json')
    rows=list(csv.DictReader(io.StringIO((P/'software-v2.csv').read_text(encoding='utf8'))))
    platforms=set(x['platform'] for x in rows)
    assert len(platforms)==3
    for platform in platforms:
        part=[x for x in rows if x['platform']==platform]
        assert collections.Counter(x['source_ids'][0] for x in part)=={'T':24,'A':23,'B':38}
        assert all(x['adapter']=='NOT_RUN' and x['last_passing_product_integration']=='none verified' for x in part)
        assert sum('A3.1' in x['source_ids'] and 'TGT-07' in x['source_ids'] for x in part)==1
    assert len(scope['appendixA_components']['by_line'])==20
    matrix=read(T/'release-readiness-session15.json')
    assert matrix['release_url'] is matrix['production_base'] is None
    assert matrix['counts']=={'BLOCKED':10,'UNRUN':10} and matrix['applicable_counts']=={'BLOCKED':12,'UNRUN':32}
    for row in matrix['appendix_C']:
        for cell in row['candidates'].values():
            f=R/cell['evidence']
            assert f.resolve()==f and f.is_relative_to(R) and f.is_file()
    assert len(matrix['appendix_C'])==17
    for task in ('W23-REPLAY','W24-REPLAY'):
        w=L/'packets'/task/'a1'
        data=read(w/'integration.json')
        for group in ('test','contract','security'):
            f=w/data['before'][group]['log']
            g=w/data['after'][group]['log']
            assert f.read_bytes()==g.read_bytes()
            if task=='W24-REPLAY':
                old=L/'packets/W24-STAGE/a1'/('before-'+group+'.log')
                extra=[s for s in g.read_bytes().splitlines() if s not in old.read_bytes().splitlines()]
                assert len(extra)==(13 if group=='security' else 1)
                assert [s for s in g.read_bytes().splitlines() if s not in extra]==old.read_bytes().splitlines()
                assert b'W24 WITHHELD' in g.read_bytes()
            else:assert b'20 gates | 35 packets | 708 command records | 103 historical files' in g.read_bytes()
    assert sha(T/'staged-release.json')=='0eae65690fc4e38ce53afe0514050807cd6d54e4afefb3cf460182f594bd92ca'
    return dict(scope_rows=len(rows),platforms=sorted(platforms),abi_needs=projection['need_compatible_artifacts'],
                python_candidates=8,projection_edges=13,reviewed_tasks=len(rec['added']),staging_projection='unchanged')

def output_check():
    safe()
    frozen=P.parent/'a1/freeze.json'
    assert sha(frozen)=='ea779c7f8b83d11039cea762338ebedf3d7a86d453615a618e1570b4cce2f571'
    # Same SHA comparison as the original journey. Never read the out-of-scope canary.
    pin=read(frozen)['canary_sha256']
    indicators=re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|ghp_[a-zA-Z0-9]{36}|sk-[a-zA-Z0-9]{40}')
    def check(raw):
        assert not indicators.search(raw)
        assert all(digest(m[1])!=pin for m in re.finditer(rb'(?=([0-9a-f]{64}))',raw))
    files=[]
    for d in [P,P/'notices']+[L/'packets'/t['id']/'a1' for t in read(P/'dependencies-final.json')['added']]:
        assert d.resolve()==d and not os.path.lexists(d/'STOP')
        files.extend(x for x in d.iterdir() if x.is_file() and x.suffix in ('.err','.out','.log','.jsonl'))
    decoded=0
    for f in files:
        assert f.resolve()==f
        raw=f.read_bytes()
        check(raw)
        if f.suffix=='.jsonl':
            for line in raw.splitlines():
                row=json.loads(line)
                if 'refs' in row and 'log' in row:
                    data=base64.b64decode(row['log'],validate=True)
                    assert digest(data)==row['sha256']
                    check(data)
                    decoded+=1
    root=R/'runtime/w28-genie/notes'
    assert root.resolve()==root and not any(os.path.lexists(d/'STOP') for d in (root,root/'state'))
    saved=0
    for job in read(P/'resume.json')['previous']:
        for name,expected in job['saved']:
            f=root/job['workflow'][0]/'saved'/name
            assert f.resolve()==f and f.is_relative_to(root) and sha(f)==expected
            check(f.read_bytes())
            saved+=1
    assert saved==25 and decoded>=438
    return dict(revision=REV,files=len(files),decoded_command_logs=decoded,saved_files=saved,canary_matches=0,
                limits='Exact lowercase hex canary in captured logs and saved bytes. Known credential patterns only. No claim for arbitrary encodings, uncaptured streams, or system-wide writes.')
if __name__=='__main__':
    print(closures())
    print(output_check())
