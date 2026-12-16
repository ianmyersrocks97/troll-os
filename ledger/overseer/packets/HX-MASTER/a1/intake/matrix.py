from inventory import *
master=Path(sys.argv[1])
lines=master.read_text(encoding='utf-8-sig').splitlines()
assert lines[439].startswith('## P6.')
master_sha=sha(master.read_bytes())
prior=j(old/'intake.json')['candidates']
rehash=j(old/'intake-recheck.json')
mapping=['specter','langchain','kanana','llama','longcat','deerflow','picoclaw','layergen','openjutsu','deepseek','origin']
assert len(prior)==11 and sorted(mapping)==sorted(x['id'] for x in prior)
rows=[]
for i,k in enumerate(mapping):
 x=next(x for x in prior if x['id']==k)
 item=dict(id=k,appendix=f'A{2 if i<5 else 3}.{i+1 if i<5 else i-4}',name=x['name'],revision=x['revision'],lead=x['upstream'],source_record='ledger/overseer/packets/W28/a1/intake.json#/candidates/'+str(prior.index(x)),prior_status=x['source_status'],terms=x['notices_and_limits'],hold=x['hold'],scope=x['scope'],evidence=[],issues=[])
 if k=='deerflow':
  d=j(out/'deerflow.json')
  assert x['revision']==d['revision']
  item['evidence'].append('deerflow.json')
 else:
  for row in x['artifacts']+x['associated_material']:
   f=Path(row.get('local',row.get('path')))
   path=root/f
   assert path.is_relative_to(root/'runtime/w28-intake') and path.resolve()==path
   ok=path.is_file() and path.stat().st_size==row['bytes'] and rehash['sha256'].get(f.as_posix())==row['sha256']
   if not ok:item['issues'].append(f.as_posix())
   item['evidence'].append(dict(local=f.as_posix(),bytes=row['bytes'],expected_sha256=row['sha256'],matches_index_and_live_size=ok))
 rows.append(item)
assert sum(len(r['evidence']) for r in rows)==84
if not (out/'prior-11.json').exists():
 save('prior-11.json',dict(utc=utc(),head=head,scope='Current path and length plus prior digest cross-check only. No weight re-read or verification claim. DeerFlow fresh Git checks separately. Original file-level provenance, limits and verification are immutable references.',sha256={p:sha((old/p).read_bytes()) for p in ('intake.json','intake-recheck.json','advisories.json','static-review.json','hi-locks.json')},rows=rows))
print('prior issues',sum(len(x['issues']) for x in rows))
if not (out/'limited-local.json').is_file():sys.exit()
local=j(out/'limited-local.json')
caps=j(out/'metadata-caps.json')
def source(k):
 if not (out/(k+'.json')).is_file():return dict(id=k,revision=None,evidence=None,reason='No successful metadata run available')
 path=next(p for p in [out/(k+'-more.json'),out/(k+'-tree.json'),out/(k+'.json')] if p.is_file())
 x=j(path)
 return dict(id=k,revision=x['revision'],version=x.get('version') or x.get('package',{}).get('version'),evidence=path.name,terms=x['terms'],alias_repo=x.get('alias_repo'),alias_revision=x.get('alias_revision'),review='review.json#/'+k,issue=x.get('error'),discovery='METADATA_ONLY' if x['revision'] else 'unresolved')
def stages():
 return dict(verified_download='NOT_RUN',installation='NOT_RUN',adapter='NOT_RUN',benchmark='NOT_RUN',admission='WITHHELD',redistribution='WITHHELD',verified_run=None,installed_bytes=None)
def links(s):return [dict(name=n,url=u) for n,u in re.findall(r'\[([^\]]+)\]\((https://[^)]+)\)',s)]
keys=[['cua'],['atspi','portal'],['flaui'],['sherpa','silero'],['playwright'],['opencv'],['obs'],['ufo'],['screenpipe']]
aa=[]
for i,s in enumerate(lines[514:553],515):
 if not s.startswith('| ') or 'https://' not in s:continue
 n=len(aa)
 row=dict(source_line=i,upstreams=links(s),requirements=s,**stages())
 if n<9:
  row.update(id='A1.'+str(n+1),phase='P6a',local=[{'alias':k,'matches':len(local['hits'][k]),'evidence':'limited-local.json#/hits/'+k} for k in keys[n]],metadata=[source(k) for k in keys[n]],next_action='Excluded. No recording or bundling.' if n==8 else 'Design reference only.' if n==7 else 'Resolve exact subtree, dependency and asset terms, age, pins and isolated profile before G1-gated execution.')
 else:
  z=rows[n-9]
  row.update(id=z['appendix'],phase='P6b' if n<14 else 'P6c',work='W29' if n<14 else 'W30',prior_record='prior-11.json#/rows/'+str(n-9),id_in_intake=z['id'],revision=z['revision'],historical=z['prior_status'],next_action=z['hold'],verified_download='PRIOR_RECEIPT_ONLY' if z['prior_status']=='VERIFIED_DOWNLOAD' else 'NOT_RUN')
  if z['id']=='kanana':row['paired_metadata']=source('lfm')
  if z['id']=='deepseek':row.update(blocker='CAPACITY_BLOCK',next_action='Metadata only. No shards or cloud fallback.')
  if z['id']=='deerflow':row.update(blocker='blocked on isolation',source_reuse='deerflow.json')
  if z['id']=='openjutsu':row.update(blocker='OD16 licence hold. No H3 download.')
 if n==2:row['host_dependencies']='native-host.json'
 aa.append(row)
assert len(aa)==20
bb=[]
for i,s in enumerate(lines[553:611],554):
 if s.startswith('**'):group=s.strip('*')
 m=re.match(r'^(\d+)\. ',s)
 if not m:continue
 n=int(m[1]);k='B%02d'%n
 link=links(s)[0]
 info=source(k) if k in caps['targets'] else None
 for env in ('Windows host','Fedora bootc','Debian live-build'):
  host=env=='Windows host'
  checked=host and k in local['hits']
  action='Resolve identity and terms before any substitution.' if n in (32,33) else 'Keep excluded from default automation.' if 25<=n<=28 else 'After G1, check isolation, dependency pins, terms, incumbent gap and approval before a reversible trial.' if n<=4 else 'Require isolated geometry/physics profile, frozen inputs and resource review.' if 29<=n<=31 else 'Defer until documented need.'
  if not host and n<=4:action='Check guest-specific offline package and adapter evidence when guest is available. No image inclusion.'
  bb.append(dict(id=k,environment=env,group=group,source_line=i,identity=link['name'],lead=link['url'],requirements=s[m.end():],version=None,status='unknown',source_metadata=info,evidence=('limited-local.json#/hits/'+k) if checked else None,reason='Scoped host search only. No matching independent HIVE run established.' if checked else 'No environment-specific discovery performed.',next_action=action,**stages()))
assert len(bb)==114 and len(set((r['id'],r['environment']) for r in bb))==114
for name,data in [('appendix-a',aa),('appendix-b',bb)]:
 save(name+'.json',dict(utc=utc(),head=head,master_sha256=master_sha,scope='Evidence only. Unspecified local installation, adapter mapping, last passing run, release and integrity remain unknown. A source pin is independent of environment version. No trial or release admission. No payload requested, no rollback required.',rows=data))
print('A',len(aa),'B',len(bb))

