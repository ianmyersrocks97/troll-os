"""Update the session narrative while preserving all previous decision entries."""
from pathlib import Path
import json,os,subprocess
P=Path(__file__).resolve().parent; L=P.parents[2];R=P.parents[4]
def guard():
    assert R==Path.cwd()==Path('D:/hive-work/hx-resume-20261213/integration') and not any(os.path.lexists(d/'STOP') for d in (P,R,L))
    assert subprocess.check_output(['git','--no-optional-locks','rev-parse','--show-toplevel'],text=True).strip()==R.as_posix()
    assert subprocess.check_output(['git','--no-optional-locks','branch','--show-current'],text=True).strip()=='hx/next03-20261213'
    assert subprocess.check_output(['git','--no-optional-locks','rev-parse','HEAD'],text=True).strip()=='36eb1d9b34e229736972b3d5a0a1ad9fb33aead4'
guard()
q=json.loads((L/'summary.json').read_bytes())
assert q['mode']=='BLOCKED' and q['done']==113 and not q['running']
h=L/'HANDOFF.md'; o=L/'OWNER_QUEUE.md'
for file in [h,o]:
    assert file.read_bytes()==subprocess.check_output(['git','--no-optional-locks','show','HEAD:'+file.relative_to(R).as_posix()])
previous=h.read_text(encoding='utf8')
pending=previous.split('## All remaining work')[1].split('No waiting chains.')[0].strip()
assert pending.count('- **')==24
pending=pending.replace('Cannot verify all legacy routes, unlocks and downloads from 29 size-only records and zero APKs.','56 current hashes match session 10. Need the 29 missing original hashes, APKs and isolated rendering.')
pending=pending.replace('Ten blocked and ten unrun journeys after W14 Linux development checks.','Ten blocked and ten unrun despite Windows and Linux development checks.')
intro="""# HexGenieOS handoff | Session 14 | 15 December 2026 Pacific

**BLOCKED** with 113/137 development tasks done. The original 105/129 is unchanged. W28-NOTES is the eighth later addition. No ready, waiting, parked or running tasks. [Receipt](../../receipts/MASTER-session14.md) · [JSON](../../receipts/MASTER-session14.json) · [Release gates](../../receipts/release-readiness-session14.json) · [Prerequisites](packets/HX-MASTER/a1/unblocks.json)

Work only at D:/hive-work/hx-resume-20261213/integration on hx/next03-20261213. Follow the reviewed continuation from 98a2d30 through df7fde7 and 36eb1d9. Find the evidence commit with git log -1 --format=%H -- ledger/overseer/HANDOFF.md. No production base or deployment URL. Check the [owner exception](../../decisions/OWNER_2026-12-13_full_access.md), [I-01 and I-02](OWNER_QUEUE.md), D16, [CLI pins](../../decisions/OWNER_2026-12-13_cli_repin.md) and [serial checkout](isolation.json). Verify root, branch and STOP before writes. No drive-root Git. Protect the dirty owner checkout and existing disks.

## Resume

1. Use D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe with -IB from this worktree. Run tools/overseer/queue.py summary, protect and gatecheck W28-NOTES separately. Read the [scope](packets/HX-MASTER/a1/scope.md) and [thresholds](packets/HX-MASTER/a1/thresholds.json). No background runner. VANTA location is unresolved.
2. [Windows notes](../../reports/W28_NOTES.md) start manually. Run scaffold/workspace/genie.py notes restart then scaffold/workspace/genie.py notes open wo-80b057d07c78e7f3. All five persisted jobs reopened byte-identically. [Integration](packets/W28-NOTES/a1/integration.json) passed review and all 146 regression commands. Serialize resource-sensitive groups. Preserve the rejection logs.
3. G1 needs credential and network isolation, an approved CPU server with reviewed template, tokenizer, lifetime and real completion. GPU remained below 2 GiB free. No model or OBS changes. Finish full controller fault and recovery trials before composition. [Fault probes](packets/HX-MASTER/a1/faults/result.json) are limited in scope.
4. [W14 authority](packets/W14-GUEST/a1/approval.md) still covers planned disposable guest tests. Use the [builder contract](packets/HX-MASTER/a1/builder-contract.md). Resolve allocation, security version conflicts, licences, findings and ABI before payload. Preserve [the failed product attempt](../../receipts/W34-session11.md). No product VM, signing, rollback or release.
5. [Intake](packets/HX-MASTER/a1/intake/index.json) is metadata only. Keep real trials behind G1. [W25 custodian](packets/HX-MASTER/a1/custodian.md) retains all unseen content off-workspace. No billing, credentials or live desktop approval.

## All remaining work

"""
new=intro+pending+'\n\n[Dependency chains](blocked-chains.json) · [Prior session](../../receipts/W14-session13.md)\n'
assert len(new.split())<990
guard()
h.write_bytes(new.encode())
guard()
decisions='''
## Session 14 | Provisional defaults on 15 December 2026

[All 18 decisions](packets/HX-MASTER/a1/start.json) remain provisional within the [authority table](packets/HX-MASTER/a1/scope.md). OD1 uses synthetic fixtures. No real corpus is needed for the current checks. OD2 and OD18 keep Windows desktop capture, microphone and injection out of scope. OD3 records existing WSL2 only. No new emulator or Docker authority. No LAN access.

OD4 through OD12 preserve both base trials, test-only signing plans and SQLite development. No production base or deployment decision. The [builder inputs](packets/HX-MASTER/a1/builder-contract.md) need engineering resolution before any live decision. OD14 through OD17 do not grant capture, cloning, paid models or new data retention.

OD13 needs the name of an independent custodian when available. The [public rehearsal kit](../../receipts/W25-custodian-s14.zip) is ready for that person. Keep all unseen cases outside this workspace and chat. Only score and digest results may return.

W21 now has 56 current hashes matching session 10. The original 29 size-only records have no historical digest. W26 and W27 controls used synthetic inputs. See [remaining actions](packets/HX-MASTER/a1/unblocks.json). No general grant requested.
'''
with o.open('ab') as f:f.write(decisions.encode())
print('Handoff words',len(new.split()))
