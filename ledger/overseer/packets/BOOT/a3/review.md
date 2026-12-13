ACCEPT
family=claude, model=claude-sonnet-5-5, reviewed SHA: queue.py sha256 17924cfaecb205b5afd0b80cb2ac872e54899d3e4d237fca2d07300f43320772 (matches negatives.json), checks.json base 53da4830952cfd524cfb67676c2d6f83445a96e2, diff 1487946bffe8519e0847f0698ec502240c7d87b0c8973ceaeef8889ad4270028.

Findings:
- queue.py:68 ? The trigger changed from `p==OWNER` to "the pinned baseline row lists the continuation branch". Refs are shared across linked worktrees, so all seven now qualify without a false incident. The baseline is sha-pinned at line 83, so the trigger can't be forged. HEAD, branch, stash list and other refs are still compared at line 77 (`seen!=v`).
- queue.py:69 ? The common directory is required to equal `OWNER/.git` before any exemption applies. A repo that merely lists the branch can't use the exemption.
- queue.py:73-75 ? Only `BRANCH\t<current ROOT HEAD>` is rewritten to the base. ROOT HEAD must be a descendant of the recorded base (`merge-base base HEAD == base`). Line 44 already pins ROOT to the continuation branch. Any other tip, an unrelated branch or a non-descendant still fails the comparison.
- queue.py:72 ? The task-branch filter was already there. It still drops only `hive/<id>-aN` branches that the queue knows about.
- Drive root: the delta adds no D:/ git call. The `k=='D:/'` branch at line 58 still uses `drive_refs()`. The new `git` calls run with cwd `p` or ROOT, after the line-64 toplevel check.
- Product gates: the delta only makes them stricter. Line 192 refuses scope changes across attempts. Line 200 requires `review.md` to start with `ACCEPT`.

Non-blocking:
- negatives.json has no case for a wrong common directory, a non-descendant base or a failing merge-base. They are covered by reading the code only.
- queue.py:200 ? An empty `review.md` raises IndexError instead of a clean refusal. It still fails closed.
- queue.py:68 ? The check assumes every non-fixture repo entry has `branches`. A missing key raises an uncaught KeyError, which also fails closed.
- I could not read `git()` or `OWNER` (before line 50), so cwd handling is unverified.

Critical blocker: none.
