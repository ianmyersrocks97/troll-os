"""W33 test-only conformance experiment. No external input or product import route."""
import hashlib,importlib.util,json,os,subprocess,sys,tempfile,time
from pathlib import Path
from dataclasses import replace

ROOT=Path('D:/hive-work/hx-resume-20261213/integration')
MASTER=ROOT/'ledger/overseer/packets/HX-MASTER/a1'
HERE=MASTER/'quarantine'
W26=MASTER.parents[1]/'W26-QUARANTINE/a1'
HEAD='36eb1d9b34e229736972b3d5a0a1ad9fb33aead4'
PYTHON=Path('D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe')
TEST=ROOT/'scaffold/runner/test_skill_quarantine.py'
TRIAL=TEST.with_name('skill_quarantine.py')
PINS={TEST:'14a57b0b0bf2409568f8deb8cc5158f3e4daee000ac30b14c6be6bb8a79efcf5',
      TRIAL:'bbaf45c3dcf6547616c6dc7c475fa9eca12484d8c473f900391e0d4e379723cf',
      W26/'integration.json':'75c8369fee1a5b513de96786ec2a5dbca864b853930252488fb51bc069352f55'}

def guard():
    assert sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
    assert ROOT==Path.cwd()==ROOT.resolve() and HERE==HERE.resolve()==Path(__file__).parent
    assert not any(os.path.lexists(d/'STOP') for d in (ROOT,ROOT/'ledger/overseer',W26,MASTER,HERE))

def sha(b):return hashlib.sha256(b).hexdigest()

def checked(path,h):
    guard()
    assert path.is_file() and path.resolve()==path
    data=path.read_bytes()
    assert sha(data)==h
    return data

def preflight():
    assert Path(sys.executable)==PYTHON
    checked(PYTHON,'21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082')
    for path,h in PINS.items():checked(path,h)
    spec=importlib.util.spec_from_file_location('w26_fixture',TEST)
    t=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t)
    return t,t.preflight()

def revision():
    for args,expected in [(['rev-parse','--show-toplevel'],ROOT.as_posix()),
                          (['branch','--show-current'],'hx/next03-20261213'),(['rev-parse','HEAD'],HEAD)]:
        guard()
        assert subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()==expected

class Review:
    """Extra conditions on the trusted W26 observation callback, scoped to this test."""
    def __init__(self,fixture):
        self.fixture=fixture
        self.active=False
        self.phases=[]
        self.refusal=None

    def prepare(self,trial,raw,alternate,case):
        self.active=True
        self.trial=trial
        self.case=case
        self.current=raw
        self.other=alternate
        self.reviewed=sha(raw)
        self.consent=None if case=='absent_consent' else self.reviewed
        if case=='unrelated_consent':self.consent=sha(alternate)
        # Synthetic scanner interface only. No scanner or payload execution.
        self.verdict={k:(k,self.reviewed,'PASS') for k in ('injection','malware')}
        if case.startswith('missing_'):self.verdict.pop(case[8:])
        if case.startswith('fail_'):
            kind=case[5:]
            self.verdict[kind]=(kind,self.reviewed,'FAIL')
        if case=='wrong_digest':self.verdict['malware']=('malware',sha(alternate),'PASS')
        if case=='wrong_kind':self.verdict['malware']=self.verdict['injection']
        if case=='withdraw_before_receive':
            self.consent=None
            trial.withdraw()

    def __call__(self,phase):
        guard()
        if self.active:
            self.phases.append(phase)
            if phase=='stage':
                if self.case=='swap_before_stage':self.current=self.other
                if self.case=='withdraw_before_stage':
                    self.consent=None
                    self.trial.withdraw()
                if self.case=='revoke_grant':self.trial.grant.revoke()
                if self.case=='revoke_issuer':self.trial.anchor=replace(self.trial.anchor,revoked=True)
                if self.case=='lost_verdict':self.verdict.pop('injection')
            h=sha(self.current)
            if not (self.consent==self.reviewed==h==self.trial.exported and
                    all(self.verdict.get(k)==(k,h,'PASS') for k in ('injection','malware'))):
                self.refusal=phase
                raise ValueError('review denied')
        return self.fixture(phase)

def exercise(home,t,packages):
    assert sys.flags.no_site and os.environ['HIVE_RESOURCE_FIXTURE']=='1'
    assert home.parent==HERE and home==home.resolve() and not any(home.iterdir())
    denied=t.isolate(home,packages)
    sys.path.extend([str(ROOT),str(t.SITE)])
    from scaffold.runner import skill_quarantine as q
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    guard()
    with (home/'policy.yaml').open('xb') as f:f.write(b'policy_version: 1\n')
    host=q.files.FileHost(home)
    assess=t.assessor()
    # Public byte sequences for deterministic, disposable Ed25519 fixture identities.
    signer,other=[Ed25519PrivateKey.from_private_bytes(bytes(range(i,i+32))) for i in (0,32)]
    def fresh(obs):
        guard()
        anchor=q.Anchor(signer.public_key(),time.time_ns()+q.WALL_S*10**9)
        return q.Trial(host,anchor,obs,assess)
    def close(trial):
        trial.withdraw()
        assert trial.closed and trial.grant is trial.quarantine is trial.exported is None
        assert not denied and trial.staged<=q.MAX_BODY+64+q.MAX_ZIP
        assert trial.ops<=q.MAX_OPS and trial.input_bytes<=q.MAX_INPUT and time.monotonic()<trial.deadline
        assert list(home.iterdir())==[home/'policy.yaml']
    prior={}
    for group,test in [('test',t.workflow),('contract',t.contract),('security',t.security)]:
        fixture=t.Fixture()
        tr=fresh(fixture)
        result=test(q,tr,signer,fixture,*([other] if group=='security' else []))
        assert tr.closed and tr.imports==int(group=='test')
        if group=='security':
            assert result==dict(bad_signatures=3,signed_negatives=24,archive_controls=15,issuer_controls=4,operation_limit=True)
            assert tr.verified==24 and tr.transfers==1
        prior[group]=dict(details=result,imports=tr.imports,operations=tr.ops)
        close(tr)
    results={}
    early=['absent_consent','unrelated_consent','missing_injection','missing_malware','fail_injection',
           'fail_malware','wrong_digest','wrong_kind']
    late=['swap_before_stage','withdraw_before_stage','lost_verdict','revoke_grant','revoke_issuer']
    for case in early+['withdraw_before_receive']+late+['valid']:
        observer=Review(t.Fixture())
        tr=fresh(observer)
        grant=tr.authorize(True)
        raw=tr.export(signer)
        original=tr.staged
        body=q.inventory()
        altbody=body.replace(b'1.0.0',b'1.0.1')
        assert altbody!=body
        alternate=q.files._pack((('inventory.json',altbody),('proof.sig',signer.sign(altbody))))
        signer.public_key().verify(q.files._unpack(alternate)[1][1],altbody)
        assert sha(raw)!=sha(alternate)
        observer.prepare(tr,raw,alternate,case)
        status=tr.receive(observer.current)
        if case=='valid':
            assert status=='quarantined' and tr.imports==1 and tr.quarantine==sha(body)
            assert tr.staged==original+len(raw) and tr.transfers==2
            assert tr.receive(raw)=='unchanged' and tr.imports==1 and tr.transfers==2
            tr.withdraw()
            observer.consent=None
            assert not grant.active() and tr.receive(raw)=='denied' and tr.quarantine is None
        else:
            assert status=='denied' and tr.imports==0 and tr.quarantine is None
            assert tr.transfers==1 and tr.staged==original and not grant.active()
            if case in early:assert observer.refusal=='receive' and tr.verified==0
            if case in late:
                assert tr.verified==1 and observer.phases[-2:]==['authenticated','stage']
                if case in ('revoke_grant','revoke_issuer'):assert observer.refusal is None
                else:assert observer.refusal=='stage'
        results[case]=dict(result=status,verified_signatures=tr.verified,imports=tr.imports,
                           staged_import_bytes=tr.staged-original,staging_check='stage' in observer.phases)
        close(tr)
    assert not denied and q.w11.skill()['X02']['can_promote'] is False
    guard()
    print(json.dumps(dict(original_W26=prior,controls=results,review_sha256=sha(raw),
        alternate_sha256=sha(alternate),unchanged_replay=True,withdrawn_replay_denied=True,
        audit_denials=len(denied),activation='NOT_RUN',scanners='SIMULATED',signature='Ed25519 public synthetic fixture')))

def main():
    revision()
    t,packages=preflight()
    historical=json.loads(checked(W26/'integration.json',PINS[W26/'integration.json']))
    for group in ['test','contract','security']:
        row=historical['after'][group]
        assert row['exit']==0 and row['log']=='after-'+group+'.log'
        checked(W26/row['log'],row['sha256'])
    guard()
    with tempfile.TemporaryDirectory(dir=HERE,prefix='fixture-') as tmp:
        home=Path(tmp)
        env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','OS','PROCESSOR_ARCHITECTURE')}
        env.update(dict.fromkeys(('HOME','USERPROFILE','TEMP','TMP','APPDATA','LOCALAPPDATA','HIVE_STATE_DIR',
                                  'XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME'),tmp))
        env.update(HIVE_RESOURCE_FIXTURE='1',DO_NOT_TRACK='1',DBOS_DISABLE_TELEMETRY='true',
                   OTEL_SDK_DISABLED='true',PATH=str(PYTHON.parent)+';'+env['SYSTEMROOT']+r'\System32')
        guard()
        result=subprocess.run([str(PYTHON),'-IB','-S',__file__,'--fixture'],cwd=ROOT,env=env,
                              stdin=subprocess.DEVNULL,capture_output=True,timeout=40)
        if result.returncode or result.stderr:
            import re
            print('Fixture failed',result.returncode,re.findall(rb'([\w_]+\.py)", line (\d+)',result.stderr)[-10:])
            raise SystemExit(1)
        rec=json.loads(result.stdout)
        assert list(home.iterdir())==[home/'policy.yaml']
    assert not home.exists() and t.preflight()==packages
    revision()
    rec.update(head=HEAD,scope='Test-only observer, synthetic fixture. No product admission.',fixture_removed=True,
               package_files=len(packages),command=[str(PYTHON),'-IB',str(Path(__file__).relative_to(ROOT))],
               sha256={f.relative_to(ROOT).as_posix():h for f,h in PINS.items()},script_sha256=sha(Path(__file__).read_bytes()))
    output=(json.dumps(rec,indent=2,sort_keys=True)+'\n').encode()
    target=HERE/'evidence.json'
    guard()
    if target.exists():assert target.read_bytes()==output
    else:
        with target.open('xb') as f:f.write(output)
    print('W26 fixture and',len(rec['controls']),'test-only controls checked. Evidence SHA-256',sha(output))

if __name__=='__main__':
    guard()
    if sys.argv[1:]==['--fixture']:
        t,packages=preflight()
        exercise(Path(os.environ['HIVE_STATE_DIR']),t,packages)
    else:
        assert len(sys.argv)==1
        main()

