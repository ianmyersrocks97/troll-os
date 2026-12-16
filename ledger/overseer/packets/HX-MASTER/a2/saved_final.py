"""Read only the five frozen synthetic deliveries. No application imports or live DB access."""
import sys,re,html,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *
def exports(folder):
    md=(folder/'report.md').read_text(encoding='utf-8')
    assert (folder/'report.html').read_text(encoding='utf-8')=='<pre>'+html.escape(md)+'</pre>'
    pdf=(folder/'report.pdf').read_bytes()
    end=re.search(rb'\nstartxref\n(\d+)\n%%EOF\n\Z',pdf)
    x=int(end[1])
    assert pdf[x:].startswith(b'xref\n0 6\n') and pdf.startswith(b'%PDF-1.4\n')
    offsets=re.findall(rb'^(\d{10}) 00000 n ',pdf[x:],re.M)
    assert len(offsets)==5
    for i,pos in enumerate(offsets,1):
        assert pdf[int(pos):].startswith(f'{i} 0 obj\n'.encode())
    stream=re.search(rb'5 0 obj\n<< /Length (\d+) >>\nstream\n(.*)\nendstream\nendobj\n\Z',pdf[:x],re.S)
    assert len(stream[2])==int(stream[1]) and b'/Contents 5 0 R' in pdf[:x]
    rows=[bytes.fromhex(line.decode()).decode('cp1252') for line in re.findall(rb'^<([A-F0-9]*)> Tj$',stream[2],re.M)]
    assert rows==md.splitlines() and len(rows)==stream[2].count(b' Tj')
    return md
def inspect():
    safe()
    base=R/'runtime/w28-genie/notes'
    fx=P.parent/'a1/fixtures'
    assert base.resolve()==base and not any(os.path.lexists(p/'STOP') for p in (base,base/'state'))
    assert sha(P/'resume.json')=='e180d9e599f0c5f15a0564cd68bf9cb7fdce5f635cd0a653fad2f28b9009a883'
    fixtures=read(fx/'manifest.json')['pairs']
    inputs={}
    for pair,members in fixtures.items():
        for i,meta in enumerate(members,1):
            f=fx/f'{pair}-v{i}.txt'
            assert f.name==meta['path'] and f.resolve()==f and sha(f)==meta['sha256']
            inputs[pair,i]=f.read_bytes()
    observed={}
    documents={}
    for r in read(P/'resume.json')['previous']:
        j,status,app=r['workflow']
        assert re.fullmatch('wo-[a-f0-9]{16}',j) and status=='SUCCESS'
        f=base/j/'saved'
        assert f.resolve()==f and not os.path.lexists(f.parent/'STOP')
        pinned=dict(r['saved'])
        assert len(pinned)==5 and {x.name for x in f.iterdir()}==set(pinned)
        assert all((f/k).resolve()==f/k and sha(f/k)==v for k,v in pinned.items())
        assert (f.parent/'dbos.sqlite').resolve()==f.parent/'dbos.sqlite' and sha(f.parent/'dbos.sqlite')==r['db']
        receipt=read(f/'receipt.json')
        e=read(f/'evidence.json')
        assert receipt['work_id']==e['job']==j and receipt['application']==app and receipt['status']=='PASS'
        assert receipt['members']=={k:v for k,v in pinned.items() if k!='receipt.json'}
        assert receipt['routes_used']==['pantheon.lexrank','HIVE-049','HIVE-023']
        assert e['fixture'] is True and e['model_summary'] is None and receipt['usage']['model_calls']==0
        pair=e['pair']
        key=(pair,e['recipe'])
        assert key not in documents and pair in fixtures
        documents[key]=e
        md=exports(f)
        assert j in md and all(x['largest_chunk']<=1536 for x in e['input_windows'])
        cites=[]
        for change in e['changes']:
            for i,side in enumerate(('before','after'),1):
                c=change[side]
                if c is None:continue
                src=inputs[pair,i]
                name=f'{pair}-v{i}.txt'
                lines=src.splitlines(keepends=True)
                off,n,ln=c['offset'],c['length'],c['line']
                assert 1<=ln<=len(lines) and n>0 and off==sum(map(len,lines[:ln-1]))
                assert c['text'].encode()==src[off:off+n]==lines[ln-1].rstrip(b'\r\n')
                assert c['path']==(fx/name).relative_to(R).as_posix() and c['sha256']==digest(src)
                assert c['text'] in md and c['sha256'] in md and f'{name} L{ln} / byte {off} + {n}' in md
                cites.append(dict(**c,section=change['id']+' '+side))
        assert cites==e['citations']
        observed[j]=dict(pair=pair,recipe=e['recipe'],count=len(cites),sha256=pinned['receipt.json'],report_lines=len(md.splitlines()),windows=e['input_windows'])
    assert set(documents)=={(k,'compare') for k in fixtures}|{(k,'checklist') for k in ('harbor','orchard')}
    for pair in fixtures:
        doc=documents[pair,'compare']
        # Independently subtract common lines as multisets, retaining duplicate counts.
        for i,side in enumerate(('before','after'),1):
            want=collections.Counter(inputs[pair,i].splitlines())-collections.Counter(inputs[pair,3-i].splitlines())
            assert want==collections.Counter(change[side]['text'].encode() for change in doc['changes'] if change[side])
        updates=[c for c in doc['changes'] if c['kind']=='Changed']
        assert len(updates)==1
        def timestamp(side):
            return re.fullmatch(r'(.+?)(2027-\d\d-\d\d)(.*)',updates[0][side]['text']).groups()
        a,b=map(timestamp,('before','after'))
        assert a[0]==b[0] and a[2]==b[2] and a[1]!=b[1]
        if pair=='atlas':
            assert all(w['chunks']==17 for w in doc['input_windows'])
        else:
            checklist=documents[pair,'checklist']
            assert checklist['selected']==['C1','C3'] and [c for c in doc['changes'] if c['id'] in checklist['selected']]==checklist['changes']
    assert sum(r['count'] for r in observed.values())==18
    return dict(revision=REV,source_manifest=sha(fx/'manifest.json'),deliveries=observed,citations=18,
                scope='Five existing deterministic synthetic jobs. Source differences, selection, byte ranges and three export formats. No model or arbitrary document claim.')
if __name__=='__main__':
    print(json.dumps(inspect(),indent=2))
