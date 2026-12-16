# W33 quarantine conformance probe

**Fixture only.** This local probe uses the existing W26 trial, W08 file host, W04 permission checks and W26 resource fixtures at `36eb1d9b34e229736972b3d5a0a1ad9fb33aead4`. The added consent and verdict checks live solely in the test observer. The product and its gates are unchanged.

From the integration root run

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB ledger/overseer/packets/HX-MASTER/a1/quarantine/probe.py
```

[The probe](probe.py) checks source pins, historical W26 integration logs and dependency hashes. One isolated Python fixture process uses a private temporary directory under this packet and W26's Python audit hook. The hook is advisory for native code. No external pack, model or network request is involved. The process runs the W26 workflow, contract and security functions unchanged, then creates a fresh trial for each additional case. It compares the final [evidence](evidence.json) byte for byte on repeat.

| Check | Result |
| --- | --- |
| Prior W26 rejection suite | All 24 validly signed negative inputs, 3 bad signatures, 15 archive controls and 4 issuer controls rejected. The operation limit held. |
| Before receipt | Nine denials for missing or unrelated consent, withdrawal, missing or failed injection or malware verdicts, wrong digest and wrong verifier kind. |
| After authentication, before staging | Five denials for a different signed candidate, withdrawn consent, lost verdict, revoked W26 grant and revoked issuer. Each had already verified the original signature. |
| All 14 negative cases | Zero imported bytes staged and zero imports. Fixture export bytes are counted separately by W26. |
| Positive control | One 664-byte archive yielded one quarantined inventory digest. Replay made no second transfer. Withdrawal cleared the preview and denied further receipt. |

W26 receives immutable bytes. The swap control replaces the observer's candidate reference after authentication, then compares its digest against both the consent and W26 export before any import write. The test does not simulate a hostile concurrent filesystem writer. Grant and issuer revocation exercise W26's own rechecks.

Ed25519 verification is real and uses public synthetic test inputs. The keys convey no author identity. Both scanner verdict interfaces are **simulated** with harmless inventories. Real malware detection, instruction detection, author trust, product enforcement of the added checks, external imports, installation, activation and promotion remain unverified.

