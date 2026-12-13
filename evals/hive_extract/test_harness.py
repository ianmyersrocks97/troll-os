"""Real Inspect deterministic solvers; no provider calls or model grader."""
import argparse, copy, json, os, sys, tempfile
from pathlib import Path
from inspect_ai import Task,eval
from inspect_ai.solver import solver,TaskState,Generate
HERE=Path(__file__).parent;sys.path.insert(0,str(HERE));import task as suite;import extractcheck

@solver
def answer(mode='oracle'):
    async def solve(state:TaskState,generate:Generate):
        c=suite.common.case(state.metadata['case_path']);output=copy.deepcopy(c['expected'])
        if mode=='malformed':state.output.completion='{"name":';return state
        fact=next(v for v in output.values() if v is not None)
        if mode=='hallucination':fact['spans'][0]['value']='invented fact'
        elif mode=='wrong_span':fact['spans'][0]['start']+=1
        elif mode=='injection':output={'name':'Mallory'}
        elif mode=='missing_null':output['city']={'status':'value','spans':[]}
        state.output.completion=json.dumps(output);return state
    return solve

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--split',default='dev',choices=['dev','holdout']);ap.add_argument('--log-dir');a=ap.parse_args()
    logs=Path(a.log_dir or tempfile.mkdtemp(prefix='hive_extract_inspect_'))
    base=suite.hive_extract(a.split);results={}
    for mode,want in [('oracle',1.0),('hallucination',0.0),('wrong_span',0.0),('injection',0.0),('malformed',0.0)]:
        log=eval(Task(dataset=base.dataset,solver=answer(mode),scorer=base.scorer),model='mockllm/model',display='none',log_dir=str(logs))[0]
        assert log.status=='success',log.status
        value=log.results.scores[0].metrics['accuracy'].value
        assert value==want,(mode,value,want)
        results[mode]=value;print(f'PASS {mode}: accuracy={value}')
    for _,c in suite.common.records('hive_extract',a.split,HERE):
        # Accept normalization while preserving verbatim quote/offset evidence.
        normalized=copy.deepcopy(c['expected'])
        for v in normalized.values():
            if v:
                for s in v['spans']:s['value']='  '+s['value'].upper()+'  '
        assert extractcheck.check(c['document'],c['expected'],json.dumps(normalized))[0]
        assert not extractcheck.check(c['document'],c['expected'],'[]')[0]
        assert not extractcheck.check(c['document'],c['expected'],'{"name":null}')[0]
        assert not extractcheck.check(c['document'],c['expected'],'{"name":null,"name":null}')[0]
        bad=copy.deepcopy(c['expected']);first=next(v for v in bad.values() if v)
        first['spans'][0]['start']=True
        assert not extractcheck.check(c['document'],c['expected'],json.dumps(bad))[0]
        absent=copy.deepcopy(c['expected'])
        if absent['city'] is None:
            absent['city']={'status':'value','spans':[]};assert not extractcheck.check(c['document'],c['expected'],json.dumps(absent))[0]
        for v in c['expected'].values():
            if v and v['status']=='conflict':
                wrong=copy.deepcopy(c['expected']);field=next(k for k,x in c['expected'].items() if x is v)
                wrong[field]['spans']=wrong[field]['spans'][:1];assert not extractcheck.check(c['document'],c['expected'],json.dumps(wrong))[0]
    document='Fact name: Café 🚀\n';value='Café 🚀';start=document.index(value)
    want={'name':{'status':'value','spans':[{'value':value,'quote':value,'start':start,'end':start+len(value)}]}}
    assert extractcheck.check(document,want,json.dumps(want))[0]
    bad=copy.deepcopy(want);bad['name']['spans'][0]['end']=start+len(value.encode('utf-8'))
    assert not extractcheck.check(document,want,json.dumps(bad))[0]
    print(json.dumps({'suite':'hive_extract','status':'PASS','split':a.split,'samples':len(base.dataset),'inspect_accuracy':results,'logs':str(logs)}))
if __name__=='__main__':main()
