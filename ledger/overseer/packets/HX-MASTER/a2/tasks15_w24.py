"""W24 continuation uses the same serial queue and pre/post review procedure as W23."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import dispatch,queue,BR
TASKS={}
TASKS['W24-REPLAY']=('W24','Bind the staged rehearsal to original W23 and the reviewed successor',[
    'Check the 14 original staging inputs, including the captured W23 file with unchanged byte, digest and Git identity. Require the exact reviewed current W23 validator. Preserve all historical surfaces, blocked gates and the withheld release projection.',
    'Require the W23-REPLAY build, protected merge, independent acceptance, pinned diff and all six pre/post logs. Refuse substituted or missing current, prior, review, evidence and wrong release claims in memory. Read only fixed, approved local paths. Never execute evidence or publish.',
    'Run W24-STAGE test, contract and security on the branch and merge using original commands. Require the same 146 distinct commands for the campaign regression and keep W23 and W24 release states unchanged.'
],['tools/check_staged_release.py'])
def state(name):return next(r['state'] for r in read(L/'QUEUE.json')['tasks'] if r['id']==name)
def evidence(w):return w.relative_to(R).as_posix()
def change(name,phase,tag):
    guard()
    w=L/'packets'/name/'a1'
    assert not os.path.lexists(w/'STOP') and git('branch','--show-current')==BR
    parent,title,criteria,paths=TASKS[name]
    assert not git('status','--porcelain','--','scaffold','os-image','tools')
    if phase=='dispatch':return dispatch(parent,name,title,criteria,paths,True)
    head=git('rev-parse','HEAD')
    built=git('rev-parse','hive/'+name+'-a1')
    base=git('merge-base',built,head) if phase!='close' else git('rev-parse','HEAD^1')
    assert sorted(git('diff','--name-only',base,built).splitlines())==sorted(paths)
    patch=subprocess.check_output(['git','diff','--binary',base,built,'--'])
    if not (w/'change.diff').exists():
        with (w/'change.diff').open('xb') as f:f.write(patch)
    assert (w/'change.diff').read_bytes()==patch
    def checks(step,rev):
        result=read(w/(step+'-'+tag+'.json'))
        assert len(result)==6
        for r in result.values():
            assert not r['exit'] and r['revision']==rev and r['sha256']==sha(w/r['log'])
        return result
    before=checks('before',built)
    if phase=='verify':
        assert base==head
        if state(name)=='DISPATCHED':queue('set',name,'BUILT','--evidence',evidence(w/'change.diff'),meta=dict(built_commit=built))
        if state(name)=='BUILT':queue('set',name,'VERIFIED','--evidence',evidence(w/('before-'+tag+'.json')))
        assert state(name)=='VERIFIED'
        advance(name,'REVIEW','Premerge groups passed on '+built+'. Independent review pending.',criteria,[w/'criteria.json',w/'change.diff',w/('before-'+tag+'.json')]+[w/r['log'] for r in before.values()],'python -IB ledger/overseer/packets/HX-MASTER/a2/checkpoint.py','Confirm exact SHA and independent acceptance before merge.',deps=[parent,'G1'],allowed=paths+[evidence(w),evidence(P)])
        return
    assert (w/'review.md').read_text(encoding='utf8').startswith('ACCEPT\nfamily=claude') and built in (w/'review.md').read_text()
    if phase=='approve':
        assert base==head
        if state(name)=='VERIFIED':queue('set',name,'REVIEWED','--evidence',evidence(w/'review.md'),meta=dict(reviewer_family='claude'))
        assert state(name)=='REVIEWED'
        advance(name,'REVIEWED','Independent ACCEPT for '+built,criteria,[w/'review.md',w/'change.diff'],'git merge --no-ff --no-edit hive/'+name+'-a1','Match both parents, then rerun all groups.',deps=[parent],allowed=paths+[evidence(w),evidence(P)])
        return
    assert phase=='close' and git('show','-s','--format=%P',head).split()==[base,built]
    assert not git('diff','--name-only',built,head,'--','scaffold','tools','os-image')
    after=checks('after',head)
    assert all(r['command']==before[k]['command'] for k,r in after.items())
    if state(name)=='REVIEWED':
        proof=json.loads(queue('protect'))
        assert proof['matched'] and proof['continuation_head']==head
        if not (w/'protected.json').exists():publish(w/'protected.json',proof)
        keys={'W24-REPLAY':['test','security','contract'],'W23-REPLAY':['test','security','contract'],'W31-FAULTS':['fallback','security','test'],'W33-IMPORT':['security','test','contract'],'W33-METER':['test','contract','security']}[name]
        record=dict(id=name,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),commit=head,built_commit=built,
            before=before,after=after,evidence={c:after[k]['log'] for c,k in zip(criteria,keys,strict=True)},
            hashes={c:after[k]['sha256'] for c,k in zip(criteria,keys,strict=True)},
            scope='Historical reconciliation and local controls only. Six queue check labels may point at different assertions within one of three test groups. No admission or activation.')
        if not (w/'integration.json').exists():publish(w/'integration.json',record)
        queue('set',name,'INTEGRATED','--evidence',evidence(w/'integration.json'))
    assert state(name) in ('DONE','INTEGRATED')
    print(queue('gatecheck',name))
    if state(name)=='INTEGRATED':queue('set',name,'DONE')
    print(queue('unblock'))
    advance(name,'DONE','Independent review and post-merge checks passed. No release claim.',criteria,[w/'integration.json',w/'protected.json',w/'review.md'],'python -IB ledger/overseer/packets/HX-MASTER/a2/checkpoint.py','Check original blockers separately from child controls.',deps=[parent])
if __name__=='__main__':change(*sys.argv[1:])
