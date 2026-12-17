# G1 CPU isolation and closed Notes classification

**EXTEND** the W31 Windows AppContainer and Job Object implementation. The [framed measurement](g1_worker_framed.json) covers the CPU boundary and two vocabulary-only artifacts. The [earlier measurement](g1_worker_smoke.json) predates assistant framing. Neither observation grants inference or closes G1.

## Reproduce without loading weights

Use a linked checkout immediately under `D:/hive-work`, with the pinned b12977 release ZIP in the existing runtime and the verified tokenizers under `D:/hive-work/genesis-checks-1217/metadata`. Run each command from the checkout root. These commands exercise no external endpoint.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB ops/test_g1_worker.py
& $python -IB ops/test_g1_worker_completion.py
& $python -IB ops/g1_worker_completion.py
```

The first suite runs twice with a synthetic parent marker. It checks process cleanup, denial controls, a SHA-256 acknowledgment for the 689-byte Notes message, the pinned server device list and a GGML addition. The second checks the response grammar, malformed outputs, a denied grant, a locked file and resource floors. The last command constructs each published vocabulary with all tensors removed and tests native tokenizer parity in the same worker implementation. Each loopback denial can take about 21 seconds.

## Boundary

- Recheck the interpreter, compiler, ACL tool, W31 bindings, source files, admission record and binary archive. Stage only the approved CPU and server files in a private throwaway directory. The per-build executable digest may vary.
- The parent creates a fresh Windows AppContainer with zero capabilities and grants its SID read and execute on the staged files. The worker starts suspended in a single-process, kill-on-close job with a 20 percent CPU cap. The parent verifies job membership, token SID and capability count, then resumes it. Process creation also restricts new children. The controlled child-launch attempt must report ERROR_CHILD_PROCESS_BLOCKED.
- Only the dedicated stdin and merged output pipes are nominated in the synthetic test. The vocabulary or completion route also receives a read-only GGUF handle. The host opens the file with write and delete sharing disabled, computes SHA-256 on that handle and rewinds it before dispatch. No model directory permissions are changed.
- The worker must fail to read the sibling canary, create a sibling file, open its control for writing, launch a child or reach the numeric loopback listener. The parent connects before and after. The observed WSAETIMEDOUT means the tested listener accepted no worker connection. Other networks and Windows credential APIs remain untested. Windows returned access failures during the optional LPAC trial. The measured path uses standard AppContainer with no capabilities.
- The parent checks STOP files, a wall timeout and resource limits, and closes the job on failure. Normal cleanup removes the test profile and scratch directory. A hard parent crash can leave a stale profile or directory. There is no proof of cleanup after a host crash.

## Broker contract

Only the authorized HIVE broker may invoke `ops.g1_worker_completion.complete(name, packet, trusted_request_id, day)`. The broker independently owns admission, the request ID, date, model policy, lease and routing. Each call requires its single-use `consume_grant` check. The worker cannot decide whether an answer is correct or create a job.

The ABI follows [the pinned llama.cpp header](https://raw.githubusercontent.com/ggml-org/llama.cpp/1579b02545274244eb159d204218d8dfab37baf0/include/llama.h), SHA-256 `c959c06ffe64453f92101420bcd152dae5874a7751232b84679bb637322580a0`. The CPU decoder checks one GGML CPU device and no GPU offload. It requires 4,096 context tokens, one sequence, one decode thread, one batch thread and at most 128 output tokens. HIVE retains 8 GiB free RAM in addition to admission budgets of 5 GiB for Nanbeige or 15 GiB for GPT-OSS. The vocabulary test uses a 768 MiB limit.

Only reviewed single-turn Notes fixtures are accepted. Every combination of added, changed and removed for the two or three supplied IDs enters the candidate tree. The parent and worker tokenize each complete prompt and framed continuation independently and compare exact input IDs and a digest of every candidate ID list. Nanbeige closes its empty thinking block. GPT-OSS uses only the final channel. Both terminate at the expected EOS. The model chooses the highest finite eligible logit at each step, with ascending token ID as tie-breaker. The vocabulary-only test exercises the same tree with synthetic scores.

The returned `output_ids` include framing and EOS. The parent rejects unknown or out-of-range IDs before decoding, then verifies the entire decoded sequence and returns only the allowed JSON in `answer`. The caller must reopen the job and apply the independent answer verifier. This is constrained classification, with no open-ended generation, tool calls or general model capability claim.
