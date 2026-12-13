"""S0-08 fault tests in NEW controlled Git repositories; no owner repo writes."""
import ctypes,datetime as dt,importlib.util,json,os,pathlib,subprocess,sys,tempfile,time,unittest
import yaml
from unittest import mock
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scaffold/runner'));import run_workorder as runner
from smoke_contract import requested_lines

FAKE=r'''import json,pathlib,re,subprocess,sys,time,os
mode=sys.argv[1];prompt=sys.stdin.read();root=pathlib.Path.cwd()
if mode=='builder':(root/'scratch.txt').write_text('base\nsmoke\n')
elif mode=='quota':print(json.dumps({'error':'rate_limit_exceeded'}),flush=True);time.sleep(30)
elif mode=='tree':
 child_code='import os,pathlib,sys,time;pathlib.Path(sys.argv[1]).write_text(str(os.getpid()));time.sleep(60)'
 child=subprocess.Popen([sys.executable,'-c',child_code,sys.argv[2]]);time.sleep(60)
elif mode in ('verdict','stale'):
 contract=json.loads(re.findall(r'\{"work_id":.*?\}',prompt)[-1]);contract['evidence']=['scratch.txt read and expected smoke line checked'];p=root/'.hive'/(contract['work_id']+'.verdict.json');p.write_text(json.dumps(contract))
 if mode=='stale':os.utime(p,(1,1))
print(json.dumps({'type':'test_only','mode':mode}))
'''

class RunnerTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  base=ROOT/'evidence/s0-08-builder/tests';base.mkdir(parents=True,exist_ok=True)
  cls.base=pathlib.Path(tempfile.mkdtemp(prefix='run-',dir=base));cls.repo=cls.base/'main';cls.repo.mkdir();cls.fake=cls.base/'fake.py';cls.fake.write_text(FAKE)
  env=os.environ.copy();env.update(GIT_AUTHOR_NAME='Hive AI Overseer',GIT_AUTHOR_EMAIL='overseer@hive-ai.local',GIT_COMMITTER_NAME='Hive AI Overseer',GIT_COMMITTER_EMAIL='overseer@hive-ai.local')
  for args in (['init','--initial-branch=main'],['add','scratch.txt'],['commit','--no-verify','-m','controlled runner test baseline']):
   if args[0]=='add':(cls.repo/'scratch.txt').write_text('base\n')
   p=subprocess.run(['git','-c','core.hooksPath=NUL','-C',str(cls.repo),*args],env=env,capture_output=True,text=True);assert p.returncode==0,p.stderr
  cls.before=runner.snapshot(cls.repo)
 @classmethod
 def tearDownClass(cls):assert runner.snapshot(cls.repo)==cls.before
 def config(self,mode):
  p=self.base/(self.id().split('.')[-1]+'.yaml')
  cfg={'executors':{'b':{'family':'anthropic','class':'A','stdin':True,'test_only':True,'cmd':[sys.executable,str(self.fake),'builder']},'v':{'family':'openai','class':'A','stdin':True,'test_only':True,'cmd':[sys.executable,str(self.fake),mode]}},'lanes':{'BUILD':{'builder':'b','verifier':'v'}},'limits':{'wall_clock_max_min':1}}
  p.write_text(yaml.safe_dump(cfg));return p
 def order(self):
  p=self.base/(self.id().split('.')[-1]+'.md');p.write_text('work_id: HX-TEST-'+self.id().split('.')[-1].upper().replace('_','-')+'\nAdd smoke line.\n');return p
 def run_mode(self,mode,**kw):return runner.run_order(self.repo,self.order(),lanes=self.config(mode),receipts=self.base/'receipts',allow_test=True,**kw)
 def test_dry_run_no_effects(self):
  wo=self.order();cfg=self.config('verdict');before=runner.git(self.repo,'worktree','list','--porcelain');dirs=sorted(str(p) for p in self.base.rglob('*'))
  result=runner.run_order(self.repo,wo,lanes=cfg,receipts=self.base/'dry-receipts',dry_run=True,allow_test=True)
  self.assertEqual(result['status'],'NOT_RUN');self.assertEqual(before,runner.git(self.repo,'worktree','list','--porcelain'));self.assertEqual(dirs,sorted(str(p) for p in self.base.rglob('*')))
 def test_private_snapshot_never_reads_private_content(self):
  repo=self.base/'private-fixture';repo.mkdir();(repo/'memory').mkdir();(repo/'memory/agent.md').write_text('private fixture canary');(repo/'public.txt').write_text('public')
  def fake_git(_repo,*args):
   return 'memory/agent.md\0public.txt\0' if args[0]=='ls-files' else 'fixture-head' if args[0]=='rev-parse' else '?? memory/agent.md\n?? public.txt\n'
  original=runner.digest;read=[]
  def guarded(path):
   self.assertNotIn('memory',path.parts);read.append(path.name);return original(path)
  with mock.patch.object(runner,'git',side_effect=fake_git),mock.patch.object(runner,'digest',side_effect=guarded):result=runner.snapshot(repo)
  self.assertEqual(read,['public.txt']);self.assertIn('memory/agent.md',result['protected_paths_not_read'])
 def test_git_environment_cannot_redirect_repo(self):
  with mock.patch.dict(os.environ,{'GIT_DIR':'D:/.git','GIT_WORK_TREE':'D:/','GIT_INDEX_FILE':str(self.base/'redirected-index')}):
   self.assertEqual(runner.git(self.repo,'rev-parse','HEAD').strip(),self.before['head'])
   env=runner.child_env('HX-TEST','BUILD','test');self.assertFalse(any(k.startswith('GIT_') for k in env))
 def test_parent_repository_fallback_refused(self):
  child=self.repo/'not-a-repo';child.mkdir()
  try:
   with self.assertRaisesRegex(ValueError,'own .git'):runner.run_order(child,self.order(),dry_run=True)
  finally:child.rmdir()
 def test_reparse_target_is_not_hashed(self):
  repo=self.base/'junction-fixture';repo.mkdir();outside=self.base/'junction-target';outside.mkdir();(outside/'data.txt').write_text('target must not be read')
  linked=repo/'linked'
  if os.name=='nt':
   p=subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(linked),str(outside)],capture_output=True)
   self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace'))
  else:
   linked.symlink_to(outside,target_is_directory=True)
   self.assertTrue(linked.is_symlink())
  name='linked/data.txt'
  self.assertIn('target never followed',runner.protected_path(repo,name))
  # Supply a tracked nested path even if Git would omit the link's contents.
  with mock.patch.object(runner,'git',side_effect=[name+'\0','fixture-head','']),mock.patch.object(runner,'digest') as digest:
   result=runner.snapshot(repo)
  digest.assert_not_called()
  self.assertIn(name,result['protected_paths_not_read'])
  self.assertNotIn(name,result['files'])
 def test_exit_zero_without_verdict_fails(self):
  r=self.run_mode('none');self.assertEqual(r['status'],'FAIL');self.assertIn('missing',r['status_reason']);self.assertTrue(all(s['exit_code']==0 for s in r['steps']))
 def test_fresh_explicit_verdict_passes(self):self.assertEqual(self.run_mode('verdict')['status'],'PASS')
 def test_launch_exception_preserved(self):
  with mock.patch.object(runner,'owned_run',side_effect=OSError('synthetic launch failure')):
   r=self.run_mode('none')
  self.assertEqual(r['status'],'FAIL')
  self.assertTrue(pathlib.Path(r['worktree']).is_dir())
  self.assertEqual(r['main_preservation'],{'status':'PASS','before':self.before,'after':self.before})
  self.assertEqual(json.loads((self.base/'receipts'/f"{r['work_id']}-{r['run_id']}.json").read_text()),r)
 def test_stale_verdict_rejected(self):self.assertEqual(self.run_mode('stale')['status'],'FAIL')
 def test_git_timeout_after_worktree_add(self):
  git=runner.git
  def timeout(repo,*args):
   result=git(repo,*args)
   if args[:2]==('worktree','add'):raise subprocess.TimeoutExpired('git',30)
   return result
  with mock.patch.object(runner,'git',side_effect=timeout),mock.patch.object(runner,'owned_run') as child:
   result=self.run_mode('none')
  child.assert_not_called()
  self.assertEqual(result['status'],'FAIL')
  self.assertEqual(result['errors'],[{'stage':'execution','error':'TimeoutExpired'}])
  self.assertTrue(pathlib.Path(result['worktree']).is_dir())
  self.assertEqual(result['main_preservation']['status'],'PASS')
 def test_snapshots_fail_closed(self):
  with mock.patch.object(runner,'snapshot',side_effect=OSError()),mock.patch.object(runner,'owned_run') as child:
   missing=self.run_mode('verdict')
  child.assert_not_called()
  self.assertFalse(pathlib.Path(missing['worktree']).exists())
  with mock.patch.object(runner,'snapshot',side_effect=[self.before,subprocess.TimeoutExpired('git',30)]):
   lost=self.run_mode('verdict')
  for record,stage in ((missing,'snapshot_before'),(lost,'snapshot_after')):
   self.assertEqual(record['status'],'FAIL')
   self.assertEqual(record['errors'][0]['stage'],stage)
   self.assertEqual(record['main_preservation']['status'],'BLOCKED')
   self.assertIsNone(record['main_preservation']['after'])
  self.assertTrue(pathlib.Path(lost['worktree']).is_dir())
  self.assertEqual(lost['main_preservation']['before'],self.before)
 def test_owner_drift_after_exception_is_reported(self):
  changed=dict(self.before,status=' M scratch.txt\n')
  with (mock.patch.object(runner,'snapshot',side_effect=[self.before,changed]),
        mock.patch.object(runner,'owned_run',side_effect=OSError('sensitive fixture string'))):
   result=self.run_mode('none')
  self.assertEqual(result['main_preservation'],{'status':'FAIL','before':self.before,'after':changed})
  self.assertEqual(result['status'],'FAIL')
  self.assertNotIn('sensitive fixture string',json.dumps(result))
 def test_collision_preserves_receipt_and_counts_once(self):
  out=self.base/'collision'
  wo=self.order();cfg=self.config('verdict');wid=runner.work_id_of(wo)
  real_dump=runner.dump
  def collide(path,record):
   if path.parent==out:real_dump(path,{'fixture':'existing receipt'})
   real_dump(path,record)
  with mock.patch.object(runner,'dump',side_effect=collide):
   r=runner.run_order(self.repo,wo,lanes=cfg,receipts=out,allow_test=True,queue_night='night')
  self.assertEqual(r['status'],'FAIL')
  self.assertEqual(r['errors'],[{'stage':'receipt','error':'FileExistsError'}])
  name=f"{wid}-{r['run_id']}.json"
  self.assertEqual(json.loads((out/name).read_text()),{'fixture':'existing receipt'})
  self.assertEqual(json.loads((out/'recovered'/name).read_text()),r)
  self.assertEqual(runner.attempt_count(out,wid),1)
  self.assertEqual(runner.queue_progress(out,'night'),([runner.queue_event(r)],1))
 def test_permanent_write_loss_after_start_blocks_replay(self):
  out=self.base/'unwritable';wo=self.order();cfg=self.config('verdict')
  original=runner.dump
  def fail_after_start(path,record):
   if 'attempts' not in path.parts:raise OSError('disk full')
   original(path,record)
  def run(p):return runner.run_order(self.repo,p,lanes=cfg,receipts=out,allow_test=True,queue_night='night')
  with mock.patch.object(runner,'dump',side_effect=fail_after_start):
   result=runner.nightly([wo,wo],run,clock=lambda:dt.datetime(2026,12,12,23,30),idle=lambda:600)
  self.assertEqual(result['status'],'BLOCKED')
  self.assertEqual(result['stop_reason'],'ATTEMPT_WRITE_ERROR')
  self.assertEqual(len(result['orders']),1)
  events,_=runner.queue_progress(out,'night')
  self.assertEqual([e['status_reason'] for e in events],['INCOMPLETE_ATTEMPT'])
  self.assertFalse(runner.queue_eligible(wo,events))
  self.assertEqual(runner.attempt_count(out,runner.work_id_of(wo)),1)
 def test_queue_restart_recovers_progress_and_caps_attempts(self):
  base=self.base/'queue-restart';queue=base/'workorders/queue';queue.mkdir(parents=True)
  p=queue/'test.md';out=base/'log';cfg=self.config('none');wid='HX-QUEUE-RESTART'
  p.write_text(f"work_id: {wid}\neligible: true\nrepo: {self.repo}\nbase_commit: {self.before['head']}\nlane: BUILD\n")
  config=yaml.safe_load(cfg.read_text())
  for ex in config['executors'].values():
   ex.pop('test_only');ex['sha256']=runner.digest(ex['cmd'][0])
  cfg.write_text(yaml.safe_dump(config))
  real_dump=runner.dump;real_nightly=runner.nightly
  def fail_progress(path,value):
   if path.parent.name=='queue-progress':raise OSError('synthetic progress failure')
   real_dump(path,value)
  def synthetic_night(*args,**kw):return real_nightly(*args,idle=lambda:600,**kw)
  argv=['run_workorder.py','--queue',str(queue),'--receipts',str(out),'--lanes',str(cfg)]
  with (mock.patch.object(sys,'argv',argv),mock.patch.object(runner,'ROOT',base),
        mock.patch.object(runner,'nightly',side_effect=synthetic_night),
        mock.patch.object(runner,'night_guard',return_value=None),
        mock.patch.object(runner,'night_key',return_value='night'),
        mock.patch.object(runner,'owned_run',side_effect=OSError()) as child):
   with mock.patch.object(runner,'dump',side_effect=fail_progress),mock.patch('builtins.print') as printed:
    self.assertEqual(runner.main(),2)
    summary=json.loads(printed.call_args.args[0])
    self.assertEqual((summary['stop_reason'],summary['ran']),('ATTEMPT_WRITE_ERROR',1))
   self.assertEqual(runner.queue_progress(out,'night')[1],1)
   self.assertEqual(runner.main(),0)
   self.assertEqual(runner.main(),0)
   self.assertEqual(child.call_count,2)
  events,count=runner.queue_progress(out,'night')
  self.assertEqual(count,2)
  self.assertEqual(len(events),2)
  self.assertEqual(runner.attempt_count(out,wid),2)
  self.assertFalse(runner.queue_eligible(p,events))
  self.assertEqual(json.loads((out/'night-stops/night.json').read_text())['stop_reason'],'TWO_CONSECUTIVE_FAILS')
 def test_queue_stale_head_refused_before_launch(self):
  with mock.patch.object(runner,'owned_run') as child:
   result=self.run_mode('none',queue_night='night',expected_head='0'*40)
  child.assert_not_called()
  self.assertEqual(result['status'],'BLOCKED')
  self.assertFalse(pathlib.Path(result['worktree']).exists())
  self.assertEqual(result['main_preservation']['status'],'PASS')
 def test_interrupt_records_attempt_then_propagates(self):
  wo=self.order()
  with mock.patch.object(runner,'owned_run',side_effect=KeyboardInterrupt()):
   with self.assertRaises(KeyboardInterrupt):
    self.run_mode('none',queue_night='interrupt')
  out=self.base/'receipts'
  receipt,=out.glob(runner.work_id_of(wo)+'-*.json')
  result=json.loads(receipt.read_text())
  self.assertEqual(result['status'],'FAIL')
  self.assertEqual(result['main_preservation']['status'],'PASS')
  self.assertTrue(pathlib.Path(result['worktree']).is_dir())
  self.assertIn(runner.queue_event(result),runner.queue_progress(out,'interrupt')[0])
 def test_unwritable_start_prevents_worktree_and_launch(self):
  before=runner.git(self.repo,'worktree','list','--porcelain')
  with mock.patch.object(runner,'dump',side_effect=OSError()),mock.patch.object(runner,'owned_run') as child:
   with self.assertRaises(OSError):self.run_mode('none')
  child.assert_not_called()
  self.assertEqual(before,runner.git(self.repo,'worktree','list','--porcelain'))
 def test_pass_survives_progress_loss(self):
  out=self.base/'pass-restart';wo=self.order();cfg=self.config('verdict')
  original=runner.dump
  def fail_progress(path,value):
   if path.parent.name=='queue-progress':raise OSError()
   original(path,value)
  with mock.patch.object(runner,'dump',side_effect=fail_progress):
   with self.assertRaises(runner.AttemptWriteError) as ctx:
    runner.run_order(self.repo,wo,lanes=cfg,receipts=out,allow_test=True,queue_night='night')
  events,failures=runner.queue_progress(out,'night')
  self.assertEqual(events,[runner.queue_event(ctx.exception.record)])
  self.assertEqual(events[0]['status'],'PASS')
  self.assertEqual(failures,0)
  self.assertFalse(runner.queue_eligible(wo,events))
 def test_same_family_rejected(self):
  cfg=self.config('verdict');v=yaml.safe_load(cfg.read_text());v['executors']['v']['family']='anthropic';cfg.write_text(yaml.safe_dump(v))
  with self.assertRaises(ValueError):runner.run_order(self.repo,self.order(),lanes=cfg,receipts=self.base/'receipts',allow_test=True)
 def test_path_traversal_ids_rejected(self):
  for wid in ('../x','HX-A/../../x','HX-A\\x','HX-A:evil','x','HX-..'):
   with self.assertRaises(ValueError):runner.safe_id(wid)
 def test_wrong_verdict_run_id_rejected(self):
  p=self.base/'wrong-verdict.json';p.write_text(json.dumps({'work_id':'HX-X','run_id':'old','status':'PASS','evidence':['x']}));self.assertEqual(runner.validate_verdict(p,'HX-X','fresh',0)[0],'FAIL')
 def test_quota_child_stops(self):
  r=self.run_mode('quota',seconds=8);self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r['status_reason'],'QUOTA');self.assertLess(r['steps'][-1]['elapsed_seconds'],7)
 def test_owned_grandchild_timeout(self):
  pidfile=self.base/'grandchild.pid';r=runner.owned_run([sys.executable,str(self.fake),'tree',str(pidfile)],str(self.base),os.environ.copy(),'prompt',self.base/'tree.out',self.base/'tree.err',2)
  self.assertEqual(r['stop_reason'],'TIME_LIMIT');pid=int(pidfile.read_text())
  self.assertGreater(pid,0)
  if os.name=='nt':
   k=ctypes.WinDLL('kernel32',use_last_error=True);k.OpenProcess.restype=ctypes.c_void_p;k.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong];k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong];k.CloseHandle.argtypes=[ctypes.c_void_p]
   handle=k.OpenProcess(0x100000,False,pid)
   if handle:
    try:self.assertEqual(k.WaitForSingleObject(handle,2000),0)
    finally:k.CloseHandle(handle)
   else:self.assertEqual(ctypes.get_last_error(),87,'expected an expired process ID')
  else:
   # Linux pidfds signal exit even while an orphan awaits reaping by PID 1.
   import select
   try:fd=os.pidfd_open(pid)
   except ProcessLookupError:return  # already reaped
   try:
    poller=select.poll()
    poller.register(fd,select.POLLIN)
    events=poller.poll(2000)
    self.assertTrue(events and events[0][1] & select.POLLIN,'grandchild did not exit')
   finally:os.close(fd)
 def test_api_provider_environment_removed(self):
  old=os.environ.copy()
  try:
   os.environ.update(OPENAI_API_KEY='fake',ANTHROPIC_AUTH_TOKEN='fake',AWS_ACCESS_KEY_ID='fake',HIVE_HOLDOUT_DIR='private',CLAUDE_CODE_USE_BEDROCK='1')
   env=runner.child_env('HX-TEST','BUILD','run');self.assertFalse(any(k in env for k in ('OPENAI_API_KEY','ANTHROPIC_AUTH_TOKEN','AWS_ACCESS_KEY_ID','HIVE_HOLDOUT_DIR','CLAUDE_CODE_USE_BEDROCK')));self.assertIn('hive.run_id=run',env['OTEL_RESOURCE_ATTRIBUTES'])
  finally:os.environ.clear();os.environ.update(old)
 def policy(self,outputs,clock=lambda:dt.datetime(2026,12,12,23,30),idle=lambda:600):
  def run(_):return outputs.pop(0)
  return runner.nightly(list(range(4)),run,clock,idle)
 def test_night_quota_stops(self):
  r=self.policy([{'status':'BLOCKED','status_reason':'QUOTA'}]);self.assertEqual(r['stop_reason'],'QUOTA');self.assertEqual(len(r['orders']),1)
 def test_night_two_failures_stop(self):
  r=self.policy([{'status':'FAIL'},{'status':'FAIL'}]);self.assertEqual(r['stop_reason'],'TWO_CONSECUTIVE_FAILS');self.assertEqual(len(r['orders']),2)
 def test_window_end_stops(self):self.assertEqual(self.policy([],clock=lambda:dt.datetime(2026,12,13,7,0))['stop_reason'],'END_WINDOW')
 def test_window_crosses_end_during_run(self):
  times=iter([dt.datetime(2026,12,13,6,59),dt.datetime(2026,12,13,7,0)])
  self.assertEqual(self.policy([{'status':'PASS'}],clock=lambda:next(times))['stop_reason'],'END_WINDOW')
 def test_recent_user_activity_pauses(self):self.assertEqual(self.policy([],idle=lambda:299)['stop_reason'],'PAUSED_USER_ACTIVITY')
 def test_failures_reset_after_pass(self):
  r=self.policy([{'status':'FAIL'},{'status':'PASS'},{'status':'FAIL'},{'status':'FAIL'}]);self.assertEqual(len(r['orders']),4);self.assertEqual(r['stop_reason'],'TWO_CONSECUTIVE_FAILS')
 def test_window_boundaries(self):
  for h in (23,0,6):self.assertTrue(runner.in_window(dt.datetime(2026,12,12,h,0)))
  for h in (7,12,22):self.assertFalse(runner.in_window(dt.datetime(2026,12,12,h,0)))
 def test_nightly_failure_count_survives_scheduler_pause(self):
  r=runner.nightly([1,2],lambda _:{'status':'FAIL'},clock=lambda:dt.datetime(2026,12,12,23,30),idle=lambda:600,initial_failures=1)
  self.assertEqual(r['stop_reason'],'TWO_CONSECUTIVE_FAILS');self.assertEqual(len(r['orders']),1)
 def test_activity_probe_failure_stops_closed(self):
  def broken():raise OSError('injected probe failure')
  self.assertEqual(runner.nightly([1],lambda _:{'status':'PASS'},clock=lambda:dt.datetime(2026,12,12,23,30),idle=broken)['stop_reason'],'ACTIVITY_UNKNOWN')
 def test_night_key_spans_midnight(self):self.assertEqual(runner.night_key(dt.datetime(2026,12,12,23)),runner.night_key(dt.datetime(2026,12,13,6)))
 def test_successful_queue_item_not_repeated(self):
  p=self.order();wid=runner.work_id_of(p);events=[{'work_id':wid,'workorder_sha256':runner.digest(p),'status':'PASS'}]
  self.assertFalse(runner.queue_eligible(p,events));self.assertTrue(runner.queue_eligible(p,[]))
 def test_two_unchanged_queue_failures_not_repeated(self):
  p=self.order();events=[{'work_id':runner.work_id_of(p),'workorder_sha256':runner.digest(p),'status':'FAIL'}]*2
  self.assertFalse(runner.queue_eligible(p,events))
 def test_finite_positive_budget_required(self):
  wo=self.order();cfg=self.config('verdict')
  for seconds in (0,-1,float('nan'),float('inf')):
   with self.assertRaises(ValueError):runner.run_order(self.repo,wo,lanes=cfg,receipts=self.base/'receipts',seconds=seconds,allow_test=True)
 def test_attempt_cap_enforced(self):
  wo=self.order();cfg=self.config('verdict');v=yaml.safe_load(cfg.read_text());v['limits']['attempts_max']=1;cfg.write_text(yaml.safe_dump(v))
  r=runner.run_order(self.repo,wo,lanes=cfg,receipts=self.base/'attempt-receipts',allow_test=True);self.assertEqual(r['status'],'PASS')
  with self.assertRaises(ValueError):runner.run_order(self.repo,wo,lanes=cfg,receipts=self.base/'attempt-receipts',allow_test=True)
 def test_corrected_smoke_text_contract_lf_crlf(self):
  for data in (b'base\nsmoke\n',b'base\r\nsmoke\r\n',b'base\r\nsmoke\n',b'base\nsmoke'):self.assertTrue(requested_lines(data))
  for data in (b'base\n',b'base\nsmoke\nsmoke\n',b'base\nsmoke\n\n',b'base\rsmoke\r',b'base\nSMOKE\n',b'base\nsmoke\xff'):self.assertFalse(requested_lines(data))

if __name__=='__main__':unittest.main()
