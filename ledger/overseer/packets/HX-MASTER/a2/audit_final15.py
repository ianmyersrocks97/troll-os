"""Match final proofs to the fixed revision. Do not execute recorded commands."""
from pathlib import Path
import sys,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from foundation_final import *
import saved_final
def baseline():
    safe()
    old=read(P/'final-milestone.json')
    red=read(P/'final-audit.json')
    second=read(P/'combined-audit.json')
    assert second['counts']['pass_count']==143 and {tuple(r['refs'][0]) for r in second['failed']}=={('W24-STAGE',g) for g in ('test','security','contract')}
    now=read(P/'verified-audit.json')
    mapping=read(P/'verified-audit-interpreters.json')
    assert old['counts']['pass_count']==146
    assert red['counts']['pass_count']==143 and {tuple(r['refs'][0]) for r in red['failed']}=={('W23-EVIDENCE',g) for g in ('test','security','contract')}
    assert mapping['head']==REV and mapping['counts']==now['counts']==dict(expected=146,references=165,captured=146,pass_count=146,failed=0,unrun=0,excluded_interpreter_attempts=0)
    assert len(mapping['crosswalk'])==len(set(r['excluded'] for r in mapping['crosswalk']))==80
    assert not any(row['exit'] for row in mapping['crosswalk'])
    def keyed(data):
        groups={tuple(g[-1]['command']):g[-1] for g in data['runs']}
        assert len(groups)==len(data['runs'])==146
        return groups
    orig,bad,staged,good=map(keyed,(old,red,second,now))
    assert orig.keys()==bad.keys()==staged.keys()==good.keys()
    stage=read(P/'subjects-b.json')['stage']
    assert stage['files']==89
    aliases=[]
    raw=(P/'verified.jsonl').read_bytes().splitlines()
    assert len(raw)==146
    duration=0
    linux=[]
    for n,line in enumerate(raw,1):
        item=json.loads(line)
        log=base64.b64decode(item.pop('log'),validate=True)
        cmd=tuple(item['command'])
        assert digest(log)==item['sha256'] and item['revision']==REV and item['exit']==0
        assert good[cmd]==dict(item,pointer='verified.jsonl#L'+str(n))
        duration+=item['seconds']
        legacy=[r for r in item['refs'] if r[0] not in ('W23-REPLAY','W24-REPLAY')]
        assert legacy==orig[cmd]['refs']==bad[cmd]['refs']
        for role,group in item['refs']:
            if role=='W23-REPLAY':
                assert ['W23-EVIDENCE',group] in legacy and cmd[-2:]==('tools/check_release_readiness.py',group)
                assert bad[cmd]['exit']==1 and b'PASS' in log
                aliases.append((role,group))
            if role=='W24-REPLAY':
                assert ['W24-STAGE',group] in legacy and cmd[-2:]==('tools/check_staged_release.py',group)
                assert staged[cmd]['exit']==1 and b'PASS offline rehearsal only | W24 WITHHELD' in log
                aliases.append((role,group))
        if ['W14-DUAL','security'] in legacy or ['W14-DUAL','test'] in legacy:
            events=list(map(json.loads,log.splitlines()))
            assert events[0]==stage and events[-1]==dict(test='finished',private_lab_removed=True)
            checks={x['test'] for x in events}
            assert {'refusals','failed_initialization'}<=checks
            if ['W14-DUAL','test'] in legacy:
                assert {'checkpoint_restart','edited_reopen','checklist','corrupt_edit_refused','cancel','tampered_operator_refused'}<=checks
            linux.append(sorted(checks))
    assert len(linux)==2 and sorted(aliases)==[(k,g) for k in ('W23-REPLAY','W24-REPLAY') for g in ('contract','security','test')]
    return dict(raw=info(P/'verified.jsonl'),original_references=sum(len(r['refs']) for r in orig.values()),
                counts=now['counts'],corrected_interpreters=80,historical_w23_failures=3,historical_w24_failures=3,additional_references=aliases,
                stage=stage,linux_checks=linux,sum_command_seconds=round(duration,3))
def supplemental():
    safe()
    proof=saved_final.inspect()
    assert proof==dict(read(P/'saved-before15.json'),revision=REV)
    reopen=read(P/'delivery-after-d.json')
    assert reopen['head']==REV and reopen['source']==sha(R/'scaffold/workspace/genie.py')
    earlier=read(P/'delivery-after-c.json')
    def calls(record):
        assert len(record['calls'])==7 and all(x['exit']==0 for x in record['calls'])
        return [(r['args'],r['stdout_sha256']) for r in record['calls']]
    assert calls(reopen)==calls(earlier)
    assert [x[0] for x in calls(reopen)]==[['notes','status'],['notes','restart']]+[['notes','open',jid] for jid in proof['deliveries']]
    results={}
    def once(key,name,expect):
        row=read(P/(name+'.json'))
        if key=='box':
            assert len(row)==6 and all(v==row['test'] for v in row.values())
            row=row['test']
        cmd=row['command']
        assert Path(cmd[0])==PY and cmd[1:]==expect and row['revision']==REV and row['branch']==BR
        log=P/(name+'.log')
        assert not row['exit'] and row['log']==log.name and row['sha256']==sha(log)
        results[key]=dict(log=info(log),record=info(P/(name+'.json')),seconds=row['seconds'])
        return log.read_bytes().decode('utf8',errors='replace')
    file=once('box','box-after-d',['-IB','tools/test_windows_isolation.py'])
    assert file.strip().endswith('OK')
    marker='{"attempt":'
    trials=[json.loads(line[line.index(marker):]) for line in file.splitlines() if marker in line]
    assert [r['attempt'] for r in trials]==[1,2]
    for trial in trials:
        r=trial['result']
        assert r['disposable_removed'] and r['profile_delete_hresult']==0
        assert r['input']=='read' and r['outside_write']==r['outside_read']=='denied'
        assert r['received_probe_connections']==0 and r['parent_connections']==2 and r['probe']['exit'] in (15,23,39)
        assert all(r[k]['appcontainer'] and r[k]['capabilities']==0 for k in ['cancel','probe'])
        assert r['cancel']['observed_reads']>=10000 and r['cancel']['cancel_ms']<2500
    assert 'Evidence replay only.' in once('guest','after-d-guest',['-IB','ledger/overseer/packets/W14-GUEST/a1/replay.py'])
    assert '25 file and five system DB hashes match' in once('saved','after-d-saved',['-IB',(P/'delivery.py').relative_to(R).as_posix(),'after-d'])
    for role,task in [('desk','W28'),('notes','W28-NOTES'),('recovery','W28-REC'),('dashboard','W32-UI')]:
        prior=read(L/'packets'/task/'a1/integration.json')['after']
        for group in (prior if role=='dashboard' else ('test','security','contract')):
            key=role+'-'+group
            text=once(key,'after-d-'+key,prior[group]['command'][1:])
            assert 'PASS '+group in text or group+' passed in' in text
            if key=='dashboard-test':assert 'Verified 80 24 keyboard pages' in text and 'Verified 62 20 keyboard pages' in text
            if key=='dashboard-no_duplicate_receipts':assert '2 rankings / 1 result / 1 acceptance' in text
    assert len(results)==18
    return dict(calls=7,unchanged_saved_jobs=5,unchanged_saved_files=25,citations=18,disposable_box_trials=2,
                evidence=results,sum_command_seconds=round(sum(v['seconds'] for v in results.values()),3))
def audit():
    return dict(tested=REV,base=foundation(),baseline=baseline(),supplemental=supplemental())
if __name__=='__main__':
    report=audit()
    print('PASS',report['tested'],report['baseline']['counts'],len(report['supplemental']['evidence']))
