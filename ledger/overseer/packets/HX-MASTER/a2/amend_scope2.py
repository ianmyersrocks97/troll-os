"""Address the exact dad8f09 identity review without replacing the frozen first pass."""
import csv,io,re,sys,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkpoint import *
guard()
original=read(P/'scope.json')
assert sha(P/'software.csv')==original['software']['sha256']
a=P.parent/'a1'
arows={r['id']:r for r in read(a/'intake/appendix-a.json')['rows']}
brows={(r['id'],r['environment']):r for r in read(a/'intake/appendix-b.json')['rows']}
targets=read(a/'queue-in.json')['targets']
assert sha(Path(sys.argv[1]))==original['master_sha256']
lines=Path(sys.argv[1]).read_text(encoding='utf8').splitlines()
rows=list(csv.DictReader((P/'software.csv').open(encoding='utf8',newline='')))
orders=original['development']
for row in rows:
    id=row['source_ids'].split()[0]
    key=row['canonical']
    name=row['component']
    platform=row['platform']
    row['last_passing_product_integration']=row.pop('last_passing_integration')
    row.update(disposition_evidence='',origin_note='',next_action='',pin_kind='candidate metadata')
    if key.startswith('https://huggingface.co/'):
        row['canonical']='hf:'+'/'.join(key.split('/')[3:5]).casefold()
        row['origin_note']='Lookup key only. Source URLs retain exact publisher casing.'
    if id in targets:
        target=targets[id]
        receipt=R/target['receipt']
        assert sha(receipt)==target['sha256']
        rec=read(receipt)
        lane=rec['lane']
        task=orders[id]
        description='optional gap review' if lane in ('HI-07','HI-09') else 'required lane outcome'
        if id=='TGT-24':description='archive only'
        task['acceptance']='Disposition only. See software-v2.csv and '+description+' for '+lane+'.'
        packet,=[R/n for n in task['evidence'] if n.startswith('ledger/overseer/packets/'+id+'/') and n.endswith('/integration.json') and (R/n).is_file()]
        assert packet.is_file()
        data=read(packet)
        assert all(x['exit']==0 for x in data['after'].values())
        row['disposition_evidence']=packet.relative_to(R).as_posix()+' @ '+data['commit']
        row['origin_note']='Disposition '+rec['disposition']+'. '+lane+' '+orders[lane]['status']+'. Receipt hash covers checked-out bytes.'
        row['next_action']=row['platform_obligation']
        if id in ('TGT-21','TGT-22'):
            row['classification']='optional pilot'
            row['platform_obligation']='HI-08 generation outcome required. Candidate deferred. Only trial with an admitted generator and frozen independent evaluation.'
            row['next_action']='Revisit after HI-08 isolation, dependency and independent evaluation gates.'
    elif id.startswith('A1.1/'):
        row.update(work_order='P6a / P5 / W31',origin_note='Separate derived exclusion under A1.1. No additional appendix ID.',
                   next_action='Verify absence from standalone driver and distribution.')
    elif id in arows:
        r=arows[id]
        assert r['requirements'].strip()==lines[r['source_line']-1].strip()
        row['next_action']=r.get('next_action') or row['platform_obligation']
        if id.startswith('A1.'):
            row['work_order']='P6a / P5 / W31'
            if row['classification']!='excluded':
                role=r['requirements'].split('|')[1].strip()
                row['origin_note']=role+'. Master line '+str(r['source_line'])
                if id in ('A1.3','A1.5','A1.6','A1.8'):
                    row['classification']='optional pilot'
                    row['platform_obligation']={'A1.3':'Windows fallback only after measured driver gaps.',
                        'A1.5':'Browser payload optional. Verify pinned binary and isolated disposable profile.',
                        'A1.6':'Use cropped comparison only on demonstrated improvement over metadata or tile hashes.',
                        'A1.8':'Design reference only. No second runtime. Review narrowly useful modules first.'}[id]
                    row['next_action']=row['platform_obligation']
        if id=='A2.2':
            assert '1.6.0' in key and r['revision']=='1.7.0'
            row.update(canonical='pypi:langchain',source_pin='unconfirmed',status='BLOCKED intake and review',
                origin_note='1.6.0 reference and 1.7.0 observation were both below the intake age threshold when inspected. Neither admitted.')
        if id=='A3.4':
            row.update(status='PARKED OD16',classification='excluded',platform_obligation='Do not download H3. Licence unresolved.',
                next_action='Check the separately tracked stock template fallback after G1, OD4 and isolated ComfyUI approval.')
        if id=='A3.5':
            row.update(status='CAPACITY_BLOCK',next_action='Metadata only. See the replacement small-model comparison in scope-v2.json.')
        if id=='A3.6':
            assert len(r['revision'])==64
            row.update(status='DOCUMENTATION ONLY',classification='excluded',source_pin='unconfirmed',pin_kind='no admitted software',
                 origin_note='Document SHA-256 '+r['revision'],platform_obligation='Documentation only. Do not install Origin Pilot.',
                 acceptance='Document the hardware and vendor boundary. No product execution.',
                 next_action='Track QPanda3 and Qiskit Aer separately. No vendor activation.')
    else:
        r=brows[id,platform]
        row['next_action']=r['next_action']
        if row['status']=='UNRUN':row['status']='DEFERRED / UNRUN'
        if id=='B03':
            row.update(status='BLOCKED alias and licence',origin_note='Needle revision differs from cactus-compute/cactus licence source. Check cactus-needle alias.',
                       next_action='Bind the exact needle revision to its terms and resolve aliases before shadow selection.')
    if row['source_pin']=='unconfirmed':row['pin_kind']='unconfirmed'
    assert all(isinstance(v,str) and not v.startswith(('=','+','-','@','\t','\r')) for v in row.values())
assert len({(r['canonical'],r['platform']) for r in rows})==len(rows)==255
for env in original['counts']['platforms']:
    coverage={k for r in rows if r['platform']==env for k in re.findall(r'TGT-\d\d|A\d\.\d|B\d\d',r['source_ids'])}
    assert coverage==set(arows)|set(targets)|{i for i,_ in brows},env
buf=io.StringIO(newline='')
w=csv.DictWriter(buf,fieldnames=list(rows[0]))
w.writeheader();w.writerows(sorted(rows,key=lambda r:(r['canonical'],r['platform'])))
out=P/'software-v2.csv'
tmp=out.with_suffix('.tmp')
with tmp.open('xb') as f:
    f.write(buf.getvalue().encode());f.flush();os.fsync(f.fileno())
guard();os.rename(tmp,out)
original.update(software=dict(path=out.relative_to(R).as_posix(),sha256=sha(out)),prior_inventory=sha(P/'scope.json'),
    snapshot_note='Original 138-task queue at a5f4b6a. The table tracks product integration separately from disposition. W28-REC is a later child of W23.',
    work_order_source='P5 maps to G5. P6a is its software intake. W29 and W30 use the P6 order in the master. W31 through W35 are P7 master requirements outside the original queue.',
    additional_obligations={
       'A3.4 fallback':dict(work='W30',components=['ComfyUI stock Change Any Objects'],acceptance='Short original clip. Verify frame count, duration, audio preservation, outside-mask change, cancellation. No real likeness.',status='BLOCKED G1 and isolated licensed ComfyUI'),
       'A3.5 substitute comparison':dict(work='W30 / W07',components=['gpt-oss-20b','Gemma 4 12B','Gemma 4 26B-A4B','Qwen 3.5 9B','Devstral 24B','LFM2.5-8B-A1B'],acceptance='HIVE tasks, tool-call pass rate first. Freeze inputs before every arm.',status='BLOCKED G1, admission and independent cases'),
       'A3.6 simulators':dict(work='W30',components=['QPanda3','Qiskit Aer'],acceptance='Check simulated Bell-state agreement. Record unavailable backend and real hardware separately.',status='BLOCKED G1 and simulator pins'),
       'HI-08 unmatched role':dict(work='HI-08',components=['Raven Evolver'],acceptance='Reconcile authoritative upstream independently of TGT-01.',status='BLOCKED identity, no new TGT row')})
publish(P/'scope-v2.json',original)
print(len(rows),collections.Counter(r['classification'] for r in rows))
