"""Serial test, import safety and measurement child orders. No automated branch changes."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
from dispatch import dispatch,queue,BR
TASKS={
'W23-REPLAY':('W23','Reconcile W23 historical artifacts with the reviewed W31 fault tests',[
'Preserve the entire original W23 gate matrix, all 103 historical artifacts and all 35 integrations. Verify exactly two current W31 successors and the old captured byte sizes, SHA-256 hashes and Git blob IDs in the existing read-only validator.',
'Require the accepted W31-FAULTS build, diff, independent review, protection, integration and pre/post logs. Reject in-memory mutations of successors, original pins, patch, review, evidence or revision. Never execute a patch, read external files or use a dynamically supplied artifact path.',
'Run the original W23-EVIDENCE test, contract and security commands before and after merge and compare the 20 gates. The separate milestone reruns the complete 146-command regression. No change to launch, release or earlier receipts.'
],['tools/check_release_readiness.py']),
'W31-FAULTS':('W23','Source loss and inactive provider boundary checks',[
'Capture only a one-based source ordinal alongside the private failure stage. Lose source one and two separately in the real composite test. Keep the four-second bound, refuse projection and retry, verify cleanup and independent subsequent work. Do not attribute the historical W03 failure.',
'Use the isolated W18 eligibility gateway for an otherwise eligible synthetic candidate. Verify a positive policy decision at the token ceiling and the exact refusal one token over. Show no transport, dispatch or new provider registration. Preserve unregistered denial, redaction, hold, resume and D16.',
'Repeat security, contract and test groups with the original pinned Windows and nonroot WSL launchers. No real provider or billing observation, production code edits, private labels, installation or user input.'
],['scaffold/durable/test_composite_verification.py','scaffold/workspace/test_provider_settings.py']),
'W33-IMPORT':('W26','Digest-bound consent and review at the quarantine boundary',[
'Require an explicit separate import grant tied to the signed immutable archive. Refuse missing or wrong consent, incomplete or failed injection and malware checks, digest or kind substitution and revocation before staging. Never trust decisions supplied by the archive.',
'Exercise the real W26 trial with controlled scanner doubles and keep all existing signed, archive, resource, issuer and signature controls. Prove no staging or unpack on denial. Verify exactly one import on replay, revocation and teardown.',
'No external content, activation, real scanner, live author, distribution or user data claim. Keep historical W26 and W27 measurements separate and preserve the 24 signed rejection cases.'
],['scaffold/runner/skill_quarantine.py','scaffold/runner/test_skill_quarantine.py']),
'W33-METER':('W27','Validate retry copy accounting without assigning historical credit',[
'Accept only versioned two-attempt observations for the same synthetic operation and content with strictly newer generation, fresh owner and unique attempt identities. Require exactly one successful receipt. Reject replay and competing attribution.',
'Measure known zeros and nonzero copies separately from missing data. Count retry input bytes and distinguish them from distinct inputs. Keep historical totals unknown and preserve all old receipt and source pins.',
'Run contract, test and security with the original launcher. No real contribution, account, entitlement or credit. Verify new synthetic measurements independently.'
],['tools/check_contribution_scenarios.py','tools/test_contribution_scenarios.py'])}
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
        keys={'W23-REPLAY':['test','security','contract'],'W31-FAULTS':['fallback','security','test'],'W33-IMPORT':['security','test','contract'],'W33-METER':['test','contract','security']}[name]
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
