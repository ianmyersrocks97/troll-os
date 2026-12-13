"""Historical receipt generator; disabled to preserve original S0-02 evidence.
Current installs require --require-hashes --no-build via install_python_runtime.py.
"""
import datetime,hashlib,json,pathlib,re,sys
from prepare_pins import ROOT

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    raise SystemExit("Historical receipt is immutable; write a new fix receipt.")
    now=datetime.datetime.now(datetime.timezone.utc)
    pins=json.loads((ROOT/'pins.yaml').read_text(encoding='utf-8'))
    evidence=ROOT/'evidence/s0-02'
    meaningful=[ROOT/'pins.yaml',ROOT/'requirements.in',ROOT/'requirements.lock',*(ROOT/'tools').glob('*.py'),*(ROOT/'tools').glob('*.ps1')]
    meaningful+=list(evidence.rglob('*'))
    artifacts=[]
    for path in sorted(set(meaningful)):
        if not path.is_file() or path.name in ['artifact-manifest.json'] or '__pycache__' in path.parts:continue
        artifacts.append({'path':path.relative_to(ROOT).as_posix(),'bytes':path.stat().st_size,'sha256':sha(path)})
    manifest={'work_id':'HX-S0-02','created_at':now.isoformat(),'artifacts':artifacts}
    (evidence/'artifact-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    receipt={
      'work_id':'HX-S0-02','lane':'BUILD','executor':{'builder':'codex-6.1-sol-high','verifier':'Claude (independent review pending)','class':'A'},
      'disposition':'ADOPT: LiteLLM,llama-swap,llama.cpp,Inspect,DBOS,uv,cosign,Syft,Grype,OTel,ToolHive,srt; NEW: project-specific stdlib model admission enforcing exact pins and D23 budget',
      'status':'NOT_RUN','builder_checks':'PASS','status_reason':'Builder implementation and checks complete. Full work-order acceptance awaits independent Claude review/pull/advisory rerun.',
      'created_at':now.isoformat(),'source_commit':None,'pins_ref':'pins.yaml@'+sha(ROOT/'pins.yaml'),
      'changed_paths':['pins.yaml','requirements.in','requirements.lock','tools/','runtime/','evidence/s0-02/','receipts/HX-S0-02.builder.json','C:/hexGenieOS/models/Nanbeige4.3-3B-Q4_K_M.gguf'],
      'artifacts':[{'path':'evidence/s0-02/artifact-manifest.json','sha256':sha(evidence/'artifact-manifest.json')},
        {'path':'pins.yaml','sha256':sha(ROOT/'pins.yaml')},{'path':'requirements.lock','sha256':sha(ROOT/'requirements.lock')}],
      'inspect_log':None,'routes_used':[],'usage':{'input_tokens':None,'output_tokens':None,'paid_usd':None,'runtime_paid_usd':0,'gpu_minutes':0,'wall_minutes':None},
      'checks':{
        'official_release_and_licenses':'evidence/s0-02/upstream/index.json + licenses-index.json',
        'exact_osv':'all 178 Python packages and requested spine package queries NO_MATCH; llama.cpp exact commit NO_MATCH; binary dependency coverage remains scan-specific',
        'gateway_signature':'cosign upstream workflow identity VERIFIED; signed digest matches pinned registry manifest SHA256',
        'gateway_sbom_scan':pins['gateway']['scan'],
        'hash_install':'Clean new Windows venv,178packages,--require-hashes install exit0',
        'hash_negative':'Full unchanged lock except ONE Windows cp311 PyYAML SHA changed: install exit1 Hash mismatch; additional isolated negative also refused',
        'admission_unit_cases':'14/14 PASS, including positive GGUF/safetensors, malformed magic/tensor offsets, pickle, missing licence/revision/budget, custom code and duplicate pins',
        'real_model_cases':'5/5 PASS: untouched actual downloaded GGUF ADMIT; actual 2.8GB copy one byte flipped REJECT; .pt REJECT; missing licence REJECT; real model over budget REJECT',
        'incumbent':'12,109,565,632byte existing gpt-oss-20b hash equals official HF LFS SHA, Apache2.0 and exact revision recorded; read-only ADMIT',
        'storage':'C hot-set2793675360bytes,20e9 total cap, >=50e9 free preflight and per chunk; existing D incumbent unchanged',
        'native_smoke':'LiteLLM proxy,Inspect,DBOS,PyYAML imports OK; llama-swap v282 and CUDA llama-server b12977 --version OK',
        'floating_tags':'No prohibited floating image tag in pins.yaml or existing scaffold paths',
        'container_profile':'Create-only rootless Podman launcher with read-only filesystem, caps dropped, no-new-privileges, one read-only config mount, env master key only; profile not executed (no dedicated engine yet)',
      },
      'executables':{'python':'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe','litellm':'D:/Plans/hexGenieOS/runtime/python/Scripts/litellm.exe',
        'inspect':'D:/Plans/hexGenieOS/runtime/python/Scripts/inspect.exe','llama_swap':'D:/Plans/hexGenieOS/runtime/tools/llama-swap/282/llama-swap.exe',
        'llama_server':'D:/Plans/hexGenieOS/runtime/tools/llama.cpp/b12977/llama-server.exe','cuda_path_prefix':'D:/Plans/hexGenieOS/runtime/tools/llama.cpp-cudart/b12977',
        'uv':'D:/Plans/hexGenieOS/runtime/tools/uv/0.13.15/uv.exe','tiktoken_cache_dir':'D:/Plans/hexGenieOS/runtime/tiktoken-cache'},
      'decisions':[
        'Use native Windows gateway fallback under D17a: no networking/global WSL change or binding change.',
        'Pinned release downloads independently SHA-checked before extraction. Existing Python3.11.9 interpreter adopted read-only; no admin installer.',
        'No paid/API-key provider configured or called by builder; proxy imports only; no model inference or loading.',
        'Bookworm repair image rejected4Critical; trixie candidate chosen0Critical but107High,105Medium,21Low,62Negligible. Full findings retained; this is not all-severity clearance.',
        'ToolHive and srt pinned but not installed/used; requested future sandbox work remains separate.',
        'D22 rootfs pin and existing OBS pin supplied and evidenced by coordinator; builder neither imported distro nor started OBS.',
        'One initial compile failure due OTel1.39.1 versus LiteLLM-required1.45.2; changed exact requirement then compile/install succeeded. No unchanged retry.',
      ],
      'unknowns':[
        {'field':'source_commit','reason':'Plan directory is under protected D:/ drive-root Git; no Git writes performed, no worktree created under that repository.'},
        {'field':'inspect_log','reason':'Model admission is deterministic unittest/CLI verification; S0-04 owns Inspect suites.'},
        {'field':'usage.input_tokens,usage.output_tokens,usage.paid_usd','reason':'Class A subscription session; per-call billing/token export unavailable. paid_usd is null (subscription, not metered per call). Runtime provider spend structurally0.'},
        {'field':'usage.wall_minutes','reason':'Exact agent task start clock unavailable; evidence collection began2026-12-13T00:03:42Z and receipt clock is recorded.'},
        {'field':'independent_verifier','reason':'Coordinator is dispatching Claude review; builder cannot supply independent verdict.'},
        {'field':'container_profile_execution','reason':'Dedicated D22 distro/engine creation owned by parent, no existing Docker engine started.'},
        {'field':'licence_signoff','reason':'Inventory only; SPDX missing from2transitive distributions remains UNKNOWN(agent-client-protocol,zipfile-zstd); no image redistribution or counsel sign-off.'},
        {'field':'OSV_binary_coverage','reason':'Exact Go/crates queries do not prove completeness for statically linked dependencies; SBOM/container scans separately recorded. Existing Python3.11.9 host is adopted, not upgraded or fully CVE-scanned.'},
      ],
      'blocker':None,'next_action':'Independent Claude verifier: review pins/admission, independently verify/pull signed LiteLLM digest and repeat exact advisory/admission checks; write verifier verdict.'
    }
    dest=ROOT/'receipts/HX-S0-02.builder.json';dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'receipt':str(dest),'sha256':sha(dest),'pins_sha256':sha(ROOT/'pins.yaml'),'manifest_artifacts':len(artifacts),'builder_checks':'PASS','work_order_status':'NOT_RUN (independent verifier pending)'}))

if __name__=='__main__':main()
