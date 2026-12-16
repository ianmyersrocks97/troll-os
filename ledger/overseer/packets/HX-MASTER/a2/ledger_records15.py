"""Reconcile all historical DONE entries to immutable packet identities. No replay or queue writes."""
from pathlib import Path
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *

def review():
    safe()
    tree={line.split()[0]:line.split()[1:] for line in git('rev-list','--parents',REV).splitlines()}
    result={}
    all_logs=set()
    dispositions=collections.Counter()
    try_count=0
    for item in read(L/'QUEUE.json')['tasks']:
        if item['state']!='DONE':continue
        key=item['id']
        assert re.fullmatch('[A-Z0-9-]+',key) and key not in result
        root=L/'packets'/key/('a%d'%item['attempt'])
        assert root.resolve()==root and root.is_relative_to(L)
        def member(p):
            f=root/p
            assert '..' not in Path(p).parts and f.resolve()==f and f.is_relative_to(root) and f.is_file()
            return f
        for name in ['integration.json','review.md','protected.json']:
            assert sha(member(name))==item[name+'_sha256'],(key,name)
        receipt=read(member('integration.json'))
        protection=read(member('protected.json'))
        cr=read(member('criteria.json'))
        signed=member('review.md').read_text(encoding='utf8')
        assert key==cr['id']==receipt['id'] and cr['criteria']==item['acceptance']
        for c in cr['criteria']:
            assert sha(member(receipt['evidence'][c]))==receipt['hashes'][c],key
        build=receipt['built_commit']
        rev=receipt['commit']
        assert rev in tree and len(tree[rev])==2 and tree[rev][1]==build==item['built_commit']
        assert protection['matched'] and protection['continuation_head']==rev
        assert signed.splitlines()[0].strip()=='ACCEPT' and build in signed and 'family='+item['reviewer_family'] in signed
        assert item['builder_family']!=item['reviewer_family']
        groups=['test','contract','security']
        if item['runtime'] or item.get('disposition') in ('INTEGRATED_DEV','REUSE_VERIFIED'):
            groups+=['fallback','no_duplicate_effects','no_duplicate_receipts']
        unique=set()
        for group in groups:
            bef,aft=receipt['before'][group],receipt['after'][group]
            assert aft['branch']==BR and bef['command']==aft['command'] and bef['log']!=aft['log']
            for v,expected in [(bef,build),(aft,rev)]:
                assert v['revision']==expected and type(v['exit']) is int and v['exit']==0
                path=member(v['log'])
                assert sha(path)==v['sha256'],(key,v['log'])
                unique.add(path)
                try_count+=1
        if key.startswith('TGT-'):
            original=read(R/('receipts/targets/'+key+'.json'))
            assert original==read(member(receipt['after']['contract']['log']))==read(member(receipt['before']['contract']['log']))
            assert original['runtime']=='NOT_RUN' and original['eligible'] is False
            dispositions[original['disposition']]+=1
        all_logs.update(unique)
        result[key]=dict(merge=rev,build=build,receipt=info(member('integration.json')),reviewer=item['reviewer_family'],
                         attempt=item['attempt'],checks_each_side=len(groups),distinct_logs=len(unique))
    assert len(result)==120 and dispositions=={'BLOCKED':9,'DEFERRED':14,'ARCHIVE':1}
    return dict(revision=REV,entries=result,unique_log_paths=len(all_logs),historical_check_references=try_count,
                intake=dict(dispositions),limits='Recorded gate evidence and ancestry only. Runtime and final product integration are separate.')
if __name__=='__main__':
    out=review()
    print(len(out['entries']),out['unique_log_paths'],out['historical_check_references'],out['intake'])
