**ACCEPT**
family=claude model=claude-sonnet-5-5 built_sha=34f43878b9330a5dc16f58bcc7eb551152c96d52

**Criterion 1: pass.** `OPERATIONS` has 26 names: 7 files, 7 data, 3 media, 4 pdf and 5 tools. They map to 21 distinct W02 IDs (file_primitives.py:24-27; data_primitives.py:19-22; media_primitives.py:17; pdf_primitives.py:16-19; tool_primitives.py:24-26). The Contract test checks name disjointness, equality with each prior suite's `IDS`, one catalog row per ID, and ACCEPT with the built SHA (test_native_workflow.py:605-642). It adds no registry, shell, deletion or activation.

**Criterion 2: pass.**
- before-reference.log builds the table, plots, index and ZIP with raw sqlite3 and zipfile. Those hashes match the test log: pdf b5f07e78…, zip ed965b1a… (public) and 878d15db… (changed).
- Every `Trial.build` step goes through a bound submit and the real gateway (lines 292-310, 473-500).
- `page_streams` checks the PDF structure and bar geometry (387-436). ZIP bytes and CRCs are checked at 502-513.
- Authority stays with the host. The W05 `write_once` receipt is created, replayed as `exists_identical`, and a conflict leaves it intact (522-541).
- W03 appears only through `test_regression` in the supervised tool case. That is acceptable under "where applicable".

**Criterion 3: pass.**
- The equal-count 0/1 swap, reversed ties, swapped pages, swapped page tree and wrong index are each rejected even inside rebuilt ZIPs (646-675).
- An appended ZIP byte is rejected, and unpack of the altered archive is denied (673-678).
- A changed source byte, wrong work ID, expiry, revocation and a real STOP file are all denied with no receipt left (680-716).
- Repeat is byte-identical (565). Each receipt directory holds exactly one file.
- The fallback suite (`test_stage_receipt.py` run, before-fallback.log) and the receipt-effect suite (`test_receipt_effect.py` run) both pass.

**Isolation:** I read only the files you allowed, with no execution. Group runs and the logs are consistent with each other.

**Objections (non-blocking):**
- The outer launcher uses plain `Popen` with a 120 s kill (740-760). Only the tool test uses `owned_run`'s Job (processes.py:5-51). The native child spawns no grandchildren, so this is acceptable.
- STOP is exercised only on the stage step.
- Usage is unmetered, and the report says so.