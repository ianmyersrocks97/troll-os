# Owner queue

## I-01 | Resolved for the current run | 2026-12-13T23:40:33+00:00

[Ian's decision](../../decisions/OWNER_2026-12-13_full_access.md) accepts the existing host mode and project folder for this run only. No permission or service setting was changed. See [previous incident](OWNER_QUEUE.md.session2). All other limits remain.

## I-02 | Builder checkout isolation | A-01, A-02, HI-00, S0-04, HI-09

The owner exception is active. No change to access mode is requested. The T3 project has the protected drive repository as its parent. Its child checkout tool inherits the parent commit and has no field for a task destination or a local base. The host prevents manual shell checkout creation for delegated children. The registered owner repository is also the wrong base. The existing HIVE runner places the task outside the authorized root, requires external receipts and rejects both installed CLI hashes. See [exact evidence](isolation.json).

Resume on a host able to bind isolated worktrees to D:/hive-work/hexgenie-tasks/<id>-a1 and hive/<id>-a1 from the verified local hx/next03-20261213 head. Keep the owner checkout, drive root and existing worktrees untouched. No implementation attempts have been spent. Keep the family-independence and post-merge gates.

## Existing holds

- S0-05 requires separate VERIFY resealing of exposed SQL examples. Do not show holdouts to builders.
- S0-07 and S0-08 retain the historical Class A evidence gap, existing live-attempt limits and CLI pin drift. Keep live smoke off pending the governing review and fresh lane authorization.
- HI-03 has exhausted three containment attempts. Preserve Ruflo and its data. No retry by weakening confinement.
- S0-09, W20 and W24 retain image, signing, rollback, counsel and owner release gates. Physical boot and streaming remain on hold.
- The absent S0-01_review_and_plan_delta.md section 5 remains out of scope. See evidence/owner-2026-12-12/missing-review-delta.json.
