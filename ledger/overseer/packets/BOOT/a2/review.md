ACCEPT

family=claude, model=claude-sonnet-5-5. The builder was Codex, so the review family is distinct.

**Tool SHAs, from checks.json and negatives.json:**
- queue.py c0456a5d5b161534ebc9ad27dbfb654542ae613ec3d1a2767aca05cd013a5434 (298 lines, within the ?3 limit). Both JSON files cite the same hash.
- run_overseer.ps1 4d31ef9368029231bf8de9c7f793c6fc8792fbdb73d77388875c9c9e76faed90 (55 lines).
- diff 3e1dab4d?0ee0, base 53da483.

I could not hash the files myself. I checked that the cited hashes and line counts agree with the diff headers.

**Findings** (line numbers are file lines, not diff lines):
- **H1 pass.**
  - queue.py:123 binds criteria.json to the queue's `acceptance`.
  - queue.py:113-116 and 197-203 pin review.md, integration.json and protected.json by SHA.
  - queue.py:124-126 pins criterion evidence by hash, and queue.py:143 pins the check logs.
  - Runtime and acceptance are settable only at DISPATCHED (queue.py:277-280).
  - The runtime check set comes from the queue, not the packet (queue.py:136-139).
- **H2 pass.** Dispatch needs ACTIVE mode, no STOP, task isolation and a fresh `protect()` (queue.py:185-194). The tool never runs Git at the drive root (queue.py:38-60).
- **H3 pass.**
  - WAITING needs an unfinished dependency and no unknown one (queue.py:183-184), and BLOCKED_DEP needs a missing record (queue.py:179-180).
  - `ends()` rejects cycles and open work (queue.py:222-233).
  - `mode BLOCKED` and `mode COMPLETE` refuse while work is live (queue.py:248-260).
- **Family check pass.** queue.py:133-134 allows only codex?claude or local?codex/claude, and queue.py:198 repeats it at REVIEWED. The receipt must start with `ACCEPT` and name the reviewer family and the built commit.
- **Runner scope pass.** It pins the root and branch, holds a lock, uses `workspace-write`, and has no bypass flags (run_overseer.ps1:7, 25-29, 33). The exit line must match a strict pattern (run_overseer.ps1:22), and the loop stops on STOP and on any unexpected status.


[Full receipt and limitations](independent-review.txt)
