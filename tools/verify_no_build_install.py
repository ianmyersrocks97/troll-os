"""Cold-cache real-lock tamper negatives and wheel provenance for S0-02 fix."""
import hashlib,json,pathlib,re,sys
from install_python_runtime import ROOT,UV,PYTHON,sha,clean_environment,run_recorded,install_command

OUT=ROOT/'evidence/s0-02-fix'
COMMANDS=OUT/'commands'

def assert_no_build_dependencies(venv):
    site=venv/'Lib/site-packages'
    distributions=sorted(p.name for p in site.glob('*.dist-info'))
    offenders=[x for x in distributions if x.lower().startswith(('setuptools-','cython-'))]
    if offenders:raise AssertionError('unlocked build dependencies installed: '+str(offenders))
    return {'venv':str(venv),'distribution_count':len(distributions),'setuptools_cython_absent':True,'distributions':distributions}

def main():
    pins=json.loads((ROOT/'pins.yaml').read_text(encoding='utf-8'));lock=ROOT/'requirements.lock';original=lock.read_text(encoding='utf-8')
    assert sha(lock)==pins['python_lock']['sha256']
    wheel=next(a for a in pins['tools']['PyYAML']['artifacts'] if 'cp311-cp311-win_amd64.whl' in a['filename'])
    actual=wheel['sha256'];assert original.count(actual)==1
    mutate=lambda s:('1' if s[0]!='1' else '2')+s[1:]
    single=original.replace(actual,mutate(actual));match=re.search(r'(?ms)^pyyaml==.*?(?=^[A-Za-z0-9_.-]+==|\Z)',original)
    assert match is not None
    block=match.group(0);hashes=re.findall(r'--hash=sha256:([a-f0-9]{64})',block);assert actual in hashes
    changed_block=re.sub(r'(?<=--hash=sha256:)[a-f0-9]{64}',lambda m:mutate(m[0]),block)
    all_hashes=original[:match.start()]+changed_block+original[match.end():]
    locks=[]
    for name,text in [('single-compatible-wheel-hash',single),('all-pyyaml-hashes',all_hashes)]:
        path=OUT/(name+'.lock')
        with path.open('x',encoding='utf-8',newline='') as f:f.write(text)
        locks.append((name,path))
    (OUT/'tamper-proof.json').write_text(json.dumps({'original_lock_sha256':sha(lock),'wheel_filename':wheel['filename'],
      'original_compatible_wheel_sha256':actual,'single_mutated_hash':mutate(actual),'single_hash_occurrences_changed':1,
      'all_pyyaml_hash_count_changed':len(hashes),'version_unchanged':pins['tools']['PyYAML']['version'],
      'cases':[{'case':n,'lock':str(p),'sha256':sha(p)} for n,p in locks]},indent=2),encoding='utf-8')
    env=clean_environment(ROOT/'runtime/s0-02-fix-temp');records=[];inventories=[]
    for name,tampered in locks:
        target=ROOT/'runtime'/('s0-02-fix-'+name)
        if target.exists():raise ValueError('negative venv already exists; do not overwrite')
        created=run_recorded(name+'-create',[str(UV),'--no-config','venv','--python',str(PYTHON),str(target)],COMMANDS,env)
        assert created['pass']
        record=run_recorded(name,install_command(target/'Scripts/python.exe',tampered),COMMANDS,env,expected=1)
        stderr=pathlib.Path(record['stderr']['path']).read_text(encoding='utf-8')
        assert record['pass'] and 'Hash mismatch' in stderr and actual in stderr
        assert not re.search(r'(?im)^\s*(Building|Built)\s',stderr)
        records.append(record);inventories.append(assert_no_build_dependencies(target))
    clean=ROOT/'runtime/python-no-build-s0-02-fix'
    inventory=assert_no_build_dependencies(clean);assert inventory['distribution_count']==178;inventories.append(inventory)
    wheels=[]
    for folder in sorted((clean/'Lib/site-packages').glob('*.dist-info')):
        wheelmeta=folder/'WHEEL';assert wheelmeta.is_file(),str(wheelmeta)
        wheels.append({'distribution':folder.name,'WHEEL_sha256':sha(wheelmeta),'WHEEL':wheelmeta.read_text(encoding='utf-8')})
    (OUT/'wheel-provenance.json').write_text(json.dumps({'runtime':str(clean),'provenance':'PyPI distributions admitted by unchanged SHA256 lock and --no-build. Container cosign verification is a separate artifact provenance; no byte equivalence is asserted.',
      'inventories':inventories,'wheels':wheels,'pass':True},indent=2),encoding='utf-8')
    print(json.dumps({'negative_cases_pass':len(records),'clean_distributions':inventory['distribution_count'],'unlocked_build_dependencies':False}),flush=True)

if __name__=='__main__':main()
