BUILT | W08-PDF a1 | hive/W08-PDF-a1 | e3a818e74ce2f29d9f7779d21c0b15a1e8ef921c

Changed scaffold/runner/pdf_primitives.py, scaffold/runner/test_pdf_primitives.py, reports/W08_PDF.md.
Logs under ledger/overseer/packets/W08-PDF/a1/.

- python -IB scaffold/runner/test_pdf_primitives.py test — exit 0, 2 passed, builder-test.log
- python -IB scaffold/runner/test_pdf_primitives.py contract — exit 0, 5 passed, builder-contract.log
- python -IB scaffold/runner/test_pdf_primitives.py security — exit 0, 4 passed, builder-security.log

1. Test checked deterministic export, read, range extraction, reversed merge and input digests against independent expected bytes. Six Windows-rendered 96×96 pages distinguished both changed and swapped controls despite 36 black samples per document.
2. Test and security exercised pinned DecisionGateway, fresh replay checks, exact grants, STOP, expiry, revocation, destination collision, deadline and denial.
3. Contract covered identity, scope and order changes, hidden data, invalid ranges, bad references, unsafe streams, denial before rendering and separate file fallback. Report records bounds and remaining work.

No failure class. Development only. No live route, registration or independent verdict. One run per group. Wall from timestamped preflight to commit 372 s. Total wall, input/output tokens and peak RAM/VRAM unknown because full telemetry unavailable. Subscription spend unmetered. No paid API.
