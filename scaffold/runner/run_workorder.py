"""S0-08 isolated worktrees, fresh verdicts and finite nightly queue. Never merges."""
from __future__ import annotations
import argparse,datetime as dt,hashlib,io,json,math,os,re,stat,subprocess,sys,time,uuid
sys.dont_write_bytecode=True
from pathlib import Path
import yaml
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'tools'));import telemetry,ledger_rollup
from processes import owned_run
from harness_adapter import direct_step

FRESH_VERDICT = 'fresh explicit verifier verdict'

def git(repo,*args):
    env=telemetry.os_environment()
    env['GIT_CEILING_DIRECTORIES']=str(Path(repo).resolve().parent)
    p=subprocess.run(['git','--no-optional-locks','-c','core.fsmonitor=false','-c','core.hooksPath=NUL' if os.name=='nt' else 'core.hooksPath=/dev/null','-C',str(repo),*args],env=env,capture_output=True,text=True,timeout=30)
    if p.returncode:raise ValueError('git failed: '+p.stderr.strip()[:500])
    return p.stdout
def digest(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def tail_text(path):
    p=Path(path)
    with p.open('rb') as f:f.seek(max(0,p.stat().st_size-65536));return f.read().decode('utf-8','replace')
def dump(p,value):
    """Publish complete JSON without replacing a previous receipt."""
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name('.'+uuid.uuid4().hex+'.tmp')
    f=tmp.open('x',encoding='utf-8')
    try:
        with f:
            json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.link(tmp,p)
    finally:
        tmp.unlink(missing_ok=True)
class AttemptWriteError(OSError):
    def __init__(self,record):
        super().__init__('attempt persistence failed')
        self.record=record

def attempt_count(out,wid):
    # A start marker and its final receipt represent a single attempt.
    runs={p.stem for p in (out/'attempts'/wid).glob('*.json')}
    for p in out.glob(wid+'-*.json'):
        run=p.stem[len(wid)+1:]
        if re.fullmatch('[0-9a-f]{32}',run):runs.add(run)
    return len(runs)
def safe_id(value):
    if not re.fullmatch(r'HX-[A-Z0-9][A-Z0-9_-]{0,70}',value):raise ValueError('invalid work_id')
    return value
def work_id_of(path):
    text=Path(path).read_text(encoding='utf-8-sig')
    if len(text.encode())>32000:raise ValueError('work order exceeds bounded prompt size')
    values=re.findall(r'^work_id:\s*(\S+)\s*$',text,re.M)
    if len(values)!=1:raise ValueError('exactly one explicit work_id required')
    return safe_id(values[0])
PRIVATE_PARTS={'brain','brains','.brain','memory','memories','holdout','holdouts','private-evaluator','private_evaluator','private-eval','private_eval','agent-memory','agent_memories','verifier-only'}
def protected_path(repo,name):
    parts=Path(name).parts
    if any(p.lower() in PRIVATE_PARTS for p in parts):return 'private path; contents never read'
    current=repo
    for part in parts:
        current=current/part
        try:s=current.lstat()
        except FileNotFoundError:return None
        if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400:return 'symlink or junction; target never followed'
    return None
def snapshot(repo):
    names=git(repo,'ls-files','-z','--cached','--others','--exclude-standard').split('\0')
    files={};protected={}
    for n in sorted(set(names)):
        if not n:continue
        reason=protected_path(repo,n)
        if reason:protected[n]=reason
        elif (repo/n).is_file():files[n]=digest(repo/n)
    return {'head':git(repo,'rev-parse','HEAD').strip(),'status':git(repo,'status','--porcelain=v1','--untracked-files=all'),
            'files':files,'protected_paths_not_read':protected}
def quota_message(text):return bool(re.search(r'(quota[_ -]?(?:exceeded|limit)|rate[_ -]?limit|usage limit|credits exhausted|too many requests|you.ve hit your limit)',text,re.I))
def in_window(now):return now.hour>=23 or now.hour<7
def idle_seconds():
    if os.name!='nt':raise RuntimeError('No verified user-activity probe on this platform')
    import ctypes
    from ctypes import wintypes as w
    class LAST(ctypes.Structure):_fields_=[('cbSize',w.UINT),('dwTime',w.DWORD)]
    item=LAST();item.cbSize=ctypes.sizeof(item)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(item)):raise OSError('GetLastInputInfo failed')
    return ((ctypes.windll.kernel32.GetTickCount()-item.dwTime)&0xffffffff)/1000
def night_guard(now=None,idle=None):
    if not in_window(now or dt.datetime.now().astimezone()):return 'END_WINDOW'
    try:seconds=idle_seconds() if idle is None else idle
    except Exception:return 'ACTIVITY_UNKNOWN'
    return 'PAUSED_USER_ACTIVITY' if seconds<300 else None
def child_env(wid,lane,run_id):
    env=telemetry.environment(wid,lane,'A',run_id)
    # telemetry.environment is a positive allowlist, including when a base is supplied.
    env['CLAUDE_CODE_SAFE_MODE']='1';env['PYTHONDONTWRITEBYTECODE']='1'
    return env
def validate_verdict(path,wid,run_id,verifier_started):
    p=Path(path)
    if not p.is_file():return 'FAIL','missing verifier verdict'
    if p.is_symlink() or p.stat().st_mtime_ns<verifier_started:return 'FAIL','stale or symlink verdict'
    if p.stat().st_size>65536:return 'FAIL','oversized verdict'
    try:
        def unique(pairs):
            out={}
            for k,v in pairs:
                if k in out:raise ValueError('duplicate key')
                out[k]=v
            return out
        v=json.loads(p.read_text(encoding='utf-8'),object_pairs_hook=unique)
        if set(v)!={'work_id','run_id','status','evidence'} or v['work_id']!=wid or v['run_id']!=run_id or v['status'] not in ('PASS','FAIL'):raise ValueError('wrong identity/schema/status')
        if not isinstance(v['evidence'],list) or not v['evidence'] or any(not isinstance(x,str) or not 0<len(x)<=500 for x in v['evidence']):raise ValueError('bounded evidence required')
        return v['status'],FRESH_VERDICT
    except (ValueError,TypeError,KeyError):return 'FAIL','malformed verifier verdict'
def load_config(path,lane,builder=None,verifier=None,allow_test=False):
    cfg=yaml.safe_load(Path(path).read_text(encoding='utf-8'))
    if lane not in cfg['lanes']:raise ValueError('unknown lane')
    pair=dict(cfg['lanes'][lane]);pair['builder']=builder or pair['builder'];pair['verifier']=verifier or pair['verifier']
    b,v=(cfg['executors'][pair[k]] for k in ('builder','verifier'))
    if b['family']==v['family']:raise ValueError('builder and verifier must differ in family')
    for ex in (b,v):
        if not isinstance(ex.get('family'),str) or not ex['family'].strip():raise ValueError('executor family required')
        if ex.get('class')!='A' or not ex.get('enabled',True):raise ValueError('executor not admitted/enabled Class A')
        if ex.get('test_only') and not allow_test:raise ValueError('test executor refused')
        if not ex.get('stdin') or not isinstance(ex.get('cmd'),list):raise ValueError('stdin JSON CLI required')
    return cfg,pair,b,v


class _DailyLedger:
    # Give both read-only rollups the same bounded snapshot, never a child path.
    def __init__(self, data):
        self.data = data

    def open(self, *, encoding):
        return io.TextIOWrapper(io.BytesIO(self.data), encoding=encoding)

def _ledger_files():
    binding = telemetry._private_ledger.get()
    root, expected = (ROOT, None) if binding is None else binding()
    if protected_path(root, 'ledger/otel'):
        raise ValueError('unsafe ledger directory')
    files = {}
    with os.scandir(root / 'ledger/otel') as entries:
        for i, entry in enumerate(entries):
            if i >= 256 or (expected is not None and entry.name != expected):
                raise ValueError('unexpected or excessive ledger entries')
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\.jsonl', entry.name):
                continue
            path = Path(entry.path)
            dt.date.fromisoformat(path.stem)
            info = path.lstat()
            if protected_path(root, path.relative_to(root)) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('unsafe ledger file')
            files[path] = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    if binding is not None:
        if len(files) != 1:
            raise ValueError('missing private ledger')
        path, = files
        # Anchor the bytes before returning metadata that an append may overtake.
        files[path] += _read_day(path, files[path], private=True)
    return files


def _ledger_snapshot(*, _poll=None):
    if _poll is not None or telemetry._private_ledger.get() is not None:
        return _private_snapshot(_poll)
    files = _ledger_files()
    if sum(meta[2] for meta in files.values()) > 32 * 1024 * 1024:
        raise ValueError('ledger exceeds snapshot limit')
    days = [_DailyLedger(_read_day(path, meta)[0]) for path, meta in files.items()]
    if files != _ledger_files():
        raise ValueError('changing ledger')
    return days


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('ambiguous ledger object')
    return obj


def _check_measurements(days, wid, runs):
    # Rollup deliberately skips unsupported individual events. A skipped usage
    # event for this attempt would make even a nonempty role total incomplete.
    signals = (('resourceSpans', 'scopeSpans', 'spans'), ('resourceLogs', 'scopeLogs', 'logRecords'))
    for day in days:
        with day.open(encoding='utf-8') as stream:
            for line in stream:
                if not line.strip():
                    continue
                obj = json.loads(line, object_pairs_hook=_unique_object)
                if not isinstance(obj, dict) or not obj.keys() & {'resourceLogs', 'resourceSpans', 'resourceMetrics'}:
                    raise ValueError('unsupported ledger envelope')
                for resources, scopes, records in signals:
                    for resource in ledger_rollup.objects(obj.get(resources, [])):
                        base = ledger_rollup.attrs(resource.get('resource', {}).get('attributes', []))
                        for scope in ledger_rollup.objects(resource.get(scopes, [])):
                            for record in ledger_rollup.objects(scope.get(records, [])):
                                _check_event(base, record, records == 'spans', wid, runs)


def _check_event(base, record, span, wid, runs):
    event = ledger_rollup.attrs(record.get('attributes', []))
    if base is None or event is None:
        raise ValueError('malformed ledger attributes')
    attrs = base | event
    if attrs.get('event.name') != 'api_request' and not any('token' in key for key in attrs):
        return
    def tags(*names):
        return {row[key] for row in (base, event) for key in names if key in row}
    run = tags('hive.run_id', 'litellm.metadata.run_id')
    work = tags('work_id', 'metadata.work_id', 'litellm.metadata.work_id')
    classes = tags('executor.class')
    if classes == {'B'} or (not run & runs and wid not in work):
        return
    if run and not run & runs and all(map(ledger_rollup.identifier, run)):
        return
    if work and wid not in work and all(map(ledger_rollup.identifier, work)):
        return
    if classes != {'A'} or len(run) != 1 or work != {wid} or not run <= runs:
        raise ValueError('ambiguous usage tags')
    if span:
        identity = (ledger_rollup.identifier(record.get('traceId')), ledger_rollup.identifier(record.get('spanId')))
        counts = (attrs.get('gen_ai.usage.input_tokens'), attrs.get('gen_ai.usage.output_tokens'))
    elif attrs.get('event.name') == 'api_request':
        sequence = attrs.get('event.sequence')
        identity = (ledger_rollup.identifier(attrs.get('session.id')),
                    ledger_rollup.identifier(sequence) or ledger_rollup.timestamp(sequence),
                    ledger_rollup.timestamp(record.get('timeUnixNano')))
        counts = (attrs.get('input_tokens'), attrs.get('output_tokens'),
                  attrs.get('cache_read_tokens', 0), attrs.get('cache_creation_tokens', 0))
    else:
        raise ValueError('unsupported usage event')
    if None in identity or not all(ledger_rollup.nonnegative(n) and n < 2**63 and int(n) == n for n in counts):
        raise ValueError('incomplete usage event')


def _attempt_tokens(wid, attempt, steps, complete):
    fields = ('input_tokens', 'output_tokens')
    unknown = dict.fromkeys(fields)
    roles = ('builder', 'verifier')
    if not complete or len(steps) != len(roles):
        return unknown, 'Incomplete builder or verifier execution.'
    runs = [f'{attempt}-{role}' for role in roles]
    try:
        for role, run, step in zip(roles, runs, steps):
            last = step['events'][-1]
            if (step['role'] != role or step['class'] != 'A' or step['exit_code'] != 0 or step['stop_reason']
                    or last['event'] != 'finish' or last['state'] != 'WAITING_VERIFICATION'
                    or last['role'] != role or last['attempt_id'] != attempt
                    or last['run_id'] != run or last['work_id'] != wid):
                return unknown, 'Incomplete or inconsistent Class A step identity.'
        days = telemetry.receipt_snapshot(_ledger_snapshot, ledger_rollup)
        if not days:
            return unknown, 'Sanitized S0-07 ledger unavailable.'
        _check_measurements(days, wid, set(runs))
        seen = set()
        totals = dict.fromkeys(fields, 0)
        for role, run in zip(roles, runs):
            report = ledger_rollup.rollup(wid, days, 'A', run_id=run)
            calls = report['calls']
            if not calls:
                return unknown, f'No measured S0-07 events for {role}.'
            if report['work_id'] != wid or report['scope'] != 'run:' + run or report['executor_class'] != 'A':
                raise ValueError('inconsistent rollup scope')
            for call in calls:
                key = tuple(call['identity'])
                if not key or None in key or key in seen or call['run_id'] != run:
                    raise ValueError('inconsistent operation identity')
                seen.add(key)
            for field in fields:
                count = report['usage'][field]
                if (type(count) is not int or any(type(c[field]) is not int or c[field] < 0 for c in calls)
                        or sum(c[field] for c in calls) != count):
                    raise ValueError('inconsistent token counts')
                totals[field] += count
        return totals, None
    except ledger_rollup.ReplayConflict:
        return unknown, 'Conflicting S0-07 usage replay.'
    except FileNotFoundError:
        return unknown, 'Sanitized S0-07 ledger unavailable.'
    except Exception:
        # Accounting is evidence only. Never replace the verdict or expose raw errors.
        return unknown, 'Invalid, unsafe or incomplete S0-07 usage evidence.'


def run_order(repo,workorder,lane='BUILD',lanes=HERE/'lanes.yaml',receipts=ROOT/'receipts',dry_run=False,
              builder=None,verifier=None,seconds=None,guard=lambda:None,allow_test=False,
              queue_night=None,expected_head=None):
    repo=Path(repo).resolve();wo=Path(workorder).resolve();out=Path(receipts).resolve();wid=work_id_of(wo)
    if repo==Path(repo.anchor) or 'mom-postiz' in str(repo).lower():raise ValueError('protected repository refused')
    if not (repo/'.git').exists():raise ValueError('repository has no own .git; parent fallback refused')
    def check_root():
        if Path(git(repo,'rev-parse','--show-toplevel').strip()).resolve()!=repo:raise ValueError('repo must be exact git root')
    if out==repo or repo in out.parents:raise ValueError('receipts must be outside main checkout')
    cfg,pair,b,v=load_config(lanes,lane,builder,verifier,allow_test)
    if not dry_run and attempt_count(out,wid)>=cfg['limits'].get('attempts_max',3):raise ValueError('attempts_max reached for work_id')
    run_id=uuid.uuid4().hex;wt=repo.parent/'hive-worktrees'/f'{wid}-{run_id[:12]}';branch=f'wo/{wid}-{run_id[:12]}'
    if wt.exists():raise FileExistsError('worktree already exists')
    requested=float(cfg['limits']['wall_clock_max_min']*60 if seconds is None else seconds)
    if not math.isfinite(requested) or requested<=0:raise ValueError('finite positive time limit required')
    duration=min(requested,cfg['limits']['wall_clock_max_min']*60)
    plan={'work_id':wid,'run_id':run_id,'lane':lane,'worktree':str(wt),'branch':branch,'executor':pair,'dry_run':dry_run}
    if dry_run:
        check_root()
        return dict(plan,status='NOT_RUN',effects=[])
    for ex in (b,v):
        if not ex.get('test_only') and digest(ex['cmd'][0])!=ex['sha256']:raise ValueError('CLI binary hash differs from supplemental pin')
    started=time.monotonic()
    plan.update(workorder_sha256=digest(wo),config_sha256=digest(lanes),started_ns=time.time_ns())
    if queue_night is not None:plan['night']=queue_night
    # No worktree or child can exist until its identity and budget charge are durable.
    dump(out/'attempts'/wid/f'{run_id}.json',dict(plan,status='BLOCKED',status_reason='INCOMPLETE_ATTEMPT'))
    before=after=changed=None
    steps=[];errors=[];unknowns=[]
    status='FAIL';reason='execution interrupted'
    verdict=wt/'.hive'/f'{wid}.verdict.json'
    stage='root'
    try:
        check_root()
        stage='snapshot_before'
        before=snapshot(repo)
        if expected_head is not None and before['head']!=expected_head:
            status,reason='BLOCKED','queue base commit changed; needs reviewed requeue'
        else:
            stage='execution'
            status,reason=execute(repo,wo,wid,wt,branch,before,verdict,run_id,lane,b,v,
                                  guard,started,duration,out,steps)
    except Exception as exc:
        errors.append({'stage':stage,'error':type(exc).__name__})
        reason=stage+' failed: '+type(exc).__name__
    finally:
        complete = reason == FRESH_VERDICT
        if before is not None:
            try:
                after=snapshot(repo)
            except Exception as exc:
                errors.append({'stage':'snapshot_after','error':type(exc).__name__})
        preservation='BLOCKED'
        if before is None or after is None:
            status,reason='FAIL','main checkout preservation could not be verified'
            unknowns.append({'field':'main_preservation','reason':reason})
        elif before!=after:
            preservation='FAIL'
            status,reason='FAIL','main checkout HEAD/status/bytes changed; never auto-restore'
        else:
            preservation='PASS'
        try:
            if (wt/'.git').exists():
                changed=git(wt,'status','--porcelain=v1','--untracked-files=all').splitlines()
        except Exception as exc:
            errors.append({'stage':'changed_paths','error':type(exc).__name__})
            status,reason='FAIL','worktree status unavailable'
        if changed is None:
            unknowns.append({'field':'changed_paths','reason':'Worktree unavailable or status failed.'})
            if status=='PASS':status,reason='FAIL','worktree unavailable'
        if before is None:
            unknowns.append({'field':'source_commit','reason':'No baseline snapshot.'})
        tokens, missing = _attempt_tokens(wid, run_id, steps, complete)
        if missing:
            unknowns.extend({'field':'usage.'+name,'reason':missing} for name in tokens)
        unknowns.append({'field':'usage.paid_usd','reason':'subscription (not metered per call)'})
        unknowns.extend({'field':f'steps.{i}.stop_reason','reason':'Child exited naturally; no stop trigger.'}
                        for i,step in enumerate(steps) if step['stop_reason'] is None)
        record=dict(plan,status=status,status_reason=reason,source_commit=before and before['head'],steps=steps,
                    main_preservation={'status':preservation,'before':before,'after':after},
                    changed_paths=changed,verdict_path=str(verdict),errors=errors,unknowns=unknowns,
                    token_source='S0-07 Class A ledger by builder and verifier run ID',
                    usage={**tokens,'paid_usd':None,
                           'wall_minutes':round((time.monotonic()-started)/60,3)},
                    written_at=dt.datetime.now(dt.timezone.utc).isoformat())
        try:
            persist_attempt(out,record)
        except Exception as exc:
            raise AttemptWriteError(record) from exc
    return record

def persist_attempt(out,record):
    filename=f"{record['work_id']}-{record['run_id']}.json"
    try:
        dump(out/filename,record)
    except Exception as exc:
        record['errors'].append({'stage':'receipt','error':type(exc).__name__})
        record['status']='FAIL'
        if record['status_reason']!='QUOTA':record['status_reason']='receipt write failed'
        dump(out/'recovered'/filename,record)
    if 'night' in record:
        name=f"{record['started_ns']}-{record['run_id']}.json"
        dump(out/'queue-progress'/name,queue_event(record))

def execute(repo,wo,wid,wt,branch,before,verdict,run_id,lane,b,v,guard,started,duration,out,steps):
    status='FAIL';reason='no verifier run'
    git(repo,'worktree','add','-b',branch,str(wt),before['head'])
    meta=wt/'.hive';meta.mkdir();prompt_text=wo.read_text(encoding='utf-8-sig')
    safety='\nWork only inside this isolated worktree. Do not read private brains or holdouts. Never commit, merge, push, publish, deploy, install or contact paid API providers. Do not modify .git, settings, tool configuration, or .hive except the verifier verdict.\n'
    hive_op=None
    if os.environ.get('HIVE_OP_WORKORDER')=='1':sys.path.append(str(ROOT/'scaffold'));from hive_op import translate_workorder;prompt_text,safety,hive_op=translate_workorder.for_runner(prompt_text,safety,Path(repo)/'AGENTS.md');print('hive-op mode=%s reason=%s'%(hive_op['mode'],hive_op['reason']),file=sys.stderr)
    for role,ex in (('builder',b),('verifier',v)):
        gate=guard()
        if gate:status='BLOCKED';reason=gate;break
        remaining=duration-(time.monotonic()-started)
        if remaining<=0:status='BLOCKED';reason='TIME_LIMIT';break
        if role=='verifier' and verdict.exists():status='FAIL';reason='preexisting or builder-created verdict refused';break
        prompt=prompt_text+safety
        if role=='verifier':prompt+='\nYou are the independent verifier. Inspect the result; do not repair it. Write only '+str(verdict.relative_to(wt)).replace('\\','/')+' with strict JSON: '+json.dumps({'work_id':wid,'run_id':run_id,'status':'PASS','evidence':['checked paths and commands']})+'. Use FAIL if unmet. Replace placeholder evidence with actual checks. Return no reasoning.\n'
        argv=[x.format(worktree=str(wt)) for x in ex['cmd']]
        if ex['family']=='openai' and not ex.get('test_only'):argv[-1:-1]=telemetry.codex_config_args(wid,lane,run_id+'-'+role)
        began=time.time_ns()
        result,events=direct_step(owned_run,work_id=wid,attempt_id=run_id,role=role,executor=ex,
                                  lane=lane,argv=argv,cwd=wt,environment=child_env(wid,lane,run_id+'-'+role),
                                  prompt=prompt,raw=out/'raw',seconds=remaining,guard=guard)
        steps.append({'role':role,'family':ex['family'],'class':'A',**result,'events':events,**({'hive_op':hive_op} if hive_op else {})})
        if result['stop_reason'] or result['exit_code']!=0:status='BLOCKED' if result['stop_reason'] else 'FAIL';reason=result['stop_reason'] or 'CLI nonzero exit';break
        if any(quota_message(tail_text(result[k]['path'])) for k in ('stdout','stderr')):status='BLOCKED';reason='QUOTA';break
        if role=='verifier':status,reason=validate_verdict(verdict,wid,run_id,began)
    return status,reason


def _check_growth(previous, current):
    if not current[1] or previous[:2] != current[:2]:
        raise ValueError('replaced ledger')
    if current[2] > 32 * 1024 * 1024:
        raise ValueError('ledger exceeds snapshot limit')
    if previous != current and previous[2] >= current[2]:
        raise ValueError('ledger changed without append')


def _read_day(path, meta, *, private=False):
    device, inode, size, _ = meta
    if size > 32 * 1024 * 1024:
        raise ValueError('ledger exceeds snapshot limit')
    with path.open('rb') as stream:
        def inspect():
            info = os.fstat(stream.fileno())
            if (info.st_dev, info.st_ino) != (device, inode) or info.st_nlink != 1:
                raise ValueError('replaced ledger')
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

        opened = inspect()
        if private:
            _check_growth(meta, opened)
        data = stream.read(size + 1)
        if private:
            end = inspect()
            _check_growth(opened, end)
            if min(size + 1, opened[2]) <= len(data) <= end[2]:
                return data, end
        elif len(data) == size:
            return data, opened
        raise ValueError('changing ledger')


def _private_snapshot(poll):
    # Keep every observed prefix across both enumerations and all marker polls.
    binding = telemetry._private_ledger.get()
    if binding is None or (poll is not None and poll.binding is not binding):
        raise ValueError('inactive collector')
    previous = None if poll is None else poll.previous
    for index in range(2):
        if poll is not None and time.monotonic() >= poll.deadline:
            raise TimeoutError('receipt deadline')
        files = _ledger_files()
        path, = files
        meta = files[path][:4]
        data, end = files[path][4:]
        if previous is not None:
            last_path, last_end, prefix = previous
            _check_growth(last_end, meta)
            if last_path != path or not data.startswith(prefix):
                raise ValueError('ledger prefix changed')
        if index == 0:
            first = meta
        previous = path, end, data
    binding()
    if poll is not None:
        poll.previous = previous
    if first != end:
        if poll is None:
            raise ValueError('changing ledger')
        return []  # Never inspect markers or count a changing sample.
    return [_DailyLedger(data)]


def nightly(orders,run_one,clock=lambda:dt.datetime.now().astimezone(),idle=idle_seconds,max_orders=20,initial_failures=0):
    results=[];failures=initial_failures
    if failures>=2:return {'stop_reason':'TWO_CONSECUTIVE_FAILS','orders':[]}
    for order in orders[:max_orders]:
        try:gate=night_guard(clock(),idle())
        except Exception:gate='ACTIVITY_UNKNOWN'
        if gate:return {'stop_reason':gate,'orders':results}
        try:result=run_one(order)
        except AttemptWriteError as exc:
            return {'status':'BLOCKED','stop_reason':'ATTEMPT_WRITE_ERROR','orders':results+[exc.record]}
        except Exception as exc:
            return {'status':'BLOCKED','stop_reason':'ORDER_ERROR: '+type(exc).__name__,'orders':results}
        results.append(result)
        if result.get('status_reason')=='QUOTA':return {'stop_reason':'QUOTA','orders':results}
        failures=failures+1 if result['status']=='FAIL' else 0
        if failures>=2:return {'stop_reason':'TWO_CONSECUTIVE_FAILS','orders':results}
        if result['status']=='BLOCKED':return {'stop_reason':result.get('status_reason','BLOCKED'),'orders':results}
        try:gate=night_guard(clock(),idle())
        except Exception:gate='ACTIVITY_UNKNOWN'
        if gate:return {'stop_reason':gate,'orders':results}
    return {'stop_reason':'EMPTY_QUEUE' if not orders else 'QUEUE_COMPLETE','orders':results}

def parse_queued_spec(path):
    p=Path(path)
    if p.is_symlink():raise ValueError('symlink queue entry refused')
    text=p.read_text(encoding='utf-8-sig');work_id_of(p)
    def field(name):
        values=re.findall('^'+name+r':\s*(\S+)\s*$',text,re.M)
        if len(values)!=1:raise ValueError('queue entry requires one '+name)
        return values[0]
    repo=Path(field('repo')).resolve();lane=field('lane');base=field('base_commit')
    if not re.fullmatch('[0-9a-f]{40}',base):raise ValueError('explicit queue base commit required')
    return repo,lane,base

def queued_spec(path):
    repo,lane,base=parse_queued_spec(path)
    if git(repo,'rev-parse','HEAD').strip()!=base:raise ValueError('queue base commit changed; needs reviewed requeue')
    return repo,lane

def night_key(now):
    return (now.date()-dt.timedelta(days=1) if now.hour<7 else now.date()).isoformat()
def queue_event(record):
    return {k:record[k] for k in ('night','work_id','workorder_sha256','status','status_reason','run_id')}
def queue_progress(receipts,key):
    root=Path(receipts);ordered={};seen=set()
    for p in sorted((root/'queue-progress').glob('*.json')):
        if p.stat().st_size>65536:raise ValueError('oversized queue progress record')
        event=json.loads(p.read_text(encoding='utf-8'))
        ordered[p.name]=event;seen.add(event['run_id'])
    # A crash or failed progress write must not re-enable a finished or uncertain run.
    for p in (root/'attempts').glob('*/*.json'):
        if p.stem in seen:continue
        start=json.loads(p.read_text(encoding='utf-8'))
        if 'night' not in start:continue
        name=f'{safe_id(p.parent.name)}-{p.stem}.json'
        event=queue_event(start)
        for path in (root/'recovered'/name,root/name):
            if path.exists():
                receipt=json.loads(path.read_text(encoding='utf-8'))
                if any(receipt[k]!=start[k] for k in ('run_id','work_id','workorder_sha256','night')):
                    raise ValueError('queue receipt identity mismatch')
                event=queue_event(receipt)
                break
        ordered[f"{start['started_ns']}-{p.stem}.json"]=event
    events=[ordered[name] for name in sorted(ordered)]
    today=[e for e in events if e['night']==key];failures=0
    for event in reversed(today):
        if event['status']!='FAIL':break
        failures+=1
    return events,failures
def queue_eligible(path,events):
    wid=work_id_of(path);fingerprint=digest(path)
    relevant=[e for e in events if e['work_id']==wid and e['workorder_sha256']==fingerprint]
    if any(e['status']=='PASS' or e.get('status_reason')=='INCOMPLETE_ATTEMPT' for e in relevant):return False
    return len(relevant)<3 and sum(e['status']=='FAIL' for e in relevant)<2

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--repo');ap.add_argument('--workorder');ap.add_argument('--queue');ap.add_argument('--lane',default='BUILD');ap.add_argument('--lanes',default=str(HERE/'lanes.yaml'));ap.add_argument('--receipts',default=str(ROOT/'receipts'));ap.add_argument('--builder');ap.add_argument('--verifier');ap.add_argument('--seconds',type=float);ap.add_argument('--dry-run',action='store_true');ap.add_argument('--allow-test-executors',action='store_true');a=ap.parse_args()
    if bool(a.workorder)==bool(a.queue):ap.error('choose exactly one workorder or queue')
    if a.queue:
        if a.allow_test_executors:ap.error('test executors forbidden in real nightly queue')
        queue=Path(a.queue).resolve()
        if queue!=ROOT/'workorders/queue':ap.error('only curated workorders/queue is eligible')
        key=night_key(dt.datetime.now().astimezone());events,initial_failures=queue_progress(a.receipts,key)
        orders=[]
        for p in sorted(queue.glob('*.md')):
            if re.search(r'^eligible:\s*true\s*$',p.read_text(encoding='utf-8-sig'),re.M) and queue_eligible(p,events):
                if a.dry_run:queued_spec(p)
                else:parse_queued_spec(p)
                orders.append(p)
        if a.dry_run:result={'status':'NOT_RUN','eligible_orders':len(orders),'effects':[]}
        else:
            def run_queued(p):
                repo,lane,base=parse_queued_spec(p)
                return run_order(repo,p,lane,a.lanes,a.receipts,builder=a.builder,verifier=a.verifier,
                                 seconds=a.seconds,guard=night_guard,queue_night=key,expected_head=base)
            stop=Path(a.receipts)/'night-stops'/f'{key}.json'
            gate=night_guard()
            if any(e['night']==key and e['status_reason']=='QUOTA' for e in events):gate='QUOTA'
            if stop.exists():gate=json.loads(stop.read_text(encoding='utf-8'))['stop_reason']
            result={'stop_reason':gate,'orders':[]} if gate else nightly(orders,run_queued,initial_failures=initial_failures)
            if result['stop_reason'] in ('QUOTA','TWO_CONSECUTIVE_FAILS') and not stop.exists():dump(stop,{'night':key,'stop_reason':result['stop_reason']})
            dest=Path(a.receipts)/('nightly-'+dt.datetime.now().astimezone().date().isoformat()+'.md');dest.parent.mkdir(parents=True,exist_ok=True)
            lines=[f'- {r["work_id"]}: {r["status"]}; evidence worktree `{r["worktree"]}`; pending independent review; runner never merges.\n' for r in result['orders']]
            if not lines:lines=[f'- No orders run; {result["stop_reason"]}; queue unchanged.\n']
            with dest.open('a',encoding='utf-8') as f:f.writelines(lines)
        print(json.dumps({'status':result.get('status','COMPLETE'),'stop_reason':result.get('stop_reason','DRY_RUN'),'eligible_orders':len(orders),'ran':len(result.get('orders',[]))}));return 2 if result.get('status')=='BLOCKED' else 0
    if not a.repo:ap.error('--workorder requires --repo')
    result=run_order(a.repo,a.workorder,a.lane,a.lanes,a.receipts,a.dry_run,a.builder,a.verifier,a.seconds,allow_test=a.allow_test_executors)
    print(json.dumps({k:result[k] for k in ('work_id','run_id','status','worktree','dry_run')}));return 0 if result['status'] in ('PASS','NOT_RUN') else 1
if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,KeyError,FileExistsError,OSError,subprocess.TimeoutExpired) as e:print(json.dumps({'status':'BLOCKED','reason':str(e)[:600]}));raise SystemExit(2)
