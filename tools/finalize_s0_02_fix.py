"""New fix-only receipt/diffs; verifies original evidence and pins remain byte-identical."""
import datetime,difflib,json,pathlib,re,subprocess
from install_python_runtime import ROOT,sha

OUT=ROOT/'evidence/s0-02-fix'

def main():
    before=json.loads((OUT/'before.json').read_text(encoding='utf-8'))
    preservation=[]
    for entry in before['preserved']:
        p=ROOT/entry['path'];current=sha(p) if p.is_file() else None
        preservation.append({**entry,'current_sha256':current,'unchanged':current==entry['sha256']})
    assert all(v['unchanged'] for v in preservation),'historical artifact changed'
    (OUT/'preservation.json').write_text(json.dumps({'all_unchanged':True,'files':preservation},indent=2),encoding='utf-8')
    diffs=[];changed=[]
    for entry in before['owned_before']:
        path=entry['path'];old=(OUT/'before'/path).read_text(encoding='utf-8');new=(ROOT/path).read_text(encoding='utf-8')
        diff=''.join(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),fromfile='before/'+path,tofile='after/'+path))
        if diff:
            diffs.append(diff);changed.append({'path':path,'before_sha256':entry['sha256'],'after_sha256':sha(ROOT/path)})
        if path=='AGENTS.md':(OUT/'AGENTS.diff').write_text(diff,encoding='utf-8')
    (OUT/'owned-files.diff').write_text('\n'.join(diffs),encoding='utf-8')
    commands=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((OUT/'commands').glob('*.command.json'))]
    assert commands and all(c['pass'] for c in commands)
    for c in commands:
        for key in ['stdout','stderr']:assert sha(pathlib.Path(c[key]['path']))==c[key]['sha256']
    names={c['name'] for c in commands};assert {'clean-install','single-compatible-wheel-hash','all-pyyaml-hashes','fresh-cosign-verify','admission-regressions','clean-pip-check','clean-runtime-smoke'}<=names
    fresh=json.loads((OUT/'fresh-osv.json').read_text(encoding='utf-8'));assert not fresh['active_matches'] and all(fresh['control_positive_hits'])
    wheels=json.loads((OUT/'wheel-provenance.json').read_text(encoding='utf-8'));assert wheels['pass'] and all(i['setuptools_cython_absent'] for i in wheels['inventories'])
    live=ROOT/'runtime/python-no-build-s0-02-fix/Scripts/python.exe';assert live.is_file()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    inventory=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and p.name!='artifact-manifest.json':inventory.append({'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size})
    newtools=['tools/install_python_runtime.py','tools/verify_no_build_install.py','tools/recheck_s0_02_upstream.py','tools/s0_02_fix_snapshot.py','tools/finalize_s0_02_fix.py']
    for name in newtools:inventory.append({'path':name,'sha256':sha(ROOT/name),'bytes':(ROOT/name).stat().st_size})
    for entry in changed:inventory.append({'path':entry['path'],'sha256':entry['after_sha256'],'bytes':(ROOT/entry['path']).stat().st_size})
    (OUT/'artifact-manifest.json').write_text(json.dumps({'work_id':'HX-S0-02.fix','artifacts':inventory},indent=2),encoding='utf-8')
    receipt={'work_id':'HX-S0-02','role':'fix builder','lane':'BUILD','executor':{'builder':'codex-6.1-sol-high','verifier':'Claude independent recheck pending','class':'A'},
      'status':'NOT_RUN','builder_checks':'PASS','status_reason':'All requested fixes and builder checks pass; independent Claude re-verification pending. Historical FAIL verdict is preserved.',
      'disposition':'EXTEND: existing uv installer policy and model admission; no new dependency or repin',
      'source_commit':commit,'pins_ref':'pins.yaml@'+sha(ROOT/'pins.yaml'),'lock_ref':'requirements.lock@'+sha(ROOT/'requirements.lock'),
      'changed_paths':[x['path'] for x in changed]+newtools+['evidence/s0-02-fix/','receipts/HX-S0-02.fix.builder.json','runtime/python-no-build-s0-02-fix/'],
      'changed_file_hashes':changed,'artifacts':[{'path':'evidence/s0-02-fix/artifact-manifest.json','sha256':sha(OUT/'artifact-manifest.json')},
        {'path':'evidence/s0-02-fix/AGENTS.diff','sha256':sha(OUT/'AGENTS.diff')},{'path':'AGENTS.md','sha256':sha(ROOT/'AGENTS.md')}],
      'acceptance':{'canonical_installer':'--require-hashes --no-build --no-cache, exact pinned lock and uv bytes, new folders only, positive environment allowlist',
        'clean_install':'178 packages in fresh venv, exit 0; pip check exit 0; proxy/Inspect/DBOS/PyYAML imports exit 0',
        'single_hash_negative':'Full original lock with exactly one actual Windows cp311 PyYAML wheel hash changed, no cache and no build, exit 1 Hash mismatch',
        'all_hashes_negative':'Full original lock with all PyYAML hashes changed, no cache and no build, exit 1 Hash mismatch',
        'unlocked_build_dependencies':'No source build executed; setuptools/Cython absent from fresh clean and both negative venvs; every clean distribution has WHEEL metadata',
        'admission':'17 regression tests PASS; deeply nested safetensors returns one REJECT line, empty stderr, no traceback; hf.co URL/source requires exact 40-hex HF commit',
        'preservation':str(len(preservation))+' original pin/lock/receipt/evidence files unchanged',
        'fresh_advisories':'All 178 exact PyPI versions NO_MATCH; three known malicious LiteLLM version controls hit; fresh OSV timestamp in fresh-osv.json',
        'fresh_signature':'Pinned LiteLLM OCI digest cosign verified again with published workflow identity; exact argv, cwd, environment names, exit code and output SHA256 recorded',
        'native_provenance':'Fresh native wheels verified through SHA256 lock and no-build. Container cosign is separate provenance; version parity does not imply byte parity; PyPI attestation bundles not cryptographically verified.',
        'instructions':'AGENTS, ACQUISITIONS, S0-02 workorder and active owned script references require both flags. Historical pin strings and immutable pack/evidence not rewritten; historical receipt generator now refuses to run.'},
      'new_runtime':{'python':str(live),'litellm':str(live.parent/'litellm.exe'),'inspect':str(live.parent/'inspect.exe'),'old_runtime_modified':False,
        'handoff':'Parent should use the fresh runtime for subsequent native launches; do not change the running old venv.'},
      'command_records':[str((OUT/'commands'/(c['name']+'.command.json')).relative_to(ROOT)).replace('\\','/') for c in commands],
      'review':{'AGENTS_old_pass':'Old approval no longer covers changed AGENTS.md. Small exact diff and new file SHA attached for Claude re-review.',
        'unmodified_pins_sha256':sha(ROOT/'pins.yaml'),'unmodified_lock_sha256':sha(ROOT/'requirements.lock')},
      'inspect_log':None,'routes_used':[],'usage':{'input_tokens':None,'output_tokens':None,'paid_usd':None,'gpu_minutes':0,'wall_minutes':None},
      'unknowns':[{'field':'usage.input_tokens,output_tokens,paid_usd','reason':'Class A subscription, not metered per call; no paid API calls.'},
        {'field':'usage.wall_minutes','reason':'Authoritative start clock unavailable; commands individually timestamped.'},
        {'field':'inspect_log','reason':'Deterministic supply chain/model admission checks; Inspect suites owned by S0-04.'},
        {'field':'PyPIattestations','reason':'Not cryptographically verified; native provenance is hash-pinned PyPI wheels, separate from signed OCI artifact.'}],
      'blocker':None,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'next_action':'Independent Claude: recheck AC4b, new admission negatives and AGENTS.diff. S0-03 must positively allowlist its gateway environment; installer allowlist does not prove gateway launch behavior.'}
    dest=ROOT/'receipts/HX-S0-02.fix.builder.json';dest.write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    print(json.dumps({'receipt':str(dest),'sha256':sha(dest),'AGENTS_sha256':sha(ROOT/'AGENTS.md'),'AGENTS_diff_sha256':sha(OUT/'AGENTS.diff'),'preserved':len(preservation),'builder_checks':'PASS','status':'NOT_RUN pending independentClaude'}))

if __name__=='__main__':main()
