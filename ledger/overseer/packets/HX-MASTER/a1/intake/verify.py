from inventory import *
review={
 'cua':'cua-terms.json. Rust and Python driver manifests declare MIT. Driver README distinguishes optional AGPL-3.0-only OmniParser detector. Exclude this extension. Driver-bench LICENSE is a separate project. Telemetry, supported display stacks, binaries and dependency closure unverified.',
 'atspi':'GNOME mirror COPYING classified LGPL-2.1. Verify distribution source packages, notices and file-level terms for each guest before use.',
 'portal':'Five licence files include GPL-2.0-or-later and LGPL-2.1-or-later. Check file-level applicability and desktop backend. OD11 distribution hold.',
 'flaui':'MIT repository. UIAutomationCore and DXGI native file versions are in native-host.json. Host DLLs establish neither FlaUI installation nor an authorized bridge.',
 'sherpa':'Apache-2.0 code. No model selected. Check separate CPU streaming transducer rights, input constraints, notices and hashes.',
 'silero':'MIT repository. VAD model files, ONNX dependencies and model terms remain unverified.',
 'playwright':'Apache-2.0 source. Prior donor declarations do not verify a browser. Browser payload and licence, sandbox, hashes and OD2 coverage remain open.',
 'opencv':'GitHub reports NOASSERTION with an Apache marker. Check exact licence text, third party codecs and binaries before trial.',
 'obs':'GPL-2.0 upstream classification. Protocol reference only. No OBS access. Check OD11 and disposable test access separately.',
 'ufo':'MIT source reference only. No runtime or module admission.',
 'screenpipe':'NOASSERTION, commercial marker. Excluded by Appendix A1. No capture, recording or bundling.',
 'B01':'Tag v0.3.1 dated 2026-11-18 has @zvec/zvec-grep 0.2.1 in package.json. Resolve provenance and package mapping before trial. Apache-2.0 repository. All 43 local matches use the weak zg alias only, not proof of acquisition.',
 'B02':'MIT repository. The monorepo root version is not an SDK version. TGT-13 has 11 manifest references, including a Python integration. Identify matching client packages and their licences before any new acquisition. Read-only events only.',
 'B03':'The supplied repository has only a move notice at this revision. Its destination cactus-compute/cactus is pinned separately at alias_revision in B03-more.json. Apache-2.0 evidence applies to that destination only. README mentions Needle 3 and telemetry. Review model terms, turn telemetry off and establish offline CPU isolation before any shadow comparison.',
 'B04':'MIT source, SKILL.md and Python manifest identified. Review dependencies and instructions before isolated synthetic import. No global link or registration.',
 'B32':'Rust manifest and lock, MIT repository. README has API and OCR references. Programmatic access and directory exclusions unverified. No substitution.',
 'B33':'MIT source with skills and assets directories. Template identity and individual asset rights unresolved. No substitution.',
 'lfm':'lfm-terms.json. Custom terms condition commercial use on a USD 10 million annual revenue threshold. Confirm eligibility including threshold boundary, preserve attribution and NOTICE. Territory, outputs, distillation and dependency terms require further review. No weight access.',
 'scope':'Metadata only. Null dates mean release dates unconfirmed. Commit or update timestamps cannot establish age. All signatures, advisories, hooks, transitive licences, model clauses, artifact pins and distribution remain unapproved. No new installation, adapter, benchmark, weight transfer, payment, production sign-off or runtime changes. No rollback action required.',
 'diagnostics':'inventory.py hit a 40s git ls-tree timeout on donor 08 after successful DeerFlow checks. inventory2.py used existing project manifest snapshots instead. 769 matched Git blob IDs plus the historic 12 supplement outside this scan. metadata.py received commit-addressed tree records and rejected uncertain IDs. metadata2.py used the explicit tree object ID from the pinned commit. Initial errors retained.',
 'commands':['From D:/hive-work/hx-resume-20261213/integration, with STOP, branch, base ancestry and root checks before actions. Use only indexed evidence to audit. Scripts are create-only.','git --no-optional-locks status -sb','git rev-parse --show-toplevel','git branch --show-current','git rev-parse HEAD','git worktree list','git merge-base --is-ancestor 98a2d30 HEAD','Get-FileHash -LiteralPath $py','& $py -IB "$out/inventory.py"','& $py -IB "$out/inventory2.py"','& $py -IB -c "import sys,runpy;sys.path.insert(0,\'$out\');runpy.run_path(\'$out/<script>.py\')"','Script sequence caps (before metadata), crosswalk $master (prior references), metadata, metadata2, supplement, matrix $master, terms, verify. $out = ledger/overseer/packets/HX-MASTER/a1/intake. $py = '+py.as_posix(),'Get-ChildItem -LiteralPath C:/Windows/System32/UIAutomationCore.dll,C:/Windows/System32/dxgi.dll | Select-Object Name,FullName,Length,VersionInfo and Get-FileHash for each host DLL.'],
 'web_reads':['https://raw.githubusercontent.com/cactus-compute/needle/3656918e1eff1aa252cae2915d9a096d71742f40/README.md','LiquidAI license browser fetch unavailable. Direct official metadata route matched its upstream Git blob.']}
save('review.json',review)
caps=j(out/'metadata-caps.json')
for k in caps['targets']:
 x=next(j(out/(k+s+'.json')) for s in ['-terms','-more','-tree',''] if (out/(k+s+'.json')).exists())
 assert k in review and x['revision'] and not x.get('error')
 assert len(x['calls'])<=14 and x['bytes']<=2097152 and x['elapsed_seconds']<=45 and x['terms']
 assert all(r['git_blob_verified'] for r in x['terms'])
local=j(out/'limited-local.json')
assert sum(x.get('matched_blobs',0) for x in local['donors'].values())==769
assert sum(x.get('remote_match',False) for x in local['donors'].values())==23
assert len(j(out/'appendix-a.json')['rows'])==20
bb=j(out/'appendix-b.json')['rows']
assert len(bb)==114 and len({(r['id'],r['environment']) for r in bb})==114
assert all(x['status']=='unknown' and x['verified_run']==None and x['admission']=='WITHHELD' for x in bb)
assert all(not r['issues'] for r in j(out/'prior-11.json')['rows'])
save('index.json',dict(utc=utc(),head=head,scope='Self-check of intake references, cardinality, provenance and metadata caps only. No independent acceptance or trial.',targets=18,prior_rows=11,appendix_a=20,appendix_b=114,sha256={p.name:sha(p.read_bytes()) for p in sorted(out.glob('*')) if p.is_file()}))
print('checked 18 pins, 11 prior, 20 A, 114 B')
