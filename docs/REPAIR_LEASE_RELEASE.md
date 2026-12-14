# REC-01 sample lease release

**EXTEND** the [offline Inspect adapter](REPAIR_INSPECT_CANDIDATE.md). One task enters and exits each lease so task-bound contexts stay valid. Cleanup closes the sample to new work and signals that task. The owner waits for the existing worker lock before exiting. Cleanup and invalid-ID rollback keep joining the owner through native cancellation. If teardown fails, all callers see that failure. Otherwise the first pending native cancellation propagates after release.

On Windows with the pinned S0-02 runtime and isolated temporary profiles, run `python -IB <absolute path to scaffold/transport/test_lease_release.py> <mode>` separately for each mode. These checks use in-memory leases with event barriers on the unregistered Inspect class.

| Mode | Builder result | Controls |
| --- | --- | --- |
| `test` | 3 failed before the fix, 3 passed after | Repeated cancellation at the lock, suspended exit and invalid-ID rollback |
| `contract` | 5 passed | Entry cancellation, handoff cancellation, task affinity, AnyIO cancellation and invalid ID |
| `security` | 2 passed | Concurrent and repeated failure, closed operations and rollback failure |

The context manager still owns partial entry cleanup. These checks require a running loop and a responsive connector. No engine, model or hidden data was used. Remote teardown and live repair acceptance remain NOT_RUN.
