# WO-07 / AQ-08 synthetic retrieval trial

**Direct 4-bit retrieval failed the preregistered recall criterion.** Keep the float route. No model, private corpus, production index, installation or service was used.

The [protocol](protocol.json) was frozen before measurement. [Recorded results](measurement.json) include per-query counts, code and protocol digests, runtime versions, search times and memory. A second run reproduced the counts, decisions and archive digest.

| Metric | Float32 | Packed signed 4-bit |
| --- | ---: | ---: |
| Matches in 64 top-10 queries | 640 | 521 |
| Owned buffer bytes including stable IDs | 17,039,360 | 2,490,368 |
| Working set increase after building, bytes | 16,687,104 | 2,179,072 |
| Isolated process peak through search, bytes | 61,681,664 | 47,284,224 |
| Original search time, ms | 169.1 | 153.7 |

Recall was 81.41% against a 90% floor. The 85.38% buffer reduction exceeded the 70% floor. Buffer sizes include all IDs and scales and exclude interpreter and search scratch. The two process measurements include their Python runtime. One timed run per route does not establish a latency advantage.

The predeclared secondary route rescored 40 contenders from regenerated synthetic float source blocks per query. It recovered 640 matches and added 262.4 ms across the 64 queries. A real implementation would need retained originals or regeneration, with separate resource and privacy costs. This secondary result cannot close the primary gate.

After forgetting synthetic ID 16487 the other 32,767 IDs and compressed rows survived unchanged. A current archive and independent rebuild matched byte-for-byte. Old and altered archives failed the external witness or expected ID check. A separate test reopens a temporary archive in a new Python process. The caller owns the trusted digest and deletion list. No encryption or secure deletion is claimed.

The [local intake](../../artifacts/pantheon-upstream.json) identifies RyanCodrai/turbovec revision c3b043b992290ff223b903046af7f6683768241c and hashes its MIT license. It marks the candidate unadmitted. The pinned interpreter has no turbovec module. This is a NumPy reference only. A vendor comparison still needs trusted runtime artifacts and a separately authorized isolated data copy.

From the integration checkout, run the pinned Python runtime with `-IB ops/pantheon_index/test_compare.py -v`. The five checks include reproducing the negative outcome. The result of `-IB ops/pantheon_index/compare.py` goes to standard output without replacing the original receipt.
